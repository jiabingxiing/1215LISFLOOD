#!/usr/bin/env python3
"""PLAN23 P23-07 §11.1–11.4：FV1 合成基准（ACC vs FV1，同输入、无独立调参）。

三个基准（50 m 网格，脚本生成并哈希登记）：
  S1 straight_channel : 直槽 + 上游 QVAR + 下游 FREE（含回水/出流）
  S2 dry_wet_front    : 薄层陡坡向干区推进（dry-check / 负深截断路径）
  S3 nodata           : 内部 NoData 孔洞 + 点源入流 + drain_nodata

每个算例分别运行 CUDA ACC（acceleration+cuda）与 CUDA FV1（fv1+cuda），
使用同一生产二进制（models/lisflood-fp-8.3/build/lisflood，float）与同一
数值参数；仅 solver 标志不同。运行期间采样 GPU 峰值显存/利用率与进程 CPU
利用率，记录输出体量，写入 runs/diagnostics/PLAN23/S07_synthetic_results.json。

全部为 diagnostic_only：不触碰基线 runs/E2、不写任何正式门禁文件。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from lfp.io import sha256, write_asc, write_json  # noqa: E402

BIN = ROOT / "models/lisflood-fp-8.3/build/lisflood"
OUT = ROOT / "runs/diagnostics/PLAN23"
NODATA = -9999.0
GPU = 2


def par_items(solver: str, sim=3600, saveint=600, massint=60, extra=None):
    p = [
        ("DEMfile", "dem.dem"), ("resroot", "res"), ("dirroot", "."),
        ("initial_tstep", "5"), ("cfl", "0.7"), ("massint", str(massint)),
        ("nodata_elevation", str(NODATA)), ("drain_nodata", None),
        ("ascii_out", None), ("output_precision", "6"),
        ("sim_time", str(sim)), ("saveint", str(saveint)), ("maxint", str(sim)),
        ("qoutput", None),
    ]
    if solver == "acc":
        p.append(("acceleration", None))
    else:
        p.append(("fv1", None))
    p.append(("cuda", None))
    if extra:
        p += extra
    return p


def write_par(d: Path, items):
    text = "# PLAN23 S07 synthetic benchmark (diagnostic_only)\n"
    for k, v in items:
        text += f"{k}\t{v}\n" if v is not None else f"{k}\n"
    (d / "run.par").write_text(text)


def case_s1(d: Path):
    """直槽 + 上游 QVAR + 下游 FREE（回水/出流）。"""
    ny, nx = 120, 360
    dem = np.full((ny, nx), 10.0)
    dem[48:72, :] = 9.0
    h0 = np.zeros((ny, nx))
    h0[48:72, 0:60] = 0.5
    write_asc(d / "dem.dem", dem, 0, 0, 50, nodata=NODATA, precision=3)
    write_asc(d / "start.wd", h0, 0, 0, 50, nodata=NODATA, precision=6)
    # BCI 坐标为物理坐标：W/E 行给出 y0 y1；湿带位于 y=2400–3600
    (d / "model.bci").write_text(
        "W 2400.00 3600.00 QVAR inflow\nE 2400.00 3600.00 FREE -1\n")
    (d / "model.bdy").write_text(
        "# boundary\ninflow\n2 seconds\n"
        "0.2000\t0.0\n0.2000\t3600.0\n")
    return par_items("acc", sim=86400, saveint=21600, extra=[
        ("startfile", "start.wd"), ("bcifile", "model.bci"),
        ("bdyfile", "model.bdy")])


def case_s2(d: Path):
    """薄层陡坡向干区推进：dry-check / 负深截断。"""
    ny, nx = 120, 360
    col = np.arange(nx)[None, :]
    dem = 10.0 - 3.0 * col * np.ones((ny, 1))
    h0 = np.zeros((ny, nx))
    h0[:, 0:36] = 0.002
    write_asc(d / "dem.dem", dem, 0, 0, 50, nodata=NODATA, precision=3)
    write_asc(d / "start.wd", h0, 0, 0, 50, nodata=NODATA, precision=6)
    items = par_items("acc", sim=86400, saveint=21600, extra=[
        ("startfile", "start.wd")])
    items = [(k, ("20" if v == "5" else v)) if k == "initial_tstep" else (k, v)
             for k, v in items]
    items = [x for x in items if x[0] != "depththresh"] + [("depththresh", "1e-3")]
    return items


def case_s3(d: Path):
    """NoData 孔洞 + 点源入流 + drain_nodata。"""
    ny, nx = 120, 360
    dem = np.full((ny, nx), 9.0)
    dem[:, 180:240] = NODATA
    h0 = np.zeros((ny, nx))
    h0[:, 0:120] = 1.0
    write_asc(d / "dem.dem", dem, 0, 0, 50, nodata=NODATA, precision=3)
    write_asc(d / "start.wd", h0, 0, 0, 50, nodata=NODATA, precision=6)
    (d / "model.bci").write_text("P 3025.00 3025.00 QVAR inflow\n")
    (d / "model.bdy").write_text(
        "# source\ninflow\n2 seconds\n0.2000\t0.0\n0.2000\t3600.0\n")
    return par_items("acc", sim=86400, saveint=21600, extra=[
        ("startfile", "start.wd"), ("bcifile", "model.bci"),
        ("bdyfile", "model.bdy")])


CASES = {"S1": case_s1, "S2": case_s2, "S3": case_s3}
CASE_DESC = {
    "S1": "straight channel + upstream QVAR + downstream FREE (backwater/outflow)",
    "S2": "wet/dry front on steep thin film (dry-check / negative clip path)",
    "S3": "internal NoData hole + point-source QVAR + drain_nodata",
}


class Monitor:
    """Sample process GPU memory and CPU utilization while the solver runs."""

    def __init__(self, pid: int, gpu: int):
        self.pid = pid
        self.gpu = gpu
        self.stop = threading.Event()
        self.samples = []
        self.t = threading.Thread(target=self._run, daemon=True)

    def _read_cpu(self):
        try:
            st = Path(f"/proc/{self.pid}/stat").read_text().split()
            return int(st[13]) + int(st[14])
        except Exception:  # noqa: BLE001
            return None

    def _gpu_mem(self):
        """整卡显存占用（MB）。GPU 2 空闲，运行期间增量即本进程峰值。"""
        try:
            out = subprocess.run(
                ["nvidia-smi", f"--id={self.gpu}",
                 "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5).stdout
            return float(out.splitlines()[0].strip())
        except Exception:  # noqa: BLE001
            return None

    def _gpu_util(self):
        """本进程的 SM 利用率（pmon），以及整卡利用率。"""
        sm = None
        card = None
        try:
            out = subprocess.run(["nvidia-smi", "pmon", "-c", "1"],
                                 capture_output=True, text=True, timeout=5).stdout
            for line in out.splitlines():
                parts = line.split()
                if len(parts) >= 9 and parts[0] == str(self.gpu):
                    if parts[1] == str(self.pid):
                        try:
                            sm = float(parts[3])
                        except ValueError:
                            sm = None
        except Exception:  # noqa: BLE001
            pass
        try:
            out = subprocess.run(
                ["nvidia-smi", f"--id={self.gpu}",
                 "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5).stdout
            card = float(out.splitlines()[0].strip())
        except Exception:  # noqa: BLE001
            pass
        return sm, card

    def _run(self):
        clk = os.sysconf("SC_CLK_TCK")
        last_cpu, last_t = self._read_cpu(), time.time()
        while not self.stop.is_set():
            cpu_pct = None
            cur = self._read_cpu()
            now = time.time()
            if cur is not None and last_cpu is not None and now > last_t:
                cpu_pct = 100.0 * (cur - last_cpu) / clk / (now - last_t)
                last_cpu, last_t = cur, now
            mem = self._gpu_mem()
            sm, card = self._gpu_util()
            self.samples.append(dict(t=now, cpu_pct=cpu_pct,
                                     gpu_card_mem_mb=mem,
                                     gpu_util_pct=sm,
                                     gpu_card_util_pct=card))
            time.sleep(0.25)

    def start(self):
        self.t.start()

    def finish(self):
        self.stop.set()
        self.t.join(timeout=5)
        s = self.samples
        def mx(k):
            v = [x[k] for x in s if x.get(k) is not None]
            return max(v) if v else None
        def mean(k):
            v = [x[k] for x in s if x.get(k) is not None]
            return float(sum(v) / len(v)) if v else None
        base_mem = s[0].get("gpu_card_mem_mb") if s else None
        peak_mem = mx("gpu_card_mem_mb")
        return dict(
            n_samples=len(s),
            gpu_card_mem_base_mb=base_mem,
            gpu_peak_mem_mb=peak_mem,
            gpu_peak_mem_delta_mb=((peak_mem - base_mem)
                                   if (peak_mem is not None and base_mem is not None)
                                   else None),
            gpu_util_max_pct=mx("gpu_util_pct"),
            gpu_util_mean_pct=mean("gpu_util_pct"),
            gpu_card_util_max_pct=mx("gpu_card_util_pct"),
            cpu_util_max_pct=mx("cpu_pct"),
            cpu_util_mean_pct=mean("cpu_pct"))


def run_one(case: str, solver: str, ts: str) -> dict:
    name = f"S07-{case}_{solver}_{ts}"
    d = OUT / name
    if d.exists():
        raise FileExistsError(f"run dir exists, refusing to overwrite: {d}")
    d.mkdir(parents=True)
    items = CASES[case](d)
    if solver == "fv1":
        items = [(k, v) for k, v in items if k != "acceleration"] + [("fv1", None)]
        # keep cuda at end
        items = [x for x in items if x[0] != "cuda"] + [("cuda", None)]
    else:
        items = [x for x in items if x[0] != "acceleration"] + [
            ("acceleration", None), ("cuda", None)]
    write_par(d, items)
    inputs = {}
    for f in ("dem.dem", "start.wd", "run.par", "model.bci", "model.bdy"):
        p = d / f
        if p.exists():
            inputs[f] = dict(sha256=sha256(p), bytes=p.stat().st_size)
    env = dict(os.environ)
    env["CUDA_VISIBLE_DEVICES"] = str(GPU)
    env.pop("PLAN23_AUDIT_DIR", None)
    t0 = time.time()
    with open(d / "stdout.log", "w") as fo, open(d / "stderr.log", "w") as fe:
        p = subprocess.Popen([str(BIN), "run.par"], cwd=d, env=env,
                             stdout=fo, stderr=fe)
        mon = Monitor(p.pid, GPU)
        mon.start()
        rc = p.wait(timeout=1800)
        perf = mon.finish()
    wall = time.time() - t0
    perf.update(wall_s=round(wall, 3), exit_code=rc,
                gpu=GPU, binary=str(BIN.relative_to(ROOT)),
                binary_sha256=sha256(BIN))
    (d / "time.log").write_text(
        f"real\t{wall:.3f}s\n" + json.dumps(perf, ensure_ascii=False, indent=1) + "\n")
    out_bytes = sum(f.stat().st_size for f in d.glob("res-*"))
    out_bytes += sum(f.stat().st_size for f in d.glob("res.*"))
    perf["output_bytes"] = int(out_bytes)
    perf["output_files"] = int(len(list(d.glob("res-*"))) + len(list(d.glob("res.*"))))
    write_json(d / "perf.json", dict(run=name, case=case, solver=solver, **perf))
    rec = dict(case=case, solver=solver, run=name,
               run_dir=str(d.relative_to(ROOT)), description=CASE_DESC[case],
               inputs=inputs, perf=perf)
    return rec


def summarize(records: list[dict]) -> dict:
    from lfp.metrics import read_asc_plain, read_mass
    cases = {}
    for rec in records:
        d = ROOT / rec["run_dir"]
        wds = sorted(d.glob("res-*.wd"))
        if not wds:
            rec["status"] = "no_output"
            continue
        last, _ = read_asc_plain(wds[-1])
        first, _ = read_asc_plain(wds[0])
        dem, _ = read_asc_plain(d / "dem.dem")
        valid = np.abs(dem - NODATA) >= 1e-6
        rec.update(
            status="ok" if rec["perf"]["exit_code"] == 0 else "failed",
            n_wd=len(wds),
            storage_first_m3=float(first.sum() * 2500.0),
            storage_last_m3=float(last.sum() * 2500.0),
            storage_last_valid_m3=float(last[valid].sum() * 2500.0),
            wet_cells=int((last > 0).sum()),
            negative_cells=int((last < 0).sum()),
            nan_cells=int(np.isnan(last).sum()),
            max_depth_m=float(np.nanmax(last)),
        )
        mp = d / "res.mass"
        if mp.exists():
            m = read_mass(mp)
            rec.update(n_mass_rows=int(len(m)),
                       mass_last_V=float(m.V.iloc[-1]),
                       mass_last_Qin=float(m.Qin.iloc[-1]),
                       mass_last_Qout=float(m.Qout.iloc[-1]))
        rec["last_wd"] = str(wds[-1].relative_to(ROOT))
        cases.setdefault(rec["case"], {}).setdefault(rec["solver"], rec)
    # ACC vs FV1 per case
    comp = {}
    for case, solvers in cases.items():
        if "acc" in solvers and "fv1" in solvers:
            a = ROOT / solvers["acc"]["run_dir"] / "res-0005.wd"
            f = ROOT / solvers["fv1"]["run_dir"] / "res-0005.wd"
            if not a.exists():
                a = sorted((ROOT / solvers["acc"]["run_dir"]).glob("res-*.wd"))[-1]
            if not f.exists():
                f = sorted((ROOT / solvers["fv1"]["run_dir"]).glob("res-*.wd"))[-1]
            ha, _ = read_asc_plain(a)
            hf, _ = read_asc_plain(f)
            diff = hf - ha
            comp[case] = dict(
                n_wd_acc=solvers["acc"]["n_wd"], n_wd_fv1=solvers["fv1"]["n_wd"],
                storage_last_acc_m3=solvers["acc"]["storage_last_valid_m3"],
                storage_last_fv1_m3=solvers["fv1"]["storage_last_valid_m3"],
                storage_ratio_fv1_over_acc=(
                    solvers["fv1"]["storage_last_valid_m3"]
                    / solvers["acc"]["storage_last_valid_m3"]
                    if solvers["acc"]["storage_last_valid_m3"] else None),
                wd_max_abs_diff_m=float(np.nanmax(np.abs(diff))),
                wd_rmse_m=float(np.sqrt(np.nanmean(diff * diff))),
                wet_acc=solvers["acc"]["wet_cells"],
                wet_fv1=solvers["fv1"]["wet_cells"],
                negative_acc=solvers["acc"]["negative_cells"],
                negative_fv1=solvers["fv1"]["negative_cells"],
                wall_acc_s=solvers["acc"]["perf"]["wall_s"],
                wall_fv1_s=solvers["fv1"]["perf"]["wall_s"],
            )
    return dict(cases=cases, acc_vs_fv1=comp)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", default="S1,S2,S3")
    ap.add_argument("--solvers", default="acc,fv1")
    args = ap.parse_args()
    ts = time.strftime("%Y%m%dT%H%M%S")
    prev = {}
    res_json = OUT / "S07_synthetic_results.json"
    if res_json.exists():
        prev = json.loads(res_json.read_text(encoding="utf-8"))
    records = list(prev.get("runs", []))
    for case in args.cases.split(","):
        for solver in args.solvers.split(","):
            rec = run_one(case, solver, ts)
            records = [r for r in records
                       if not (r["case"] == case and r["solver"] == solver)]
            records.append(rec)
            print(json.dumps({"case": case, "solver": solver,
                              "exit": rec["perf"]["exit_code"],
                              "wall_s": rec["perf"]["wall_s"]}), flush=True)
    payload = dict(plan_id="PLAN23", work_package="P23-07",
                   mode="diagnostic_only",
                   binary=str(BIN.relative_to(ROOT)),
                   binary_sha256=sha256(BIN),
                   numeric_type="float (_NUMERIC_MODE=0)",
                   note=("同输入、同二进制、同数值参数，仅 solver 标志不同；"
                         "GPU 峰值显存与利用率为运行期间 nvidia-smi 采样，"
                         "CPU 利用率为 /proc/<pid>/stat 采样。"),
                   runs=records)
    payload.update(summarize(records))
    write_json(res_json, payload)
    print("written", res_json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
