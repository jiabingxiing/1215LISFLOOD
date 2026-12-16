#!/usr/bin/env python3
"""下载 IMERG 半小时降雨（GPM_3IMERGHHL，V07）到 data/raw/imerg/<event>/。

实现要点：
- earthaccess 检索（CMR，带重试）+ earthaccess 认证会话流式下载（带连接/读取超时，避免挂死）；
- 单文件失败重试 5 次，仍失败写 failed.json，不静默跳过；
- 断点续跑：已存在且大小与 CMR size（MiB × 1048576）一致的文件跳过；
- 先写 .part 临时文件，校验大小后原子改名，避免留下坏文件；
- 结束写 manifest.json（逐文件 sha256、字节数）。

用法:
    python scripts/01_download_imerg.py --event E2
    python scripts/01_download_imerg.py            # 全部事件
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time

import pandas as pd
from pathlib import Path

import earthaccess
import yaml

ROOT = Path(__file__).resolve().parents[1]
RETRIES = 5
CONNECT_TIMEOUT = 30
READ_TIMEOUT = 90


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


def fetch(session, url: str, dest: Path, expected_bytes: float | None) -> None:
    """流式下载到 .part，再原子改名；超时由 requests 的 (connect, read) 控制。"""
    tmp = dest.with_suffix(dest.suffix + ".part")
    with session.get(url, stream=True, timeout=(CONNECT_TIMEOUT, READ_TIMEOUT)) as r:
        r.raise_for_status()
        last = None
        with open(tmp, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                if chunk:
                    f.write(chunk)
                    last = time.time()
                elif last and time.time() - last > READ_TIMEOUT:
                    raise TimeoutError("no data received")
    size = tmp.stat().st_size
    if expected_bytes and abs(size - expected_bytes) > 1024:
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"size mismatch: got {size}, expected {expected_bytes}")
    tmp.replace(dest)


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
    session = earthaccess.get_requests_https_session()

    events = args.event or list(imerg["windows"].keys())
    summary = {}
    for event in events:
        # config/events.yaml 声明窗口是 Asia/Shanghai 本地日期边界，检索时转 UTC。
        # 直接用原始字符串会让 earthaccess 按 UTC 解释，导致本地 00:00–08:00 的
        # 16 片（8 h）缺失。这里显式做本地→UTC 转换。
        start, end = imerg["windows"][event]
        t0 = pd.Timestamp(start, tz="Asia/Shanghai").tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%S")
        t1 = pd.Timestamp(end, tz="Asia/Shanghai").tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%S")
        out = ROOT / "data" / "raw" / "imerg" / event
        out.mkdir(parents=True, exist_ok=True)

        # 清理上次中断留下的旧临时文件（只清理超过 1 小时的，避免误删并发进程正在写的）
        now = time.time()
        for junk in out.glob("partial_*"):
            if now - junk.stat().st_mtime > 3600:
                junk.unlink(missing_ok=True)

        print(f"[{event}] searching {t0} .. {t1}", flush=True)
        granules = search_with_retry(imerg["short_name"], imerg["version"], (t0, t1), bb)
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
            expected = g.size * 1048576
            urls = g.data_links()
            if not urls:
                failed.append(p.name)
                print(f"[{event}] NO LINK {p.name}", flush=True)
                continue
            for attempt in range(1, RETRIES + 1):
                try:
                    fetch(session, urls[0], p, expected)
                    break
                except Exception as e:  # noqa: BLE001
                    print(f"[{event}] {i}/{len(todo)} {p.name} attempt {attempt} failed: {type(e).__name__}: {str(e)[:160]}", flush=True)
                    p.with_suffix(p.suffix + ".part").unlink(missing_ok=True)
                    time.sleep(min(40, 5 * attempt))
            else:
                failed.append(p.name)
                print(f"[{event}] GIVE UP {p.name}", flush=True)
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
