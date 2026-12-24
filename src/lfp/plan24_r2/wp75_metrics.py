"""WP75: numerical helpers for the M2/M3/M4 coarse-grid roughness closure re-verification.

Pure functions only (numpy).  No formal solver / CUDA / grading file is touched here.

Definitions used downstream (the exact numbers live in the WP75 deliverables):

* ``dissipation_rate`` = friction dissipation proxy
      D* = sum_faces g * n_face**2 * |q|**3 / h_flow**(10/3) * dx**2
  with ``q`` the depth-integrated unit discharge [m2/s] on an internal face and
  ``h_flow = max(z0+h0, z1+h1) - max(z0, z1)`` (LISFLOOD-FP fp_acc convention).
* ``velocity_diagnostics`` = cell-wise depth-averaged speed |q|/h RMSE against the
  5x5 block-mean 10 m fine reference (wet cells only, h > 0.01 m).
* ``wet_fraction_rmse`` = RMSE of the 25-snapshot wet-area fraction series
  (threshold 1e-3 m) against the 10 m fine reference.
* ``exact_effective_K`` = 2-D resistor-network exact effective conductance
  (left fixed 1 / right fixed 0, edge conductance = harmonic mean of the two
  touching cell conductances).  Same definition as WP65 so numbers are comparable.
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as sp
from scipy.sparse.linalg import spsolve

G = 9.81
WET_DEPTH_M = 0.01
SOLVER_DEPTH_THRESHOLD_M = 1e-3


# ---------------------------------------------------------------------------
# dissipation / velocity / wetting-drying diagnostics
# ---------------------------------------------------------------------------
def dissipation_rate(h, z, nfx_int, nfy_int, qx, qy, dx):
    """Friction dissipation proxy for one final state.

    Parameters
    ----------
    h, z : (ny, nx) depth and bed elevation.
    nfx_int : (ny, nx-1) face n for internal x faces (face index 1..nx-1).
    nfy_int : (ny-1, nx) face n for internal y faces.
    qx : (ny, nx+1) depth-integrated discharge [m2/s] on all x faces.
    qy : (ny+1, nx) ditto on all y faces.
    dx : cell size [m].
    """
    h0 = h[:, :-1]; h1 = h[:, 1:]; z0 = z[:, :-1]; z1 = z[:, 1:]
    hf = np.maximum(np.maximum(z0 + h0, z1 + h1) - np.maximum(z0, z1), 0.0)
    q = qx[:, 1:-1]
    m = hf > 1e-6
    d_x = 0.0
    if m.any():
        d_x = float(np.sum(G * (nfx_int[m] ** 2) * (np.abs(q[m]) ** 3) / (hf[m] ** (10.0 / 3.0))) * dx * dx)

    h0 = h[:-1, :]; h1 = h[1:, :]; z0 = z[:-1, :]; z1 = z[1:, :]
    hf = np.maximum(np.maximum(z0 + h0, z1 + h1) - np.maximum(z0, z1), 0.0)
    q = qy[1:-1, :]
    m = hf > 1e-6
    d_y = 0.0
    if m.any():
        d_y = float(np.sum(G * (nfy_int[m] ** 2) * (np.abs(q[m]) ** 3) / (hf[m] ** (10.0 / 3.0))) * dx * dx)
    return float(d_x + d_y)


def velocity_diagnostics(hc, qxc, qyc, hf, qxf, qyf, factor=5, wet=WET_DEPTH_M):
    """Cell-wise depth-averaged speed diagnostics against the 10 m fine reference.

    qxc / qyc : coarse cell-centred |q| components [m2/s] (mean of the two faces).
    qxf / qyf : fine cell-centred components (mean of the two faces of the 10 m grid).
    Returns dict with velocity_rmse_ms, velocity_rel_err, wet_cells.
    """
    nyc, nxc = hc.shape
    u_c = np.where(hc > wet, np.hypot(qxc, qyc) / np.maximum(hc, 1e-12), 0.0)
    u_f = np.where(hf > wet, np.hypot(qxf, qyf) / np.maximum(hf, 1e-12), 0.0)
    u_fb = u_f.reshape(nyc, factor, nxc, factor).mean(axis=(1, 3))
    h_fb = hf.reshape(nyc, factor, nxc, factor).mean(axis=(1, 3))
    m = h_fb > wet
    if not m.any():
        return dict(velocity_rmse_ms=float("nan"), velocity_rel_err=float("nan"), wet_cells=0)
    rmse = float(np.sqrt(np.mean((u_c[m] - u_fb[m]) ** 2)))
    ref = float(u_fb[m].mean())
    return dict(velocity_rmse_ms=rmse,
                velocity_rel_err=float(rmse / max(ref, 1e-12)),
                wet_cells=int(m.sum()))


def wet_fraction_rmse(snaps, wd_snapshots, thresh=SOLVER_DEPTH_THRESHOLD_M):
    """RMSE over the 25-snapshot wet-area fraction series (coarse snaps vs fine wd)."""
    wc = np.array([float((snaps[k] > thresh).mean()) for k in range(len(wd_snapshots))])
    wf = np.array([float((wd_snapshots[k] > thresh).mean()) for k in range(len(wd_snapshots))])
    return float(np.sqrt(np.mean((wc - wf) ** 2)))


# ---------------------------------------------------------------------------
# M3 face-conductance exact reference (2-D resistor network)
# ---------------------------------------------------------------------------
def exact_effective_K(K: np.ndarray) -> float:
    """Exact effective conductance of a 2-D resistor network (left 1 -> right 0).

    Same convention as WP65: edge conductance = harmonic mean of the two touching
    cell conductances; returned K_eff = flux * (nx-1) / ny (unit gradient).
    """
    K = np.asarray(K, dtype=float)
    ny, nx = K.shape
    N = ny * nx
    rows, cols, vals = [], [], []
    b = np.zeros(N)
    for j in range(ny):
        for i in range(nx):
            k = j * nx + i
            if i == 0:
                rows.append(k); cols.append(k); vals.append(1.0); b[k] = 1.0
            elif i == nx - 1:
                rows.append(k); cols.append(k); vals.append(1.0); b[k] = 0.0
            else:
                s = 0.0
                for dj, di in ((0, 1), (0, -1), (1, 0), (-1, 0)):
                    jj, ii = j + dj, i + di
                    if 0 <= jj < ny and 0 <= ii < nx:
                        g = 2 * K[j, i] * K[jj, ii] / max(K[j, i] + K[jj, ii], 1e-12)
                        rows.append(k); cols.append(jj * nx + ii); vals.append(-g); s += g
                rows.append(k); cols.append(k); vals.append(s)
    A = sp.csr_matrix((vals, (rows, cols)), shape=(N, N))
    V = spsolve(A, b).reshape(ny, nx)
    flux = 0.0
    for j in range(ny):
        g = 2 * K[j, nx - 1] * K[j, nx - 2] / max(K[j, nx - 1] + K[j, nx - 2], 1e-12)
        flux += g * (V[j, nx - 2] - V[j, nx - 1])
    return float(flux / ny * (nx - 1))


def face_estimators(K: np.ndarray) -> dict:
    """The five WP65 face-conductance estimators, computed from a cell K field."""
    K = np.asarray(K, dtype=float)
    n = 1.0 / np.maximum(K, 1e-12)
    f_low = float((n <= 0.05).mean())
    n_low = float(n[n <= 0.05].mean()) if f_low > 0 else 0.10
    n_high = float(n[n > 0.05].mean()) if f_low < 1 else 0.10
    return {
        "ARITH_K": float(K.mean()),
        "HARMONIC_K": float(1.0 / np.mean(1.0 / np.maximum(K, 1e-12))),
        "GEOM_K": float(np.exp(np.mean(np.log(np.maximum(K, 1e-12))))),
        "RMS_K": float(np.sqrt(np.mean(K ** 2))),
        "M3_FACE": float(f_low / max(n_low, 1e-4) + (1.0 - f_low) / max(n_high, 1e-4)),
    }
