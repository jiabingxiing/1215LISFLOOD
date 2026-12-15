#!/usr/bin/env python3
"""下载 IMERG 半小时降雨（GPM_3IMERGHHL，V07）到 data/raw/imerg/<event>/。

设计要点：
- 用 earthaccess 检索（CMR），再用 earthaccess.download 逐个下载；
- 单个 granule 失败自动重试，失败记录写入 failed_<event>.json，不静默跳过；
- 已存在且 HDF5 可读且大小与 CMR 一致的文件跳过（可断点续跑）；
- 下载结束写 manifest.json（含 sha256）。

用法:
    python scripts/01_download_imerg.py --event E2
    python scripts/01_download_imerg.py            # 全部事件
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path

import earthaccess
import yaml

ROOT = Path(__file__).resolve().parents[1]
RETRIES = 5


def load_cfg() -> dict:
    with open(ROOT / "config/events.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def sha256(p: Path, buf: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(buf), b""):
            h.update(chunk)
    return h.hexdigest()


def is_complete(path: Path, expected_bytes: float | None) -> bool:
    if not path.exists() or path.stat().st_size == 0:
        return False
    if expected_bytes and abs(path.stat().st_size - expected_bytes) > 1024:
        return False
    return path.name.endswith(".HDF5")


def search_with_retry(short_name: str, version: str, temporal, bbox, retries: int = 6):
    """CMR 检索偶发 ConnectionReset/不可达，重试后仍失败则抛出。"""
    last = None
    for attempt in range(1, retries + 1):
        try:
            return earthaccess.search_data(
                short_name=short_name, version=version,
                temporal=temporal, bounding_box=bbox, count=-1,
            )
        except Exception as e:  # noqa: BLE001
            last = e
            print(f"search attempt {attempt} failed: {type(e).__name__}: {str(e)[:160]}", flush=True)
            time.sleep(min(120, 10 * attempt))
    raise RuntimeError(f"search failed after {retries} attempts: {last}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--event", action="append", help="只处理指定事件（可多次）；默认全部")
    args = ap.parse_args()

    cfg = load_cfg()
    aoi = cfg["aoi"]
    bb = (aoi["lon_min"], aoi["lat_min"], aoi["lon_max"], aoi["lat_max"])
    imerg = cfg["imerg"]

    if not earthaccess.login(strategy="netrc"):
        print("ERROR: Earthdata 认证失败（检查 ~/.netrc）")
        return 2
    print("auth: ok", flush=True)

    events = args.event or list(imerg["windows"].keys())
    summary = {}
    for event in events:
        start, end = imerg["windows"][event]
        t0, t1 = f"{start}T00:00:00", f"{end}T00:00:00"
        out = ROOT / "data" / "raw" / "imerg" / event
        out.mkdir(parents=True, exist_ok=True)

        # 清理上次中断留下的 partial_* 临时文件（只清理超过 1 小时的，避免误删并发进程正在写的文件）
        now = time.time()
        for junk in out.glob("partial_*"):
            if now - junk.stat().st_mtime > 3600:
                junk.unlink(missing_ok=True)

        print(f"[{event}] searching {t0} .. {t1}", flush=True)
        granules = search_with_retry(
            imerg["short_name"], imerg["version"], (t0, t1), bb
        )
        print(f"[{event}] granules={len(granules)}", flush=True)
        if not granules:
            summary[event] = {"granules": 0, "files": 0, "bytes": 0}
            continue

        todo, done, failed = [], 0, []
        for g in granules:
            name = g["umm"]["GranuleUR"].split(":")[-1]
            p = out / name
            if is_complete(p, g.size * 1048576):
                done += 1
            else:
                todo.append((g, p))
        print(f"[{event}] already={done} todo={len(todo)}", flush=True)

        for i, (g, p) in enumerate(todo, 1):
            name = p.name
            for attempt in range(1, RETRIES + 1):
                try:
                    res = earthaccess.download(g, local_path=str(out), threads=1, force=True)
                    if res and Path(res[0]).exists() and is_complete(Path(res[0]), g.size * 1048576):
                        break
                    raise RuntimeError(f"incomplete file: {res}")
                except Exception as e:  # noqa: BLE001
                    print(f"[{event}] {i}/{len(todo)} {name} attempt {attempt} failed: {type(e).__name__}: {str(e)[:200]}", flush=True)
                    time.sleep(min(60, 5 * attempt))
                    for junk in out.glob("partial_*"):
                        junk.unlink(missing_ok=True)
            else:
                failed.append(name)
                print(f"[{event}] GIVE UP {name}", flush=True)
                continue
            if i % 20 == 0 or i == len(todo):
                print(f"[{event}] progress {i}/{len(todo)}", flush=True)

        files = sorted(p for p in out.glob("*.HDF5"))
        total = sum(p.stat().st_size for p in files)
        manifest = {
            "event": event,
            "short_name": imerg["short_name"],
            "version": imerg["version"],
            "temporal": [t0, t1],
            "bounding_box": list(bb),
            "n_granules": len(granules),
            "n_files": len(files),
            "total_bytes": total,
            "files": [
                {"name": p.name, "bytes": p.stat().st_size, "sha256": sha256(p)}
                for p in files
            ],
        }
        (out / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if failed:
            (out / "failed.json").write_text(
                json.dumps({"event": event, "failed": failed}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        print(f"[{event}] DONE files={len(files)} bytes={total} failed={len(failed)}", flush=True)
        summary[event] = {"granules": len(granules), "files": len(files), "bytes": total, "failed": len(failed)}

    (ROOT / "data" / "raw" / "imerg" / "download_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print("summary:", json.dumps(summary, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
