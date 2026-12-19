#!/usr/bin/env python3
"""Download SWOT Level-2 HR RiverSP Reach/Node (Version D) for five provinces.

Reads a CMR-derived manifest (JSON) and downloads granules with the
Earthdata-authenticated requests session from earthaccess.

Features:
- integrity check by zipfile CRC test (CMR ``granule_size`` is *not* the
  exact byte count, so it is only used for ordering/estimates);
- resume: valid existing zips are skipped; partial downloads use ``.part``
  + HTTP Range where supported, and are atomically renamed once complete;
- per-file retries with backoff; failures recorded to a JSON failure log;
- configurable manifest, thread count and output directory.

Usage:
    python scripts/swot_download.py --product reach --manifest ningming --threads 6
    python scripts/swot_download.py --product reach --manifest all --threads 6
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import earthaccess

SWOT_BASE = Path("/data/xiongjiabing/Datasets/洪涝相关数据/SWOT")
RETRIES = 5
READ_TIMEOUT = 120
CONNECT_TIMEOUT = 30
BLOCK = 1 << 20

MANIFEST_FILES = {
    ("reach", "all"): "reach_D_five_provinces.json",
    ("node", "all"): "node_D_five_provinces.json",
    ("reach", "ningming"): "reach_D_ningming_passes.json",
    ("node", "ningming"): "node_D_ningming_passes.json",
}


def manifest_path(product: str, scope: str) -> Path:
    return SWOT_BASE / "manifest" / MANIFEST_FILES[(product, scope)]


def outdir(product: str) -> Path:
    return SWOT_BASE / f"river_{product}_D"


def zip_ok(path: Path) -> bool:
    """True when the file is a readable zip with valid CRCs."""
    try:
        with zipfile.ZipFile(path) as z:
            return z.testzip() is None
    except Exception:  # noqa: BLE001
        return False


def expected_bytes(item: dict) -> int | None:
    size_mb = item.get("size_mb")
    if size_mb in (None, "", 0):
        return None
    try:
        return int(round(float(size_mb) * 1024 * 1024))
    except (TypeError, ValueError):
        return None


def download_one(session, item: dict, dest_dir: Path, log) -> tuple[str, str]:
    dest = dest_dir / item["filename"]
    if dest.exists() and zip_ok(dest):
        return item["filename"], "skipped"

    part = dest.with_suffix(dest.suffix + ".part")
    url = item["url"]
    last_err = None
    for attempt in range(1, RETRIES + 1):
        try:
            headers = {}
            offset = 0
            if part.exists() and part.stat().st_size > 0:
                offset = part.stat().st_size
                headers["Range"] = f"bytes={offset}-"
            mode = "ab" if offset else "wb"
            t0 = time.time()
            with session.get(url, stream=True, headers=headers,
                             timeout=(CONNECT_TIMEOUT, READ_TIMEOUT)) as r:
                if r.status_code not in (200, 206):
                    raise RuntimeError(f"HTTP {r.status_code}")
                if r.status_code == 200 and offset:
                    offset = 0
                    mode = "wb"
                with open(part, mode) as f:
                    for chunk in r.iter_content(BLOCK):
                        if chunk:
                            f.write(chunk)
            if not zip_ok(part):
                raise RuntimeError("invalid zip after download")
            os.replace(part, dest)
            dt = time.time() - t0
            mb = dest.stat().st_size / 1e6
            log(f"OK   {item['filename']} {mb:.1f} MB {mb / max(dt, 0.1):.2f} MB/s (attempt {attempt})")
            return item["filename"], "downloaded"
        except Exception as e:  # noqa: BLE001
            last_err = f"{type(e).__name__}: {e}"
            log(f"WARN {item['filename']} attempt {attempt} failed: {last_err}")
            if attempt == RETRIES:
                break
            time.sleep(min(30 * attempt, 120))
    return item["filename"], f"failed: {last_err}"


def run(product: str, scope: str, threads: int, limit: int | None,
        dry_run: bool, dest_dir: Path | None = None) -> int:
    mpath = manifest_path(product, scope)
    if not mpath.exists():
        print(f"manifest not found: {mpath}", file=sys.stderr)
        return 2
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    items = manifest["items"]
    if limit:
        items = items[:limit]
    dest_dir = dest_dir or outdir(product)
    dest_dir.mkdir(parents=True, exist_ok=True)

    lock = threading.Lock()
    log_path = dest_dir / f"download_{scope}.log"

    def log(msg: str) -> None:
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
        with lock:
            print(line, flush=True)
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")

    todo = []
    for x in items:
        p = dest_dir / x["filename"]
        if p.exists() and zip_ok(p):
            continue
        todo.append(x)
    total_gb = sum(expected_bytes(x) or 0 for x in todo) / 1024 ** 3
    log(
        f"product={product} scope={scope} items={len(items)} todo={len(todo)} "
        f"remaining~{total_gb:.1f} GiB threads={threads} dry_run={dry_run}"
    )
    if dry_run:
        return 0
    if not todo:
        return 0

    earthaccess.login(strategy="netrc")
    session = earthaccess.get_requests_https_session()
    session.headers["User-Agent"] = "1215LISFLOOD-swot-downloader/1.0"

    failures: dict[str, str] = {}
    done = 0
    t0 = time.time()
    with ThreadPoolExecutor(max_workers=threads) as ex:
        futs = {ex.submit(download_one, session, item, dest_dir, log): item
                for item in todo}
        for fut in as_completed(futs):
            item = futs[fut]
            try:
                name, status = fut.result()
            except Exception as e:  # noqa: BLE001
                failures[item["filename"]] = f"{type(e).__name__}: {e}"
                continue
            done += 1
            if status.startswith("failed"):
                failures[name] = status
            if done % 25 == 0:
                got = sum(p.stat().st_size for p in dest_dir.glob("*.zip"))
                el = max(time.time() - t0, 1)
                log(f"progress {done}/{len(todo)} files, dir={got / 1024 ** 3:.1f} GiB, "
                    f"{got / 1e6 / el:.2f} MB/s avg")

    if failures:
        fail_path = dest_dir / f"failed_{scope}.json"
        fail_path.write_text(json.dumps(failures, indent=1), encoding="utf-8")
        log(f"FAILURES: {len(failures)} -> {fail_path}")
    log(f"DONE product={product} scope={scope} ok={done} failed={len(failures)}")
    return 1 if failures else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--product", choices=["reach", "node"], required=True)
    ap.add_argument("--manifest", choices=["all", "ningming"], default="all")
    ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--dest", type=Path, default=None)
    args = ap.parse_args()
    return run(args.product, args.manifest, args.threads, args.limit,
               args.dry_run, args.dest)


if __name__ == "__main__":
    sys.exit(main())
