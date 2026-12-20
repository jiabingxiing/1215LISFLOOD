"""PLAN24-R2：候选—基线多指标对照（同一脚本、同一观测口径；不做单指标总排名）。

所有差值都相对同一二进制下的 C0；并用 C0(生产) ↔ C0(FIXAB) 的数值敏感包络判断差值是否“可分辨”：
只有 |Δ| 超过包络、且在生产与修复二进制下同号时，才把差值记为可归因的变化（robust）。
"""
from __future__ import annotations

from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import common as C
from . import pipeline as P
from . import reach as R

EVENT_T0_H = P.EVENT_START_H      # 48 h
PRE_H = 42.0                      # 事件前基流窗终点（涨水段统计起点）
CELL_CHANGE_M = 0.1               # 淹没差别的最小可分辨水深（预注册描述性阈值下限）
HOO_COLS = ["nse_rise", "rmse_m", "peak_timing_h", "bias_m", "sim_rise_m"]
STATION_NAMES = {"80704000": "宁明", "80704100": "宁明县城", "80703500": "那堪"}
plt.rcParams["font.sans-serif"] = ["Noto Sans CJK SC", "Noto Sans CJK JP", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False


def _cum(t_s, q) -> np.ndarray:
    q = np.nan_to_num(np.asarray(q, float), nan=0.0)
    return np.concatenate([[0.0], np.cumsum(0.5 * (q[1:] + q[:-1]) * np.diff(t_s))])


def rain_rate_m3s(run_dir: Path, times_h: np.ndarray, area_m2: float) -> np.ndarray:
    """控制体上的降雨体积率（m³/s）；求解器对雨强做线性时间插值（InterpolateTimeSeries）。雨强 mm/h → m³/s。"""
    lines = (Path(run_dir) / "net_rain.rain").read_text().splitlines()
    n = int(lines[1].split()[0])
    rain = np.array([[float(x) for x in l.split()] for l in lines[2:2 + n]])
    return np.interp(times_h, rain[:, 1], rain[:, 0]) * 1e-3 * area_m2 / 3600.0


# ---------------------------------------------------------------- 测站 / HOO
def station_table(data: dict) -> pd.DataFrame:
    rows = []
    for rid, d in data.items():
        e = d["eval"]
        for sid, m in e["stations"].items():
            g = m.get("gate") or {}
            rows.append(dict(run_id=rid, label=d["spec"]["label"], binary=d["spec"]["binary"], station_id=sid, name=m.get("name"),
                             nse_rise=m.get("nse_rise"), rmse_rise_m=m.get("rmse_rise_m"), peak_timing_h=m.get("peak_timing_h"),
                             sim_peak_m=m.get("sim_peak_m"), obs_peak_m=m.get("obs_peak_m"), sim_rise_m=m.get("sim_rise_m"),
                             obs_rise_m=m.get("obs_rise_m"), gate_nse=g.get("nse_rise"), gate_rmse=g.get("rmse_rise_m"),
                             gate_peak=g.get("peak_timing_h"), emass=e["emass"], non_design_outlet_share=e.get("non_design_outlet_share"),
                             wd_max_m=d["scan"]["wd_max"], n_wd_nan=d["scan"]["n_wd_nan"], n_wd_negative=d["scan"]["n_wd_negative"]))
    return pd.DataFrame(rows)


def hoo_long(data: dict) -> pd.DataFrame:
    out = []
    for rid, d in data.items():
        m = d["hoo_metrics"].copy()
        m.insert(0, "run_id", rid)
        m.insert(1, "label", d["spec"]["label"])
        m.insert(2, "binary", d["spec"]["binary"])
        out.append(m)
    return pd.concat(out, ignore_index=True)


def _adj_metric(row: dict, col: str) -> float:
    """用于“变好/变差”判断的量：NSE 越大越好；RMSE、|峰时差|、|Bias| 越小越好。"""
    v = row.get(col)
    if v is None or not np.isfinite(v):
        return np.nan
    return abs(v) if col in ("peak_timing_h", "bias_m") else float(v)


def hoo_delta(data: dict, pairs: dict, base_prod: str, base_fix: str) -> pd.DataFrame:
    """pairs = {候选标签: (生产 run_id, FIXAB run_id)}。逐候选 × 指标给出 生产/FIXAB 差值、包络与判读。"""
    b = {bn: data[r]["hoo_metrics"].set_index("candidate_id") for bn, r in (("prod", base_prod), ("fixAB", base_fix))}
    rows = []
    for label, run_ids in pairs.items():
        vals = {}
        for bn, rid in zip(("prod", "fixAB"), run_ids):
            m = data[rid]["hoo_metrics"].set_index("candidate_id")
            for cid in b[bn].index.intersection(m.index):
                for col in HOO_COLS:
                    vals[(bn, cid, col)] = _adj_metric(m.loc[cid], col) - _adj_metric(b[bn].loc[cid], col)
        info = data[run_ids[0]]["hoo_metrics"].set_index("candidate_id")
        for (bn, cid, col), v in vals.items():
            if bn != "prod":
                continue
            rows.append(dict(label=label, candidate_id=cid, station_id=info.loc[cid, "station_id"], geometry_id=info.loc[cid, "geometry_id"],
                             hoo_class=info.loc[cid, "hoo_class"], metric=col, better="↑" if col == "nse_rise" else "↓",
                             delta_prod=v, delta_fixAB=vals.get(("fixAB", cid, col), np.nan)))
    df = pd.DataFrame(rows)
    # 数值包络：C0-FIXAB − C0（同一候选、同一指标）
    env = {}
    for cid in b["prod"].index.intersection(b["fixAB"].index):
        for col in HOO_COLS:
            env[(cid, col)] = _adj_metric(b["fixAB"].loc[cid], col) - _adj_metric(b["prod"].loc[cid], col)
    df["envelope"] = [env.get((r.candidate_id, r.metric), np.nan) for r in df.itertuples()]
    df["envelope_abs"] = df["envelope"].abs()
    ok = np.isfinite(df.delta_prod) & np.isfinite(df.delta_fixAB)
    same = ok & (np.sign(df.delta_prod) == np.sign(df.delta_fixAB)) & (df.delta_prod != 0)
    resolvable = same & (df[["delta_prod", "delta_fixAB"]].abs().min(axis=1) > df.envelope_abs)
    better_sign = np.where(df.better == "↑", 1.0, -1.0)
    df["robust"] = resolvable
    df["verdict"] = np.where(~ok, "no_data", np.where(~resolvable, "within_envelope",
                          np.where(np.sign(df.delta_prod) == better_sign, "improved", "worsened")))
    return df


# ---------------------------------------------------------------- 河段
def section_peaks(sec: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for k, g in sec.groupby("k", sort=True):
        g = g.sort_values("t_h")
        t, q = g.t_h.to_numpy(float), g.Q_n.to_numpy(float)
        ev = (t >= PRE_H) & np.isfinite(q)
        row = dict(k=int(k), s_m=float(g.s_m.iloc[0]), n_valid=int(np.isfinite(q).sum()),
                   frac_Q_negative_event=float((q[ev] < 0).mean()) if ev.any() else np.nan)
        if ev.any():
            qe = np.where(ev, q, -np.inf)
            i = int(np.argmax(qe))
            qp = float(q[i])
            a = float(g.A_wet.iloc[i])
            row.update(Q_peak_m3s=qp, t_peak_event_h=float(t[i] - EVENT_T0_H), A_at_peak_m2=a,
                       v_peak_m_s=(qp / a) if a > 0 else np.nan, Q_min_m3s=float(q[ev].min()),
                       t_Q_min_event_h=float(t[ev][int(np.argmin(q[ev]))] - EVENT_T0_H))
            above = ev & (q >= 0.5 * qp)
            if above.any():
                row["t_rise50_event_h"] = float(t[above][0] - EVENT_T0_H)
                row["t_fall50_event_h"] = float(t[above][-1] - EVENT_T0_H) if q[-1] < 0.5 * qp else np.nan
        for col, nm in (("h_max", "h_max_m"), ("WSE", "WSE_max_m"), ("wet_width", "wet_width_max_m")):
            v = g[col].to_numpy(float)[ev]
            row[nm] = float(np.nanmax(v)) if np.isfinite(v).any() else np.nan
        row["osc_WSE"] = R.oscillation(g.WSE.to_numpy(float)[ev])
        rows.append(row)
    return pd.DataFrame(rows)


def reach_summary(run_dir: Path, led: pd.DataFrame, sec: pd.DataFrame, area_m2: float) -> dict:
    t_h = led.t_h.to_numpy(float)
    t_s = t_h * 3600.0
    S = led.S_Mm3.to_numpy(float) * 1e6
    i0 = max(int(np.argmax(t_h >= EVENT_T0_H)) - 1, 0)
    rain = rain_rate_m3s(run_dir, t_h, area_m2)
    qin = sec[sec.k == sec.k.min()].sort_values("t_h").Q_n.to_numpy(float)
    qout = sec[sec.k == sec.k.max()].sort_values("t_h").Q_n.to_numpy(float)
    err_face = S - (S[0] + _cum(t_s, rain - led.E_side_out_m3s - led.E_end_out_m3s))
    err_tr = S - (S[0] + _cum(t_s, qin - qout + rain - led.E_side_out_m3s))
    scale_in = _cum(t_s, np.clip(qin, 0, None))[-1]
    scale_out = _cum(t_s, np.clip(qout, 0, None))[-1]
    out = dict(
        S_at_event_Mm3=S[i0] / 1e6, S_max_delta_Mm3=float((S[i0:].max() - S[i0]) / 1e6),
        t_S_max_event_h=float(t_h[i0 + int(np.argmax(S[i0:]))] - EVENT_T0_H), S_end_delta_Mm3=float((S[-1] - S[i0]) / 1e6),
        rain_cum_Mm3=float(_cum(t_s, rain)[-1] / 1e6),
        side_out_cum_Mm3=float(_cum(t_s, np.clip(led.E_side_out_m3s, 0, None))[-1] / 1e6),
        side_in_cum_Mm3=float(_cum(t_s, np.clip(-led.E_side_out_m3s, 0, None))[-1] / 1e6),
        side_net_cum_Mm3=float(_cum(t_s, led.E_side_out_m3s)[-1] / 1e6),
        E_side_peak_out_m3s=float(led.E_side_out_m3s.max()), E_side_peak_in_m3s=float(-led.E_side_out_m3s.min()),
        transect_in_cum_Mm3=float(scale_in / 1e6), transect_out_cum_Mm3=float(scale_out / 1e6),
        face_closure_max_abs_Mm3=float(np.abs(err_face).max() / 1e6), face_closure_end_Mm3=float(err_face[-1] / 1e6),
        transect_closure_max_abs_Mm3=float(np.abs(err_tr).max() / 1e6),
        face_closure_max_abs_pct=float(100 * np.abs(err_face).max() / max(scale_in, 1e-9)),
        iso_max_components=int(led.iso_components.max()), iso_max_area_km2=float(led.iso_area_km2.max()),
        iso_mean_components_event=float(led.iso_components.to_numpy()[i0:].mean()),
        t_iso_max_event_h=float(t_h[int(np.argmax(led.iso_components.to_numpy()))] - EVENT_T0_H))
    for c in [c for c in led.columns if c.startswith("face_")]:
        out[f"{c[:-4]}_cum_Mm3"] = float(_cum(t_s, led[c])[-1] / 1e6)
        out[f"{c[:-4]}_peak"] = float(led[c].max())
    for scope in ("all", "roi"):      # 逆链程流量占同 reach 穿面总流量的比例
        up, ab = _cum(t_s, led[f"face_{scope}_up_m3s"])[-1], _cum(t_s, led[f"face_{scope}_same_reach_abs_m3s"])[-1]
        out[f"face_{scope}_up_share_pct"] = float(100 * up / ab) if ab > 0 else 0.0
    return out


# ---------------------------------------------------------------- 淹没 / 输出差
def inundation_compare(a: Path, b: Path, thresholds=(0.1, 0.3, 0.5)) -> dict:
    """b 相对 a 的最大水深/范围/到达/历时差别（描述性；无独立淹没观测）。"""
    za, zb = np.load(Path(a) / "derived" / "inundation.npz"), np.load(Path(b) / "derived" / "inundation.npz")
    ha, hb = za["maxh"], zb["maxh"]
    d = hb - ha
    out = dict(max_depth_a=float(ha.max()), max_depth_b=float(hb.max()), max_abs_dh=float(np.abs(d).max()), mean_signed_dh_all=float(d.mean()),
               n_cells_abs_dh_gt_thr=int((np.abs(d) >= CELL_CHANGE_M).sum()), area_abs_dh_gt_thr_km2=float((np.abs(d) >= CELL_CHANGE_M).sum() * 50.0 ** 2 / 1e6),
               n_raised_gt_thr=int((d >= CELL_CHANGE_M).sum()), n_lowered_gt_thr=int((-d >= CELL_CHANGE_M).sum()),
               rms_dh_wet_either=float(np.sqrt(np.mean(np.square(d[(ha > 0.1) | (hb > 0.1)])))))
    for t in thresholds:
        wa, wb = ha > t, hb > t
        fa, fb = za[f"first_{t}"], zb[f"first_{t}"]
        da, db = za[f"dur_{t}"], zb[f"dur_{t}"]
        both = (fa >= 0) & (fb >= 0)
        dt = float(np.median(np.diff(za["times_h"])))
        out[f"h_gt_{t}"] = dict(area_a_km2=round(float(wa.sum() * 2.5e-3), 3), area_b_km2=round(float(wb.sum() * 2.5e-3), 3),
                                newly_wet_cells=int((wb & ~wa).sum()), newly_dry_cells=int((wa & ~wb).sum()),
                                jaccard=round(float((wa & wb).sum() / max((wa | wb).sum(), 1)), 5),
                                median_d_arrival_h=(float(np.median((fb[both] - fa[both]) * dt)) if both.any() else None),
                                median_d_duration_h=(float(np.median((db[both] - da[both]) * dt)) if both.any() else None),
                                max_abs_d_arrival_h=(float(np.abs(fb[both] - fa[both]).max() * dt) if both.any() else None))
    return out


def output_diff(a: Path, b: Path) -> dict:
    """抽检快照的 max|Δh|、max|ΔQ|（a=基线，b=候选）。"""
    r = C.compare_outputs(a, b)
    return dict(n_compared=r["n_compared"], max_abs_dh=r["wd"]["max_abs_diff"], cells_dh_diff=r["wd"]["n_cells_diff"],
                cells_compared=r["wd"]["n_cells_compared"], frac_cells_dh_diff=r["wd"]["n_cells_diff"] / max(r["wd"]["n_cells_compared"], 1),
                max_abs_dQx=r["qx"]["max_abs_diff"], max_abs_dQy=r["qy"]["max_abs_diff"], bitwise_identical=all(r[k]["bitwise_identical"] for k in ("wd", "qx", "qy")))


# ---------------------------------------------------------------- 图
def fig_hydro(data: dict, order: list, obs: dict, out: Path, title: str):
    fig, axes = plt.subplots(2, 1, figsize=(12.5, 9), sharex=True)
    for ax, sid in zip(axes, ("80704000", "80704100")):
        o = obs[sid]
        bi = int(np.argmin(np.abs(o["t_h"] - EVENT_T0_H)))
        ax.plot(o["t_h"] - EVENT_T0_H, o["Z"] - o["Z"][bi], color="black", lw=2.0, label="观测 ΔZ")
        for rid, col, lw, ls in order:
            st = data[rid]["hoo_stage"]
            g = st[(st.station_id == sid) & (st.hoo_class == "HOO-A")].sort_values("t_h")
            if g.empty:
                continue
            y = g.stage_value.to_numpy(float)
            b = int(np.argmin(np.abs(g.t_h.to_numpy(float) - EVENT_T0_H)))
            nm = f"{data[rid]['spec']['label']} ({data[rid]['spec']['binary']})"
            ax.plot(g.t_h - EVENT_T0_H, y - y[b], color=col, lw=lw, ls=ls, label=nm)
        ax.axvline(0, color="0.5", ls=":", lw=0.8)
        ax.set_title(f"{sid} {STATION_NAMES[sid]}：相对事件起点的水位异常（HOO-A 官方窗口；{title}）", fontsize=10)
        ax.set_ylabel("ΔZ (m)")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8, ncol=3, loc="upper left")
    axes[-1].set_xlabel("事件时间 (h，自 2026-07-03 00:00 +08:00 起)")
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    plt.close(fig)


def fig_qn(data: dict, order: list, out: Path, title: str, geoms: tuple = ("80704000_WEST_LEG", "80704000_EAST_LEG",
                                                                            "80704100_NEAREST_SECTION")):
    fig, axes = plt.subplots(len(geoms), 1, figsize=(12.5, 3.4 * len(geoms)), sharex=True, squeeze=False)
    for ax, gid in zip(axes[:, 0], geoms):
        for rid, col, lw, ls in order:
            f = data[rid]["hoo_flux"]
            g = f[f.geometry_id == gid].sort_values("t_h")
            if g.empty:
                continue
            ax.plot(g.t_h - EVENT_T0_H, g.Q_n_m3s, color=col, lw=lw, ls=ls, label=data[rid]["spec"]["label"] + f" ({data[rid]['spec']['binary']})")
        ax.axvline(0, color="0.5", ls=":", lw=0.8)
        ax.set_title(f"关键断面 {gid}：局部法向通量 Q_n（{title}）", fontsize=10)
        ax.set_ylabel("Q_n (m³/s)")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8, ncol=3)
    axes[-1, 0].set_xlabel("事件时间 (h)")
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    plt.close(fig)


