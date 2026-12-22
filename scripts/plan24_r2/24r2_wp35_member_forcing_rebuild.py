#!/usr/bin/env python3
"""WP35：WP12 20 成员 forcing 一致性重建（新建诊断版本，不改旧输出）。

A 层：旧 20 个 WP12 run 标记 STALE_FOR_REVISED_RAIN_FORCING（中央账本，不写历史目录）；
      逐成员记录 Q(t) 降雨源/损失模型/net_rain 版本/bdy 哈希/二进制；
      核对 3/20 t=48 h 锚定偏离的根因；登记 80703400 discharge 角色缺口。
B 层：新建 P24R2-WP35-<member>：Q(t) 沿用 WP12 成员 bdy（不改数值），
      2D net_rain 换成与各成员 Q(t) 一致的修正雨量（IMERG CN60/65/75 或 ERA5）；
      先 3 个 96 h smoke，再 240 h 全窗口；B_alpha1.0 与 WP17R(R1) 恒等，只读复用。

用法：
  python ... build          # 写净雨文件 + 暂存 19 个新成员 + 3 个 smoke
  python ... smoke          # 跑 3 个 smoke（前台）
  python ... run            # 跑 17 个全窗口成员（后台/串行两两）
  python ... post           # eval + 表 + 报告 + manifest
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from lfp.losses import scs_net_rain  # noqa: E402
from lfp.plan24_r2 import common as C  # noqa: E402
from lfp.plan24_r2 import pipeline as P  # noqa: E402

REP = ROOT / "reports/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
RAIN = ROOT / "data/processed/plan24_r2/rain_semantics"
RUNS = ROOT / "runs/plan24_r2"
C0 = RUNS / "P24R2-C0-E2-BASE"
R1 = RUNS / "P24R2-WP17R-E2-RAIN-SEM-DIAG"
WP = "P24R2-WP35-"
AREA = 1485 * 1075 * 2500.0
BASE_H = 48

# 成员 → 与 Q(t) 一致的 2D 降雨语义（WP12 build_series 的来源配对）
MEMBER_RAIN = {
    "A_CN60_k5": "imerg60", "A_CN60_k9": "imerg60", "A_CN60_k14": "imerg60",
    "A_CN65_k5": "imerg65", "A_CN65_k9": "imerg65", "A_CN65_k14": "imerg65",
    "A_CN75_k5": "imerg75", "A_CN75_k9": "imerg75", "A_CN75_k14": "imerg75",
    "A_ERA5_CN65_k9": "era5",
    "B_alpha1.0": "imerg65", "B_alpha0.7": "imerg65",
    "P_PEAK_PLUS20": "imerg65", "P_VOL_MINUS20": "imerg65", "P_WIDTH_X1P5": "imerg65",
    "P_EARLY4": "imerg65", "P_LATE4": "imerg65",
    "C1_IMERG_CN65_PEAK20_WIDTH150": "imerg65", "C2_ERA5_CN65_PEAK20": "era5",
    "C3_IMERG_CN75_EARLY4": "imerg75",
}
SMOKE = ["A_CN60_k5", "A_CN65_k9", "B_alpha0.7"]
IDENTITY = "B_alpha1.0"  # 修正雨量 + C0 upstream = WP17R R1，只读复用


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha(p: Path) -> str:
    return C.sha256(p)


def _imerg_series() -> dict:
    import importlib.util
    spec = importlib.util.spec_from_file_location("wp17r", ROOT / "scripts/plan24_r2/24r2_wp17r_rain_semantics_diag.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m.series()


def write_rain_files() -> dict:
    """生成与 6×9 模型域一致的修正净雨（241 行，末点追加）。"""
    s = _imerg_series()
    out = {}
    for tag, cn in (("imerg60", 60.0), ("imerg65", 65.0), ("imerg75", 75.0)):
        v = np.round(scs_net_rain(s["new_rt"], cn=cn), 4)
        p = RAIN / f"wp35_net_rain_{tag}.rain"
        with open(p, "w", encoding="ascii") as fh:
            fh.write(f"# net rainfall mm/h, source=imerg, kind=net_scs_CN{int(cn)}, E2, WP35 forcing-consistent\n")
            fh.write(f"{len(v) + 1} hours\n")
            for i, x in enumerate(v):
                fh.write(f"{x:.4f}\t{i}\n")
            fh.write(f"{v[-1]:.4f}\t{len(v)}\n")
        out[tag] = dict(path=str(p.relative_to(ROOT)), sha256=_sha(p),
                        sum240=float(v.sum()), max=float(v.max()), cn=int(cn),
                        note="6x9 trimmed 模型域 cos(lat) 面平均；T<48 有效雨为 0（SCS 事件累计）")
    # ERA5：沿用 C0 的 12 点 AOI 面平均（无 6x9 栅格，空间掩膜不一致，已显式登记）
    src = ROOT / "data/processed/forcing/E2_era5_net_scs.rain"
    lines = src.read_text().splitlines()
    n = int(lines[1].split()[0])
    a = np.array([[float(x) for x in l.split()] for l in lines[2:2 + n]])
    v = a[:240, 0]
    p = RAIN / "wp35_net_rain_era5.rain"
    with open(p, "w", encoding="ascii") as fh:
        fh.write("# net rainfall mm/h, source=ERA5, kind=net_scs_CN65, E2, WP35 member forcing\n")
        fh.write(f"{len(v) + 1} hours\n")
        for i, x in enumerate(v):
            fh.write(f"{x:.4f}\t{i}\n")
        fh.write(f"{v[-1]:.4f}\t{len(v)}\n")
    out["era5"] = dict(path=str(p.relative_to(ROOT)), sha256=_sha(p), sum240=float(v.sum()),
                       max=float(v.max()), cn=65, source_file=str(src.relative_to(ROOT)),
                       note="ERA5 12 点 AOI 面平均（非 6x9 裁剪域）；Q(t) 用 1272.4 子流域 ERA5，"
                            "空间掩膜不同，属未解决的数据溯源限制")
    return out


def _wp12():
    import importlib.util
    spec = importlib.util.spec_from_file_location("wp12", ROOT / "scripts/plan24_r2/24r2_wp12_full_transit.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def member_series() -> dict:
    """复用 WP12 build_series（逐位同 Q(t)）；返回 members + anchor 诊断。"""
    m = _wp12()
    built = m.build_series()
    s = built["series"]
    rows = []
    for name in m.ALL:
        a = s[name]
        T = np.asarray(a["T"], float)
        q = np.asarray(a["q"], float)
        rows.append(dict(
            member=name, structure=a["structure"], params=json.dumps(a["params"], ensure_ascii=False),
            t48=float(T[BASE_H]), t48_contract=206.0,
            anchor_ok=bool(abs(T[BASE_H] - 206.0) < 1e-9),
            pre48_dev=float(np.max(np.abs(T[:BASE_H] - 206.0))),
            q_member_peak=float(q[BASE_H:].max()),
            q_member_peak_t=int(q[BASE_H:].argmax() + BASE_H),
            q_member_volume_m3=float(q.sum() * 3600.0),
            q_pre48_zero=bool(np.max(np.abs(q[:BASE_H] - a["b0"])) < 1e-9),
        ))
    return dict(rows=rows, series=s, all=m.ALL, meta=m.build_series()["meta"])


def _rain_for(member: str) -> Path:
    tag = MEMBER_RAIN[member]
    return RAIN / f"wp35_net_rain_{tag}.rain"


def _stage(member: str, dst: Path) -> dict:
    """从 C0 复制，替换 model.bdy（成员 Q，逐位同 WP12）与 net_rain.rain（修正语义）。"""
    src_member = RUNS / f"P24R2-WP12-{member}"
    assert src_member.is_dir(), src_member
    if dst.exists() and any(dst.iterdir()):
        raise FileExistsError(f"目录非空，拒绝复用：{dst}")
    dst.mkdir(parents=True, exist_ok=True)
    for f in C.SOLVER_INPUTS + C.EVAL_FILES:
        if f in ("model.bdy", "net_rain.rain"):
            continue
        shutil.copy2(C0 / f, dst / f)
    shutil.copy2(src_member / "model.bdy", dst / "model.bdy")
    rain = _rain_for(member)
    shutil.copy2(rain, dst / "net_rain.rain")
    # manifest.json 是评估元数据（非 solver 输入）；更新 rain 块以反映实际语义，原值另存
    man = json.loads((dst / "manifest.json").read_text())
    old_rain = json.loads(json.dumps(man.get("rain", {})))
    rain_lines = (dst / "net_rain.rain").read_text().splitlines()
    n = int(rain_lines[1].split()[0])
    v = np.array([float(l.split()[0]) for l in rain_lines[2:2 + n]])
    tag = MEMBER_RAIN[member]
    gross = {"imerg60": 116.9516, "imerg65": 116.9516, "imerg75": 116.9516, "era5": 160.0}[tag]
    man["rain"].update(dict(source="era5" if tag == "era5" else "imerg",
                            kind="net_scs", n_hours=240,
                            total_mm=gross, net_mm=round(float(v[:240].sum()), 4),
                            max_mm_h=round(float(v.max()), 4),
                            pre_event_note="WP35: 2D rain 与成员 Q(t) 的降雨产品/CN/时窗一致（修正语义）"))
    man["rain"]["applied_net_mm"] = round(float(0.5 * v[0] + v[1:-1].sum() + 1.5 * v[-1]), 2)
    man["wp35"] = dict(member=member, rain_tag=MEMBER_RAIN[member],
                       q_only_change="model.bdy (member Q, 同 WP12)", rain_semantics="WP33 corrected",
                       diagnostic_only=True, old_rain=old_rain)
    (dst / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
    rep = {}
    for f in C.SOLVER_INPUTS:
        c0h, runh = _sha(C0 / f), _sha(dst / f)
        rep[f] = dict(c0_sha256=c0h, run_sha256=runh, identical=(c0h == runh),
                      changed_by="member_Q" if f == "model.bdy" else ("rain_semantics" if f == "net_rain.rain" else None))
    rep["manifest.json"] = dict(c0_sha256=_sha(C0 / "manifest.json"), run_sha256=_sha(dst / "manifest.json"),
                               identical=_sha(C0 / "manifest.json") == _sha(dst / "manifest.json"),
                               changed_by="eval_metadata_only")
    bad = [f for f, r in rep.items() if f not in ("model.bdy", "net_rain.rain", "manifest.json") and not r["identical"]]
    assert not bad, bad
    assert rep["model.bdy"]["run_sha256"] == _sha(src_member / "model.bdy")
    C.write_json(dst / "staging_manifest.json", dict(
        run_id=dst.name, member=member, member_q_bdy_from=str(src_member.relative_to(ROOT)),
        rain_file=str(rain.relative_to(ROOT)), rain_sha256=_sha(rain), files=rep,
        two_factor_vs_c0=["model.bdy", "net_rain.rain"],
        single_factor_vs_wp12=["net_rain.rain"],
        single_factor_vs_wp34_r1=["model.bdy"],
        passed=True, created_utc=now(),
        meta=dict(wp="WP35", structure=None, status="DIAGNOSTIC_ONLY")))
    return rep


def build() -> int:
    rain = write_rain_files()
    ms = member_series()
    stale = []
    for name in ms["all"]:
        d = RUNS / f"P24R2-WP12-{name}"
        stale.append(dict(member=name, dir=str(d.relative_to(ROOT)),
                          old_bdy_sha256=_sha(d / "model.bdy") if (d / "model.bdy").exists() else None,
                          old_rain_sha256=_sha(d / "net_rain.rain") if (d / "net_rain.rain").exists() else None,
                          marked="STALE_FOR_REVISED_RAIN_FORCING",
                          marking_sidecar_written=False,
                          note="历史输出/哈希原样保留；标记仅写中央账本，不写入历史目录"))
    C.write_json(MAN / "wp35_stale_marking.json", dict(
        wp="WP35", created_utc=now(), n=len(stale), members=stale,
        marking_policy="central ledger only; no file written inside historical P24R2-WP12-* dirs",
        why="WP28: 20/20 模型 2D net_rain 仍为 C0 旧（2× 高估）语义；Q(t) 与 2D rain 不一致"))

    staged = []
    for name in ms["all"]:
        if name == IDENTITY:
            continue
        dst = RUNS / f"{WP}{name}"
        if dst.exists() and any(dst.iterdir()):
            staged.append(dict(member=name, dir=str(dst.relative_to(ROOT)), status="EXISTS"))
            continue
        _stage(name, dst)
        staged.append(dict(member=name, dir=str(dst.relative_to(ROOT)), status="STAGED"))

    # 3 个 96 h smoke（雨从 t=48 开始，96 h 能覆盖 48 h 有效降雨）
    smk = []
    for name in SMOKE:
        dst = RUNS / f"{WP}{name}-SMOKE96H"
        if dst.exists() and any(dst.iterdir()):
            smk.append(dict(member=name, dir=str(dst.relative_to(ROOT)), status="EXISTS"))
            continue
        src = RUNS / f"{WP}{name}"
        dst.mkdir(parents=True, exist_ok=True)
        for f in C.SOLVER_INPUTS + C.EVAL_FILES + ["staging_manifest.json"]:
            shutil.copy2(src / f, dst / f)
        par = (dst / "run.par").read_text().splitlines()
        out = [f"sim_time\t{96 * 3600}" if l.startswith("sim_time") else l for l in par]
        (dst / "run.par").write_text("\n".join(out) + "\n")
        C.write_json(dst / "smoke_meta.json", dict(
            wp="WP35", kind="SMOKE96H", hours=96, parent=src.name, member=name,
            note="96 h 短窗链验证（雨始于 t=48），不是全事件结论", created_utc=now()))
        smk.append(dict(member=name, dir=str(dst.relative_to(ROOT)), status="STAGED"))
    C.write_json(MAN / "wp35_staging.json", dict(
        wp="WP35", created_utc=now(), rain_files=rain, members=staged, smokes=smk,
        members_all=list(ms["all"]), identity_member=IDENTITY,
        identity_note="B_alpha1.0（修正 CN65 雨量 + C0 upstream）≡ WP34 R1 / WP17R，只读复用不重跑"))
    print(json.dumps(dict(done=True, staged=len(staged), smokes=len(smk), rain=list(rain)), ensure_ascii=False))
    return 0


def _run_one(args):
    i, name, kind = args
    d = RUNS / (f"{WP}{name}-SMOKE96H" if kind == "smoke" else f"{WP}{name}")
    if (d / "res.mass").exists():
        return name, "exists"
    gpu = 2 + (i % 2)
    man = C.run_solver(d.resolve(), C.SOLVER_PROD.resolve(), gpu=gpu, log="run.log")
    C.write_json(d / "run_manifest.json", man)
    return name, dict(rc=man["returncode"], wall=man["wall_s"], gpu=gpu)


def run(kind: str) -> int:
    ms = member_series()
    names = SMOKE if kind == "smoke" else [m for m in ms["all"] if m != IDENTITY]
    jobs = [(i, n, kind) for i, n in enumerate(names)]
    out = {}
    with ThreadPoolExecutor(max_workers=2) as ex:
        for n, r in ex.map(_run_one, jobs):
            out[n] = r
            print("solve", n, r, flush=True)
    C.write_json(MAN / f"wp35_{kind}_runs.json", dict(wp="WP35", kind=kind, created_utc=now(), runs=out))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "smoke", "run", "post"])
    a = ap.parse_args()
    if a.cmd == "build":
        raise SystemExit(build())
    if a.cmd in ("smoke", "run"):
        raise SystemExit(run(a.cmd))
    raise SystemExit("post 由 24r2_wp35_post.py 完成")
