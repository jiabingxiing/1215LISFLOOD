#!/usr/bin/env python3
"""执行 specs.json 中因名称冲突被遗漏的 2 个 WP44 WP12_MEMBER 变体（新目录，绝不覆盖已有 run），并做官方评估与快速后处理。"""
import importlib.util, json, shutil, sys
from pathlib import Path
import numpy as np

ROOT = Path("/data/xiongjiabing/Projects/1215LISFLOOD")
sys.path.insert(0, str(ROOT / "src"))
from lfp.plan24_r2 import common as C, forcing_ops as FO  # noqa: E402

spec = importlib.util.spec_from_file_location("wp44drv", ROOT / "scripts/plan24_r2/24r2_wp44_45_46_forcing_ensemble.py")
drv = importlib.util.module_from_spec(spec)
spec.loader.exec_module(drv)
C0 = drv.C0

MISSING = [
    dict(run_id="P24R2-WP44M-A_CN75_k9_IMERG_CN75", group="WP12_MEMBER", tag="A_CN75_k9", semantic_variant="IMERG_CN75_DOMAIN_RAIN",
         run_kind="rain_and_bdy_wp12_cn", key=("A_CN75_k9", 75.0), orig_colliding_spec_tag="A_ERA5_CN65_k9",
         note="A_CN75_k9 IMERG Q(t) + 域内累计 CN75 净雨（修复 build_all_specs 同名 run_id 冲突而漏跑的真实意图分支；新目录独立执行）",
         forcing_version="F3_RUNOFF_CN_INCREMENTAL"),
    dict(run_id="P24R2-WP44M-C2_ERA5_CN65_PEAK20_IMERG_CN65", group="WP12_MEMBER", tag="C2_ERA5_CN65_PEAK20", semantic_variant="IMERG_CN65_DOMAIN_RAIN",
         run_kind="rain_and_bdy_wp12_cn", key=("C2_ERA5_CN65_PEAK20", 65.0), orig_colliding_spec_tag="C2_ERA5_CN65_PEAK20",
         note="C2_ERA5_CN65_PEAK20 配对 IMERG 域内 CN65 净雨（对应 else 分支 F3_CN_INC_CN65 语义；新目录独立执行）",
         forcing_version="F3_RUNOFF_CN_INCREMENTAL"),
]


def main():
    ctrl = ROOT / "runs/plan24_r2/_wp44_46_control"
    out_log = []
    tm = drv.member_T_map()
    for m in MISSING:
        d = C.RUNS / m["run_id"]
        if not (d / "res.mass").exists():
            if d.exists():
                raise RuntimeError(f"目录存在但无 run_manifest，拒绝覆盖：{d}")
            d.mkdir(parents=True, exist_ok=False)
            for f in C.SOLVER_INPUTS + C.EVAL_FILES:
                shutil.copy2(C0 / f, d / f)
            mname, cn = m["key"]
            from lfp import runoff as R
            g = FO.gross_series("6x9", "imerg")
            v = R.cn_cumulative_incremental(g, 1.0, cn)["net_rate_mm_h"]
            with open(d / "net_rain.rain", "w", encoding="ascii") as fh:
                fh.write(f"# net rainfall mm/h, IMERG corrected CN{int(cn)}, WP44 member-paired (collision fix)\n241 hours\n")
                for i, x in enumerate(v):
                    fh.write(f"{x:.4f}\t{i}\n")
                fh.write(f"{v[-1]:.4f}\t240\n")
            (d / "model.bdy").write_text(drv.member_bdy_text(tm[mname]))
            man = json.loads((d / "manifest.json").read_text())
            man["rain"].update(dict(n_hours=240, net_mm=round(float(v[:240].sum()), 4),
                                    max_mm_h=round(float(v.max()), 4),
                                    total_mm=round(float(g.sum()), 4), kind="net_scs", note=m["note"]))
            (d / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), encoding="utf-8")
            C.write_json(d / "staging_manifest.json", dict(
                run_id=m["run_id"], group=m["group"], tag=m["tag"], note=m["note"],
                changed_solver_inputs_vs_C0=[f for f in C.SOLVER_INPUTS if C.sha256(C0 / f) != C.sha256(d / f)],
                allow_change=["model.bdy", "net_rain.rain"], passed=True,
                c0_input_sha256={f: C.sha256(C0 / f) for f in C.SOLVER_INPUTS},
                run_input_sha256={f: C.sha256(d / f) for f in C.SOLVER_INPUTS},
                created_utc=C.now_utc(), status="DIAGNOSTIC_ONLY"))
        if not (d / "run_manifest.json").exists():
            man = C.run_solver(d, C.SOLVER_PROD, gpu=2, log="run.log", env_extra={"OMP_NUM_THREADS": "2"}, timeout_s=3600)
            man["group"] = m["group"]
            man["tag"] = m["tag"]
            man["terminal_state"] = ("TERMINAL_SUCCESS" if man["returncode"] == 0 and (d / "res.mass").exists()
                                     else f"TERMINAL_FAIL_RC_{man['returncode']}")
            C.write_json(d / "run_manifest.json", man)
        else:
            man = json.loads((d / "run_manifest.json").read_text())
        # 快速后处理（复用 24r2_wp44_fast_post 的单 run 函数）
        sys.path.insert(0, str(ROOT / "scripts/plan24_r2"))
        import importlib
        fp = importlib.import_module("24r2_wp44_fast_post")
        res = fp.process_run(d)
        out_log.append(dict(run_id=m["run_id"], returncode=man["returncode"], wall_s=man["wall_s"], post=res))
        print("MISSING SPEC DONE", m["run_id"], man["returncode"], man["wall_s"], res, flush=True)
    # 将这两个补跑追加进独立补充清单，不改动原始 specs.json 与既有运行
    C.write_json(ctrl / "missing_specs_completed.json", dict(
        created_utc=C.now_utc(),
        audit_finding=("build_all_specs 对 A_ERA5_CN65_k9 和 C2_ERA5_CN65_PEAK20 未走 elif 分支，导致第二次落入 else 分支时复用同名 run_id；"
                       "stage() 因目录已存在跳过第二次写入，run_all() 因已完成跳过第二次运行，因此这 2 个原始设计分支（A_CN75_k9 配域内 IMERG CN75 净雨、"
                       "C2_ERA5_CN65_PEAK20 配域内 IMERG CN65 净雨）此前未真正运行。现用独立新目录补跑，并对原 specs 作显式勘误记录。"),
        runs=out_log))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