def fig_along(data: dict, order: list, out: Path, title: str):
    fig, axes = plt.subplots(2, 2, figsize=(14, 9))
    panels = (("Q_peak_m3s", "洪峰 Q_n (m³/s)", "o"), ("t_peak_event_h", "洪峰到达时刻 (h，自事件起点)", "o"),
              ("WSE_max_m", "断面最高水位 (m)", None), ("h_max_m", "断面最大水深 (m)", None))
    for ax, (col, lab, _) in zip(axes.ravel(), panels):
        for rid, colr, lw, ls in order:
            pk = data[rid]["reach_peaks"]
            ax.plot(pk.s_m / 1000, pk[col], color=colr, lw=lw, ls=ls, label=data[rid]["spec"]["label"] + f" ({data[rid]['spec']['binary']})")
        ax.set_xlabel("沿程链程 s (km，宁明 → 县城)")
        ax.set_ylabel(lab)
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
    fig.suptitle(f"宁明—县城重点河段沿程量（{title}）", y=1.0)
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    plt.close(fig)


def fig_reach(data: dict, order: list, out: Path, title: str):
    fig, axes = plt.subplots(3, 1, figsize=(12.5, 11), sharex=True)
    for rid, colr, lw, ls in order:
        led = data[rid]["reach_ledger"].sort_values("t_h")
        sec = data[rid]["reach_sections"]
        t = led.t_h.to_numpy(float)
        i0 = max(int(np.argmax(t >= EVENT_T0_H)) - 1, 0)
        nm = data[rid]["spec"]["label"] + f" ({data[rid]['spec']['binary']})"
        axes[0].plot(t - EVENT_T0_H, led.S_Mm3 - led.S_Mm3.iloc[i0], color=colr, lw=lw, ls=ls, label=nm)
        axes[1].plot(t - EVENT_T0_H, led.E_side_out_m3s, color=colr, lw=lw, ls=ls, label=nm)
        for k, stl in ((sec.k.min(), "-"), (sec.k.max(), "--")):
            g = sec[sec.k == k].sort_values("t_h")
            axes[2].plot(g.t_h - EVENT_T0_H, g.Q_n, color=colr, lw=lw, ls=stl, label=nm + (" 上端" if k == sec.k.min() else " 下端"))
    axes[0].set_ylabel("河段槽蓄变化 ΔS (Mm³)"); axes[1].set_ylabel("河道→漫滩净侧向出流 (m³/s)"); axes[2].set_ylabel("端断面 Q_n (m³/s)")
    for ax in axes:
        ax.axvline(0, color="0.5", ls=":", lw=0.8); ax.grid(alpha=0.3); ax.legend(fontsize=8, ncol=2)
    axes[0].set_title(f"宁明—县城河段槽蓄、河道—漫滩交换与端断面通量（{title}）", fontsize=10)
    axes[-1].set_xlabel("事件时间 (h)")
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    plt.close(fig)


