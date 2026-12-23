"""ctypes 封装 C++17 from_chars mmap ASCII 读取器（与 np.loadtxt 逐位一致，已验证）。"""
from __future__ import annotations
import ctypes
from pathlib import Path
import numpy as np

_LIB_PATH = Path(__file__).resolve().parents[2] / "data/derived/plan24_r2/lib/libfast_asc.so"
_LIB = ctypes.CDLL(str(_LIB_PATH))
_LIB.read_asc_c.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_double), ctypes.POINTER(ctypes.c_long)]


def read_asc(path: Path | str, with_meta: bool = False):
    p = Path(path)
    # 先读 header 拿尺寸
    hdr = {}
    with open(p, "rb") as f:
        for _ in range(6):
            k, v = f.readline().decode("ascii").split()
            hdr[k.lower()] = float(v)
    nr, nc = int(hdr["nrows"]), int(hdr["ncols"])
    out = np.empty(nr * nc, dtype=np.float64)
    meta = np.zeros(8, dtype=np.int64)
    rc = _LIB.read_asc_c(str(p).encode(), out.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
                         meta.ctypes.data_as(ctypes.POINTER(ctypes.c_long)))
    if rc != 0:
        raise RuntimeError(f"read_asc_c failed rc={rc} on {p}")
    arr = out.reshape(nr, nc)
    if with_meta:
        s = float(np.frombuffer(np.array(meta[2]).tobytes(), dtype=np.float64)[0])
        mn = float(np.frombuffer(np.array(meta[3]).tobytes(), dtype=np.float64)[0])
        mx = float(np.frombuffer(np.array(meta[4]).tobytes(), dtype=np.float64)[0])
        return arr, dict(sum=s, min=mn, max=mx, n_nan=int(meta[5]), n_inf=int(meta[6]), n_neg=int(meta[7])), hdr
    return arr
