"""统一 I/O：栅格/ASCII/哈希/manifest。"""
from __future__ import annotations

import hashlib
import json
import subprocess
import time
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

ROOT = Path(__file__).resolve().parents[2]


def sha256(path: Path | str, buf: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(buf), b""):
            h.update(chunk)
    return h.hexdigest()


def write_json(path: Path | str, obj) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def git_commit() -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"], text=True
        ).strip()
    except Exception:
        return "unknown"


def write_asc(path: Path | str, arr: np.ndarray, xll: float, yll: float,
              dx: float, nodata: float = -9999.0, precision: int = 2) -> None:
    """ESRI ASCII，row 0 为北端。LISFLOOD-FP 只读 ASCII。"""
    arr = np.asarray(arr, dtype=np.float64)
    ny, nx = arr.shape
    with open(path, "w", encoding="ascii") as f:
        f.write(f"ncols         {nx}\n")
        f.write(f"nrows         {ny}\n")
        f.write(f"xllcorner     {xll:.{precision}f}\n")
        f.write(f"yllcorner     {yll:.{precision}f}\n")
        f.write(f"cellsize      {dx:.{precision}f}\n")
        f.write(f"NODATA_value  {nodata:.{precision}f}\n")
        fmt = f"%.{precision}f"
        for row in arr:
            f.write("\t".join(fmt % v for v in row))
            f.write("\n")


def read_asc(path: Path | str) -> tuple[np.ndarray, dict]:
    hdr = {}
    with open(path, encoding="ascii") as f:
        for _ in range(6):
            k, v = f.readline().split()
            hdr[k.lower()] = float(v)
        data = np.loadtxt(f)
    hdr["nx"] = int(hdr["ncols"])
    hdr["ny"] = int(hdr["nrows"])
    return data, hdr


def read_raster(path: Path | str, window=None, band: int = 1):
    with rasterio.open(path) as ds:
        arr = ds.read(band, window=window, masked=False)
        meta = {
            "transform": ds.transform,
            "crs": ds.crs,
            "nodata": ds.nodata,
            "width": ds.width,
            "height": ds.height,
            "res": ds.res,
            "bounds": ds.bounds,
            "dtype": ds.dtypes[0],
        }
        return arr, meta


def write_geotiff(path: Path | str, arr: np.ndarray, transform, crs,
                  nodata: float = -9999, dtype: str = "float32",
                  compress: str = "deflate", tiled: bool = True) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    kwargs = dict(
        driver="GTiff", height=arr.shape[0], width=arr.shape[1], count=1,
        dtype=dtype, crs=crs, transform=transform, nodata=nodata,
        compress=compress,
    )
    if tiled:
        kwargs.update(tiled=True, blockxsize=256, blockysize=256)
    with rasterio.open(p, "w", **kwargs) as ds:
        ds.write(arr.astype(dtype), 1)


def new_manifest(script: str, inputs: list[str | Path], outputs: list[str | Path],
                 params: dict | None = None, extra: dict | None = None) -> dict:
    return {
        "script": script,
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "git_commit": git_commit(),
        "inputs": [{"path": str(p), "sha256": sha256(p)} for p in inputs],
        "outputs": [{"path": str(p), "sha256": sha256(p)} for p in outputs],
        "params": params or {},
        "extra": extra or {},
    }