def fig_inundation(panels: list, out: Path, title: str):
    """panels = [(title, 2-D array, vmin, vmax, cmap)]。"""
    fig, axes = plt.subplots(1, len(panels), figsize=(6.2 * len(panels), 7.4))
    for ax, (ttl, arr, vmin, vmax, cmap) in zip(np.atleast_1d(axes), panels):
        im = ax.imshow(arr, cmap=cmap, vmin=vmin, vmax=vmax)
        ax.set_title(ttl, fontsize=9.5)
        ax.set_aspect("equal")
        plt.colorbar(im, ax=ax, shrink=0.6, label="m")
    fig.suptitle(title, y=0.98, fontsize=10.5)
    fig.tight_layout()
    fig.savefig(out, dpi=120)
    plt.close(fig)


def fig_hoo_delta(dl: pd.DataFrame, out: Path, title: str):
    metrics = ["nse_rise", "rmse_m", "peak_timing_h"]
    fig, axes = plt.subplots(1, len(metrics), figsize=(6.2 * len(metrics), 6.2), squeeze=False)
    labels = list(dict.fromkeys(dl.label))
    for ax, met in zip(axes[0], metrics):
        sub = dl[dl.metric == met]
        for i, lab in enumerate(labels):
            s = sub[sub.label == lab].reset_index(drop=True)
            x = np.arange(len(s)) + (i - (len(labels) - 1) / 2) * 0.35
            col = "C%d" % i
            ax.hlines(x, s.delta_fixAB, s.delta_prod, color=col, lw=1, alpha=0.6)
            ax.plot(s.delta_fixAB, x, "o", color=col, mfc="none", ms=5, label=f"{lab} FIXAB" if met == metrics[0] else None)
            ax.plot(s.delta_prod, x, "o", color=col, ms=5, label=f"{lab} prod" if met == metrics[0] else None)
            env = s.envelope_abs.max()
            ax.axvspan(-env, env, color="0.85", zorder=0)
        ax.axvline(0, color="k", lw=0.6)
        ax.set_yticks(np.arange(len(sub[sub.label == labels[0]])))
        ax.set_yticklabels([f"{a} {b[-12:]}" for a, b in zip(sub[sub.label == labels[0]].station_id, sub[sub.label == labels[0]].geometry_id)], fontsize=6)
        ax.set_title(f"Δ{met}（候选 − C0；灰带=数值包络）", fontsize=9.5)
        ax.invert_yaxis()
        ax.grid(axis="x", alpha=0.3)
    axes[0, 0].legend(fontsize=7)
    fig.suptitle(title, y=1.0, fontsize=10.5)
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    plt.close(fig)
