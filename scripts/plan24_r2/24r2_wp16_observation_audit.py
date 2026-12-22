#!/usr/bin/env python3
"""WP16-A/B/C/E: 统一数据治理、观测角色冻结与贵港站双重角色诊断（只读审计）。

本脚本只读 1215LISFLOOD 与历史 2d_hydro_project 的既有文件，生成：
  - reports/plan24_r2/WP16_GIT_STATE.json
  - reports/plan24_r2/WP16_ASSET_INVENTORY.csv
  - config/experiments/plan24_r2/observation_role_ledger.yaml
  - reports/plan24_r2/WP16_OBSERVATION_ROLE_LEDGER.csv
  - reports/plan24_r2/WP16_SITE_BOUNDARY_RELATION.csv
  - reports/plan24_r2/WP16_QZ_DEPENDENCY.csv
  - reports/plan24_r2/WP16_SAR_METADATA.csv
  - reports/plan24_r2/WP16_SAR_TIME_EVIDENCE.csv

不运行任何水动力模型、不写任何正式输入、不改任何门禁或历史结果。
"""
from __future__ import annotations

import csv
import hashlib
import json
import os
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
REP = ROOT / "reports/plan24_r2"
CFG = ROOT / "config/experiments/plan24_r2"
MAN = ROOT / "manifests/plan24_r2"
HIST = Path(os.environ.get(
    "LISFLOOD_HIST_ROOT",
    "/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project"))


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def sh(cmd: str) -> str:
    p = subprocess.run(cmd, cwd=ROOT, shell=True, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT)
    return p.stdout.decode("utf-8", "replace").strip()


# ------------------------------------------------------------------------- WP16-A
def git_state() -> dict:
    st = {
        "created_utc": now_utc(),
        "branch": sh("git branch --show-current"),
        "head": sh("git rev-parse HEAD"),
        "origin_plan24_r2": sh("git rev-parse origin/plan24-r2"),
        "master": sh("git rev-parse master"),
        "origin_master": sh("git rev-parse origin/master"),
        "merge_base_master_head": sh("git merge-base master HEAD"),
        "status_short": sh("git status --short").splitlines(),
        "log_oneline_15": sh("git log --oneline --decorate -15").splitlines(),
        "ls_remote_heads": sh("git ls-remote --heads origin plan24-r2 master").splitlines(),
        "n_commits_master_to_head": int(sh("git rev-list --count master..HEAD") or 0),
        "n_files_master_to_head": int(sh("git diff --name-only master..HEAD | wc -l") or 0),
        "a8fa475_is_ancestor_of_head": None,
        "master_is_ancestor_of_head": None,
        "n_tracked_files": int(sh("git ls-files | wc -l") or 0),
        "n_status_lines": len(sh("git status --short").splitlines()),
        "head_commit_date": sh("git log -1 --format=%ci"),
        "head_commit_subject": sh("git log -1 --format=%s"),
    }
    st["a8fa475_is_ancestor_of_head"] = (
        subprocess.run("git merge-base --is-ancestor a8fa475 HEAD", cwd=ROOT, shell=True).returncode == 0)
    st["master_is_ancestor_of_head"] = (
        subprocess.run("git merge-base --is-ancestor master HEAD", cwd=ROOT, shell=True).returncode == 0)
    st["a8fa475_short"] = "a8fa475"
    st["head_short"] = st["head"][:7]
    st["n_files_in_head_commit"] = int(sh("git show --name-only --pretty=format: HEAD | sed '/^$/d' | wc -l") or 0)
    st["untracked_paths"] = [x for x in st["status_short"] if x.startswith("??")]
    st["modified_tracked"] = [x for x in st["status_short"] if not x.startswith("??")]
    # whether the two WP16-WP24 input plan files are untracked (not committed)
    st["plan_files_untracked"] = any("PLAN24_R2_INTEGRATED_WP16_WP24" in x for x in st["status_short"])
    return st


def _hist_stat(path: str) -> tuple[bool, int | None]:
    p = HIST / path
    try:
        return p.exists(), (p.stat().st_size if p.exists() else None)
    except OSError:
        return False, None


ASSETS = [
    # id, category, repo, relpath, source, note
    ("plan_integrated", "INPUT_PLAN", "1215LISFLOOD", "PLAN24_R2_INTEGRATED_WP16_WP24_agent_plan.md", "user_input", "本轮执行计划（未跟踪）"),
    ("plan_wp10_wp16", "INPUT_PLAN", "1215LISFLOOD", "PLAN24_R2_WP10_WP16_next_algorithm_tasks.md", "user_input", "上一轮输入计划（未跟踪）"),
    ("c0_manifest", "FORMAL_FROZEN", "1215LISFLOOD", "runs/plan24_r2/P24R2-C0-E2-BASE/manifest.json", "C0 冻结基线", "C0 E2 基线 manifest"),
    ("c0_net_rain", "FORMAL_FROZEN", "1215LISFLOOD", "runs/plan24_r2/P24R2-C0-E2-BASE/net_rain.rain", "C0 冻结基线", "C0 净雨输入（WP17 重点）"),
    ("c0_dem", "FORMAL_FROZEN", "1215LISFLOOD", "runs/plan24_r2/P24R2-C0-E2-BASE/dem.asc", "C0 冻结基线", "C0 DEM 输入"),
    ("c0_manning", "FORMAL_FROZEN", "1215LISFLOOD", "runs/plan24_r2/P24R2-C0-E2-BASE/manning.asc", "C0 冻结基线", "C0 糙率输入"),
    ("c0_model_bdy", "FORMAL_FROZEN", "1215LISFLOOD", "runs/plan24_r2/P24R2-C0-E2-BASE/model.bdy", "C0 冻结基线", "C0 边界文件"),
    ("c0_model_bci", "FORMAL_FROZEN", "1215LISFLOOD", "runs/plan24_r2/P24R2-C0-E2-BASE/model.bci", "C0 冻结基线", "C0 bci"),
    ("c0_start_wd", "FORMAL_FROZEN", "1215LISFLOOD", "runs/plan24_r2/P24R2-C0-E2-BASE/start.wd", "C0 冻结基线", "C0 初始场"),
    ("c0_eval_official", "FORMAL_FROZEN", "1215LISFLOOD", "runs/plan24_r2/P24R2-C0-E2-BASE/eval_official.json", "C0 冻结基线", "C0 官方评分（S11 FAIL）"),
    ("baseline_lock", "MANIFEST", "1215LISFLOOD", "manifests/plan24_r2/P24R2_BASELINE_LOCK.json", "P24R2-00", "基线锁（门禁状态）"),
    ("status_md", "REPORT", "1215LISFLOOD", "reports/plan24_r2/STATUS.md", "status", "STATUS 状态表"),
    ("decision_log", "REPORT", "1215LISFLOOD", "reports/plan24_r2/P24R2_DECISION_LOG.md", "decision log", "决策日志"),
    ("wp11_imerg_audit", "REPORT", "1215LISFLOOD", "reports/plan24_r2/WP11_PRECIPITATION_PRODUCT_AUDIT.md", "WP11", "IMERG 单位审计（WP17 起点）"),
    ("wp11_volume_balance", "REPORT", "1215LISFLOOD", "reports/plan24_r2/WP11_RAINFALL_VOLUME_BALANCE.csv", "WP11", "IMERG 体积平衡 CSV"),
    ("wp14_closure", "REPORT", "1215LISFLOOD", "reports/plan24_r2/WP14_EFFECTIVE_RESISTANCE_CLOSURE.md", "WP14", "阻力闭合审计"),
    ("e2_hydro_long", "OBSERVATION", "1215LISFLOOD", "data/processed/hydro/E2_hydro_long.csv", "E2 hydro", "E2 逐时水位流量观测"),
    ("e1_hydro_long", "OBSERVATION", "1215LISFLOOD", "data/processed/hydro/E1_hydro_long.csv", "E1 hydro", "E1 逐时水位流量观测"),
    ("e2_imerg_meta", "OBSERVATION", "1215LISFLOOD", "data/interim/imerg/E2_aoi_meta.json", "IMERG", "E2 IMERG AOI 元数据"),
    ("e1_imerg_meta", "OBSERVATION", "1215LISFLOOD", "data/interim/imerg/E1_aoi_meta.json", "IMERG", "E1 IMERG AOI 元数据"),
    ("sites_yaml", "CONFIG", "1215LISFLOOD", "config/sites.yaml", "config", "站点角色（E1/E2）"),
    ("events_yaml", "CONFIG", "1215LISFLOOD", "config/events.yaml", "config", "事件窗口"),
    ("boundary_yaml", "CONFIG", "1215LISFLOOD", "config/boundary.yaml", "config", "边界定义"),
    # Historical 2d_hydro_project (Guigang evidence)
    ("gg_stations_yaml", "OBSERVATION", "2d_hydro_project", "configs/gauges/guigang_stations.yaml", "historical", "贵港站配置（80701600 双记录）"),
    ("gg_case_yaml", "CONFIG", "2d_hydro_project", "configs/cases/guigang.yaml", "historical", "贵港案例配置"),
    ("gg_station_spatial_audit", "AUDIT", "2d_hydro_project", "data/catalog/gauge_validation/station_spatial_audit.json", "historical", "站点—边界空间关系审计"),
    ("gg_s1_validation", "AUDIT", "2d_hydro_project", "data/catalog/guigang_s1_validation.json", "historical", "贵港 S1 验证（-17 dB）"),
    ("gg_s1_compare", "AUDIT", "2d_hydro_project", "data/catalog/s1_compare.json", "historical", "S1 对比与 10:42 注记"),
    ("gg_water_0912_tif", "OBSERVATION", "2d_hydro_project", "data/processed/s1_water/guigang_20240912T104222_water20m.tif", "historical", "贵港 09-12 水体掩膜"),
    ("gg_water_0905_tif", "OBSERVATION", "2d_hydro_project", "data/processed/s1_water/guigang_20240905T105022_water20m.tif", "historical", "贵港 09-05 水体掩膜"),
    # 两条 SAFE 的大文件哈希在下面按实际文件名扫描追加（见 asset_inventory）
    ("gg_run_meta", "RUN", "2d_hydro_project", "outputs/guigang/2024-09-yagi/scen_yagi_q11500_100m_dt2p5_choff_realdem/meta.json", "historical", "贵港基线 run meta"),
    ("gg_run_par", "RUN", "2d_hydro_project", "outputs/guigang/2024-09-yagi/scen_yagi_q11500_100m_dt2p5_choff_realdem/run.par", "historical", "贵港基线 run.par"),
    ("gg_run_bci", "RUN", "2d_hydro_project", "outputs/guigang/2024-09-yagi/scen_yagi_q11500_100m_dt2p5_choff_realdem/bci.bci", "historical", "贵港基线 bci（P 点源 QVAR）"),
    ("gg_run_bdy", "RUN", "2d_hydro_project", "outputs/guigang/2024-09-yagi/scen_yagi_q11500_100m_dt2p5_choff_realdem/yujiang.bdy", "historical", "贵港基线上游 Q 过程线"),
    ("gg_run_manifest", "RUN", "2d_hydro_project", "outputs/guigang/2024-09-yagi/scen_yagi_q11500_100m_dt2p5_choff_realdem/run_manifest.json", "historical", "贵港基线 run_manifest"),
    ("gg_run_verify", "RUN", "2d_hydro_project", "outputs/guigang/2024-09-yagi/scen_yagi_q11500_100m_dt2p5_choff_realdem/verify.json", "historical", "贵港基线 verify"),
    ("gg_phase4_scenarios", "AUDIT", "2d_hydro_project", "data/catalog/guigang_phase4_scenarios.json", "historical", "贵港 phase4 情景表（baseline_realdem）"),
    ("gg_root_cause_report", "REPORT", "2d_hydro_project", "diagnostics/guigang/root_cause_report.md", "historical", "贵港根因报告"),
    ("gg_baseline_snapshot", "AUDIT", "2d_hydro_project", "diagnostics/guigang/baseline_snapshot.json", "historical", "贵港基线快照（哈希）"),
]


def asset_inventory() -> list[dict]:
    rows = []
    for aid, cat, repo, rel, src, note in ASSETS:
        if repo == "1215LISFLOOD":
            p = ROOT / rel
        else:
            p = HIST / rel
        exists = p.exists()
        rows.append(dict(asset_id=aid, category=cat, repo=repo, path=rel,
                         exists=bool(exists),
                         size_bytes=p.stat().st_size if exists else None,
                         sha256=sha256(p) if exists else None,
                         source=src, note=note))
    # 上面 gg_safe_0912 的占位名有拼写错；额外扫描实际文件名并追加两条 SAFE
    s1dir = HIST / "data/S1_gxhydro/sentinel1/guigang"
    if s1dir.exists():
        for p in sorted(s1dir.glob("*.SAFE.zip")):
            rows.append(dict(asset_id="gg_safe_" + ("0912" if "20240912" in p.name else "0905"),
                             category="OBSERVATION", repo="2d_hydro_project",
                             path=str(p.relative_to(HIST)), exists=True,
                             size_bytes=p.stat().st_size, sha256=sha256(p),
                             source="historical", note="Sentinel-1 IW GRDH 原始 SAFE zip"))
    # 上面 scan 追加两条 SAFE（asset_id gg_safe_0912 / gg_safe_0905）
    with open(REP / "WP16_ASSET_INVENTORY.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader(); w.writerows(rows)
    return rows


# ------------------------------------------------------------------------- WP16-B
def _iso_utc(s: str) -> str:
    return s


def observation_records() -> list[dict]:
    """完整观测角色台账：以 变量×站点/影像×时间窗×实验 记录，不做站点级记账。"""
    recs = []

    def add(**kw):
        base = dict(
            observation_id=None, station_id=None, station_name=None, region=None,
            variable=None, value=None, unit=None, valid_time_utc=None,
            valid_time_local=None, valid_time_start_utc=None, valid_time_end_utc=None,
            source_type=None, source_uri=None, source_file=None, source_sha256=None,
            measurement_method=None, rating_curve_id=None, rating_curve_version=None,
            uncertainty=None, roles=None, used_to_construct_boundary=False,
            used_to_select_parameters=False, used_to_select_scenario=False,
            independent_validation=False, independence_reason=None, notes=None,
            evidence_level=None, experiment=None,
        )
        base.update(kw); recs.append(base)

    # ---- Guigang 80701600 双角色（WP16-C 冻结） ----
    add(observation_id="guigang_80701600_q_20240912_1400", station_id="80701600",
        station_name="贵港水文站", region="guigang_yujiang", variable="discharge",
        value=10500.0, unit="m3/s", valid_time_utc="2024-09-12T06:00:00Z",
        valid_time_local="2024-09-12T14:00:00+08:00",
        source_type="HYDROLOGICAL_BULLETIN_REPORTED", source_uri=None,
        source_file="2d_hydro_project/configs/gauges/guigang_stations.yaml",
        source_sha256=sha256(HIST / "configs/gauges/guigang_stations.yaml"),
        measurement_method="UNKNOWN_PENDING_AUDIT", rating_curve_id=None,
        rating_curve_version=None, uncertainty=None,
        roles=["BOUNDARY_CONSTRAINT"], used_to_construct_boundary=True,
        used_to_select_parameters=False, used_to_select_scenario=False,
        independent_validation=False,
        independence_reason="Q conditions boundary; same-event Z is conditional diagnostic",
        evidence_level="OBSERVED_REPORTED_UNDATED_PROVENANCE",
        experiment="guigang_2024-09-yagi_B1/B2 boundary constraint",
        notes="公开报道转引（广西水文中心）；非直接测验，无评级曲线记录")
    add(observation_id="guigang_80701600_z_20240912_1400", station_id="80701600",
        station_name="贵港水文站", region="guigang_yujiang", variable="water_level",
        value=43.09, unit="m", valid_time_utc="2024-09-12T06:00:00Z",
        valid_time_local="2024-09-12T14:00:00+08:00",
        source_type="HYDROLOGICAL_BULLETIN_REPORTED", source_uri=None,
        source_file="2d_hydro_project/configs/gauges/guigang_stations.yaml",
        source_sha256=sha256(HIST / "configs/gauges/guigang_stations.yaml"),
        measurement_method="UNKNOWN_PENDING_AUDIT", rating_curve_id=None,
        rating_curve_version=None, uncertainty=None,
        roles=["CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC"], used_to_construct_boundary=False,
        used_to_select_parameters=False, used_to_select_scenario=False,
        independent_validation=False,
        independence_reason="same-station Z after boundary constrained by same-station Q: conditional diagnostic only",
        evidence_level="OBSERVED_REPORTED", experiment="guigang_2024-09-yagi conditional diagnostic",
        notes="与 Q 同刻同一记录；不得称独立站点验证")
    add(observation_id="guigang_80701600_z_20240914_0500", station_id="80701600",
        station_name="贵港水文站", region="guigang_yujiang", variable="water_level",
        value=44.00, unit="m", valid_time_utc="2024-09-13T21:00:00Z",
        valid_time_local="2024-09-14T05:00:00+08:00",
        source_type="HYDROLOGICAL_BULLETIN_REPORTED", source_uri=None,
        source_file="2d_hydro_project/configs/gauges/guigang_stations.yaml",
        source_sha256=sha256(HIST / "configs/gauges/guigang_stations.yaml"),
        measurement_method="UNKNOWN_PENDING_AUDIT", rating_curve_id=None,
        rating_curve_version=None, uncertainty=None,
        roles=["CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC"], used_to_construct_boundary=False,
        used_to_select_parameters=False, used_to_select_scenario=False,
        independent_validation=False,
        independence_reason="same-station peak water level: conditional diagnostic only",
        evidence_level="OBSERVED_REPORTED", experiment="guigang_2024-09-yagi conditional diagnostic",
        notes="公开报道洪峰（44.00 m @ 09-14 05:00）")
    add(observation_id="guigang_80700200_z_20240912_1930", station_id="80700200",
        station_name="南宁水文站", region="guigang_yujiang_upstream", variable="water_level",
        value=76.28, unit="m", valid_time_utc="2024-09-12T11:30:00Z",
        valid_time_local="2024-09-12T19:30:00+08:00",
        source_type="HYDROLOGICAL_BULLETIN_REPORTED", source_uri=None,
        source_file="2d_hydro_project/configs/gauges/guigang_stations.yaml",
        source_sha256=sha256(HIST / "configs/gauges/guigang_stations.yaml"),
        measurement_method="UNKNOWN_PENDING_AUDIT", rating_curve_id=None,
        rating_curve_version=None, uncertainty=None,
        roles=["FORCING"], used_to_construct_boundary=False,
        used_to_select_parameters=False, used_to_select_scenario=False,
        independent_validation=False,
        independence_reason="upstream_reference only; in_model_domain=false; exclude_from_validation=true",
        evidence_level="OBSERVED_REPORTED", experiment="guigang_2024-09-yagi driving anchor only",
        notes="上游参考站，域外（requires_routing），验证结果中排除")
    add(observation_id="guigang_80700200_q_20240912_1930", station_id="80700200",
        station_name="南宁水文站", region="guigang_yujiang_upstream", variable="discharge",
        value=11900.0, unit="m3/s", valid_time_utc="2024-09-12T11:30:00Z",
        valid_time_local="2024-09-12T19:30:00+08:00",
        source_type="HYDROLOGICAL_BULLETIN_REPORTED", source_uri=None,
        source_file="2d_hydro_project/configs/gauges/guigang_stations.yaml",
        source_sha256=sha256(HIST / "configs/gauges/guigang_stations.yaml"),
        measurement_method="UNKNOWN_PENDING_AUDIT", rating_curve_id=None,
        rating_curve_version=None, uncertainty=None,
        roles=["FORCING"], used_to_construct_boundary=False,
        used_to_select_parameters=False, used_to_select_scenario=False,
        independent_validation=False,
        independence_reason="upstream_reference only; in_model_domain=false; exclude_from_validation=true",
        evidence_level="OBSERVED_REPORTED", experiment="guigang_2024-09-yagi driving anchor only",
        notes="上游参考站峰值（11900 m3/s）")
    # ---- Guigang SAR ----
    for sid, date, role, note in [
        ("sar_s1_guigang_20240912", "2024-09-12T10:42:22Z", "SPATIAL_DIAGNOSTIC",
         "09-12 洪峰景（10:42:22 UTC = 18:42:22 +08）; 有效 footprint 510.95 km2 (20.6% 域)"),
        ("sar_s1_guigang_20240905", "2024-09-05T10:50:22Z", "BACKGROUND",
         "09-05 事件前常水参照景"),
    ]:
        add(observation_id=sid, station_id=None, station_name=None,
            region="guigang_yujiang", variable="sar_water_mask", value=None, unit=None,
            valid_time_utc=date, valid_time_local=None,
            source_type="SENTINEL1_SAFE_GRDH", source_uri=None,
            source_file="2d_hydro_project/data/S1_gxhydro/sentinel1/guigang/*.SAFE.zip",
            source_sha256=None, measurement_method="SAR_BACKSCATTER_THRESHOLD_-17dB",
            rating_curve_id=None, rating_curve_version=None,
            uncertainty="threshold -19..-15 dB sensitivity; G17 wind/wave under-detect",
            roles=[role], used_to_construct_boundary=False,
            used_to_select_parameters=False, used_to_select_scenario=False,
            independent_validation=False,
            independence_reason="spatial diagnostic only; not used for selection; threshold fixed -17 dB",
            evidence_level="DIAGNOSTIC", experiment="guigang_2024-09-yagi S1 footprint diagnostics",
            notes=note)
    # ---- E2 hydrology ----
    for st, nm, var, role, used_b, value, note in [
        ("80703500", "那堪", "discharge", "BOUNDARY_CONSTRAINT", True, None,
         "E2 上游边界 QVAR（240 条逐时，35–5760 m3/s）"),
        ("80702200", "龙州", "discharge", "BOUNDARY_CONSTRAINT", True, None,
         "E2 西边界 QVAR（左江，584–1380 m3/s）"),
        ("80704100", "宁明县城", "water_level", "CALIBRATION_TARGET", False, None,
         "E2 validation_primary（县城站）"),
        ("80704000", "宁明", "water_level", "CALIBRATION_TARGET", False, None,
         "E2 validation_secondary（宁明站）"),
    ]:
        add(observation_id=f"e2_{st}_{var[:1]}_20260703_20260710", station_id=st,
            station_name=nm, region="ningming_mingjiang", variable=var, value=value,
            unit="m3/s" if var == "discharge" else "m",
            valid_time_utc="2026-07-02T16:00:00Z", valid_time_local="2026-07-03T00:00:00+08:00",
            valid_time_start_utc="2026-07-02T16:00:00Z",
            valid_time_end_utc="2026-07-10T15:00:00Z",
            source_type="HYDROLOGICAL_YEARBOOK_OR_REPORTED", source_uri=None,
            source_file="data/processed/hydro/E2_hydro_long.csv", source_sha256=None,
            measurement_method="OBSERVED_STATION_SERIES", rating_curve_id=None,
            rating_curve_version=None, uncertainty="未知（未获得测验不确定度）",
            roles=[role], used_to_construct_boundary=used_b,
            used_to_select_parameters=False, used_to_select_scenario=False,
            independent_validation=False,
            independence_reason=("boundary forcing: boundary station" if used_b
                                 else "E2 用于率定/过程验证 → 不能作为独立验证"),
            evidence_level="OBSERVED", experiment="E2 2026-07 校准/诊断", notes=note)
    for st, nm, note in [
        ("80703400", "在妙", "E2 参考站（area_scaling 外推候选，E2 未启用注入）"),
        ("80702400", "崇左", "左江回水核对参考站"),
        ("80702600", "扶绥", "左江下游参考站"),
        ("807F6505", "桐棉", "支流参考站"),
    ]:
        add(observation_id=f"e2_{st}_z_20260703_20260710", station_id=st,
            station_name=nm, region="ningming_mingjiang", variable="water_level", value=None,
            unit="m", valid_time_utc="2026-07-02T16:00:00Z",
            valid_time_local="2026-07-03T00:00:00+08:00",
            source_type="HYDROLOGICAL_YEARBOOK_OR_REPORTED", source_file="data/processed/hydro/E2_hydro_long.csv",
            measurement_method="OBSERVED_STATION_SERIES", roles=["BACKGROUND"],
            independent_validation=False, independence_reason="reference only (excluded from scoring)",
            evidence_level="BACKGROUND", experiment="E2 2026-07", notes=note)
    for st, nm, note in [
        ("80703300", "上思", "Q 全缺 → INVALID_OR_EXCLUDED"),
        ("80704400", "那派", "Q 全缺 → INVALID_OR_EXCLUDED"),
        ("80702800", "平江", "Q 恒值 352（constant）→ INVALID_OR_EXCLUDED"),
    ]:
        add(observation_id=f"e2_{st}_q_20260703_20260710", station_id=st,
            station_name=nm, region="ningming_mingjiang", variable="discharge", value=None,
            unit="m3/s", source_type="HYDROLOGICAL_YEARBOOK_OR_REPORTED",
            source_file="data/processed/hydro/E2_hydro_long.csv",
            measurement_method="OBSERVED_STATION_SERIES", roles=["INVALID_OR_EXCLUDED"],
            independent_validation=False, independence_reason=note,
            evidence_level="EXCLUDED", experiment="E2 2026-07", notes=note)
    # ---- E1 hydrology (shadow) ----
    for st, nm, var, role, ub in [
        ("80704000", "宁明", "discharge", "BOUNDARY_CONSTRAINT", True),
        ("80704100", "宁明县城", "water_level", "CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC", False),
        ("80702400", "崇左", "water_level", "BACKGROUND", False),
        ("80702200", "龙州", "water_level", "BACKGROUND", False),
        ("80702600", "扶绥", "water_level", "BACKGROUND", False),
    ]:
        add(observation_id=f"e1_{st}_{var[:1]}_20260820_20260827", station_id=st,
            station_name=nm, region="ningming_mingjiang", variable=var, value=None,
            unit="m3/s" if var == "discharge" else "m",
            valid_time_utc="2026-08-19T16:00:00Z", valid_time_local="2026-08-20T00:00:00+08:00",
            valid_time_start_utc="2026-08-19T16:00:00Z",
            valid_time_end_utc="2026-08-26T15:00:00Z",
            source_type="HYDROLOGICAL_YEARBOOK_OR_REPORTED",
            source_file="data/processed/hydro/E1_hydro_long.csv",
            measurement_method="OBSERVED_STATION_SERIES", roles=[role],
            used_to_construct_boundary=ub, independent_validation=False,
            independence_reason="E1 仅 shadow diagnostic (allow_e1_execution=false)；不得称独立验证",
            evidence_level="SHADOW_DIAGNOSTIC", experiment="E1 2026-08 影子诊断",
            notes="E1 只允许影子诊断")
    # ---- SAR (Ningming GF-3, 2026-08) ----
    for date in ["2026-08-06", "2026-08-24"]:
        add(observation_id=f"sar_gf3_ningming_{date.replace('-', '')}_water",
            station_id=None, station_name=None, region="ningming_mingjiang",
            variable="sar_water_mask", value=None, unit=None, valid_time_utc=date,
            valid_time_local=date, source_type="GF3_SCENE_DATE_ONLY",
            source_file="data/raw/ningming_validation/淹没深度验证数据-崇左宁明县",
            measurement_method="GF3_WATER_MASK", rating_curve_id=None,
            rating_curve_version=None,
            uncertainty="date_only（±6h 为假设，不是观测精度）；新增水体语义未确认",
            roles=["SPATIAL_DIAGNOSTIC"], used_to_construct_boundary=False,
            used_to_select_parameters=False, used_to_select_scenario=False,
            independent_validation=False,
            independence_reason="GF-3 已用于 E1 诊断对比（非独立）；日期级时间窗；不是总水体",
            evidence_level="DIAGNOSTIC", experiment="E1 2026-08 GF-3 时间窗诊断",
            notes="GF-3 8/24 为新增淹没语义（非总水体）；8/6 为基准")
    # ---- Ningming S1 2024 (historical, not same-event) ----
    for d in ["20240910T105833", "20240912T225045"]:
        add(observation_id=f"sar_s1_ningming_{d}_water", station_id=None,
            station_name=None, region="ningming_mingjiang", variable="sar_water_mask",
            value=None, unit=None, valid_time_utc=d, source_type="SENTINEL1_SAFE_GRDH",
            measurement_method="SAR_BACKSCATTER_THRESHOLD_-17dB",
            roles=["INVALID_OR_EXCLUDED"], independent_validation=False,
            independence_reason="2024-09 历史景；与 2026-08 事件不同期 → 不能用于 2026-08 验证",
            evidence_level="EXCLUDED", experiment="none", notes="2024 年同期参考；不得当 2026-08 观测")
    add(observation_id="sar_s1_ningming_2026_09_absent", station_id=None,
        station_name=None, region="ningming_mingjiang", variable="sar_water_mask",
        value=None, unit=None, valid_time_utc=None, source_type="NOT_AVAILABLE",
        roles=["INVALID_OR_EXCLUDED"], independent_validation=False,
        independence_reason="无 2026-09 S1 数据；不得把跨期 S1 当 2026-08 观测",
        evidence_level="EXCLUDED", experiment="none", notes="不存在该景；登记为不可用")
    # ---- Forcing ----
    for eid, source in [("E2", "imerg"), ("E2", "era5"), ("E1", "imerg"), ("E1", "era5")]:
        add(observation_id=f"forcing_{eid}_{source}_rain", station_id=None,
            station_name=None, region="ningming_mingjiang", variable="rainfall",
            value=None, unit="mm", valid_time_utc=None, valid_time_local=None,
            source_type=f"FORCING_{source.upper()}", source_file=f"data/processed/forcing/{eid}_{source}_rain_total.rain",
            measurement_method="AREA_MEAN", roles=["FORCING"],
            used_to_construct_boundary=False, used_to_select_parameters=False,
            used_to_select_scenario=False, independent_validation=False,
            independence_reason="forcing only; not a validation target",
            evidence_level="FORCING", experiment=f"{eid} forcing",
            notes="IMERG 单位为 mm/hr；WP17 审计其时间积分语义")
    for eid, src in [("guigang", "era5"), ("jiulong", "era5")]:
        add(observation_id=f"forcing_{eid}_{src}_rain", station_id=None,
            station_name=None, region=f"{eid}_yujiang" if eid == "guigang" else "jiulong_qinjiang",
            variable="rainfall", value=None, unit="mm",
            source_type=f"FORCING_{src.upper()}", source_file="2d_hydro_project outputs/*/rain.rain",
            measurement_method="ANCHOR_HOURLY_UNIFORM_DEGRADED", roles=["FORCING"],
            independent_validation=False, independence_reason="forcing only",
            evidence_level="FORCING", experiment=f"{eid} 2024-09",
            notes="历史项目用 ERA5 锚点，非 IMERG（未受 IMERG 单位错误影响）")
    # ---- initial field ----
    add(observation_id="e2_initial_field_spinup", station_id=None, station_name=None,
        region="ningming_mingjiang", variable="initial_water_depth", value=None,
        unit="m", source_type="MODEL_DERIVED_SPINUP",
        source_file="runs/plan24_r2/P24R2-C0-E2-BASE/start.wd",
        measurement_method="48h steady spinup (constant low flow)", roles=["FORCING"],
        independent_validation=False, independence_reason="model-derived initial condition",
        evidence_level="FORCING", experiment="E2 2026-07", notes="初始场：48h 稳态预热")
    return recs


def write_ledger(recs: list[dict]) -> None:
    role_enum = ["FORCING", "BOUNDARY_CONSTRAINT", "CALIBRATION_TARGET",
                 "CONDITIONAL_HYDRODYNAMIC_DIAGNOSTIC", "SPATIAL_DIAGNOSTIC",
                 "INDEPENDENT_VALIDATION", "BACKGROUND", "INVALID_OR_EXCLUDED"]
    doc = {
        "schema_version": "1.0",
        "wp": "WP16-B",
        "status": "READONLY_AUDIT_COMPLETE__WAITING_HUMAN_REVIEW",
        "created_utc": now_utc(),
        "diagnostic_only": True,
        "plan": "PLAN24_R2_INTEGRATED_WP16_WP24_agent_plan.md",
        "role_enum": role_enum,
        "role_assignment_rule": "按 变量 × 站点/影像 × 时间窗 × 实验 记录；一项资料可有多个角色；INDEPENDENT_VALIDATION 必须未参与边界构造、参数选择、场景选择、阈值选择",
        "fields": ["observation_id", "station_id", "station_name", "region", "variable",
                   "value", "unit", "valid_time_utc", "valid_time_local",
                   "source_type", "source_uri", "source_file", "source_sha256",
                   "measurement_method", "rating_curve_id", "rating_curve_version",
                   "uncertainty", "roles", "used_to_construct_boundary",
                   "used_to_select_parameters", "used_to_select_scenario",
                   "independent_validation", "independence_reason"],
        "counts": {"n_observations": len(recs)},
        "observations": recs,
    }
    (CFG / "observation_role_ledger.yaml").write_text(
        yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    # CSV mirror (list -> ";" join)
    keys = list(recs[0].keys())
    with open(REP / "WP16_OBSERVATION_ROLE_LEDGER.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=keys); w.writeheader()
        for r in recs:
            rr = dict(r); rr["roles"] = ";".join(rr["roles"]) if isinstance(rr["roles"], list) else rr["roles"]
            w.writerow(rr)


# ------------------------------------------------------------------------- WP16-C
def site_boundary_relation() -> list[dict]:
    d = json.loads((HIST / "data/catalog/gauge_validation/station_spatial_audit.json").read_text())
    g = d["cases"]["guigang"]
    rows = []
    for s in g["stations"]:
        prim = next((p for p in s.get("probes", []) if p.get("is_primary")), {})
        rows.append(dict(
            case="guigang", station_id=s["stcd"], station_name=s.get("name") or "",
            configured_lon=s.get("configured_lon"), configured_lat=s.get("configured_lat"),
            snapshot_lon=s.get("snapshot_lon"), snapshot_lat=s.get("snapshot_lat"),
            lon=s.get("lon"), lat=s.get("lat"), utm_x_m=s.get("utm_x_m"),
            utm_y_m=s.get("utm_y_m"), in_model_domain=s.get("in_model_domain"),
            domain_distance_m=s.get("domain_distance_m"),
            boundary_distance_m=s.get("boundary_distance_m"),
            injection_distance_m=s.get("injection_distance_m"),
            injection_kind=g["injection"]["kind"], injection_utm_x_m=g["injection"]["utm_x_m"],
            injection_utm_y_m=g["injection"]["utm_y_m"], injection_row=g["injection"]["row"],
            injection_col=g["injection"]["col"],
            boundary_bc_type="QVAR point source",
            boundary_supplied_variable="discharge",
            is_direct_water_level_boundary=False,
            coordinate_conflict_m=s.get("coordinate_conflict_m"),
            probe_primary_kind=prim.get("kind"), probe_row=prim.get("row"),
            probe_col=prim.get("col"), probe_snap_distance_m=s.get("snap_distance_m"),
            cross_section_status=s.get("cross_section_status"),
            datum_status=s.get("datum_status"), role_legacy=s.get("role"),
            exclude_from_validation=s.get("exclude_from_validation"),
            case_status=g.get("case_status"),
            boundary_confounded=(g.get("case_status") == "boundary_confounded"),
            source_file="2d_hydro_project/data/catalog/gauge_validation/station_spatial_audit.json",
        ))
    with open(REP / "WP16_SITE_BOUNDARY_RELATION.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)
    return rows


def qz_dependency() -> list[dict]:
    edges = [
        ("E01", "obs:guigang_80701600_q_20240912_1400", "boundary:yujiang.bdy QVAR point source",
         "boundary_hydrograph_or_anchor", "B1/B2", "Q anchors upstream boundary; B0 baseline is Q scenario, not measurement"),
        ("E02", "boundary:yujiang.bdy QVAR point source", "run:guigang_2024-09-yagi B1 run",
         "LISFLOOD run", "B1", "boundary Q -> solver"),
        ("E03", "run:guigang_2024-09-yagi B1 run", "sim:guigang_80701600_z(sim)",
         "simulated water level", "B1", "internal hydrodynamic propagation (not boundary-specified)"),
        ("E04", "obs:guigang_80701600_z_20240912_1400", "diag:conditional_hydrodynamic_diagnostic",
         "conditional hydrodynamic diagnostic", "B1", "same-station Z; never independent validation"),
        ("E05", "obs:guigang_80701600_z_20240912_1400", "rating_curve:HYPOTHESIS_NOT_ESTABLISHED",
         "hypothesised rating curve path", "ALL", "no rating curve record found; if Q derived from Z then Q-Z statistical dependence must be registered"),
        ("E06", "rating_curve:HYPOTHESIS_NOT_ESTABLISHED", "obs:guigang_80701600_q_20240912_1400",
         "rating-curve-derived reported Q", "ALL", "UNESTABLISHED: no source document or curve version in repo"),
        ("E07", "obs:guigang_80700200_q_20240912_1930", "drive_anchor:upstream reference only",
         "driving anchor (not model boundary)", "B0/B1", "in_model_domain=false; excludes from validation"),
        ("E08", "sar:s1_guigang_20240912_water", "mask:valid_footprint(intersection)",
         "water mask ∩ valid footprint ∩ model AOI", "WP18", "only inside valid footprint; -17 dB main threshold"),
        ("E09", "mask:valid_footprint(intersection)", "metric:spatial_metrics",
         "CSI/POD/FAR/Precision/F1/area bias", "WP18", "no TN for outside footprint/nodata/shadow"),
        ("E10", "sar:s1_guigang_20240912_water", "selection:scenario_or_parameter",
         "if used to select -> calibration/spatial diagnostic, NOT independent validation", "WP18", "not used for selection in this round (frozen)"),
        ("E11", "obs:e2_80703500_q", "boundary:E2 upstream QVAR", "boundary forcing", "E2", "E2 q series"),
        ("E12", "obs:e2_80702200_q", "boundary:E2 west QVAR", "boundary forcing", "E2", "E2 q series"),
        ("E13", "obs:e2_80704100_z", "metric:E2 validation_primary", "calibration target", "E2", "E2 2026-07 calibration/diagnostic only"),
        ("E14", "obs:e2_80704000_z", "metric:E2 validation_secondary", "calibration target", "E2", "E2 2026-07 calibration/diagnostic only"),
        ("E15", "obs:e1_80704000_q", "boundary:E1 upstream QVAR", "boundary forcing", "E1", "E1 shadow only"),
        ("E16", "sar:gf3_ningming_20260824", "metric:E1 GF-3 spatial diagnostic", "spatial diagnostic", "E1", "date-only; 新增淹没语义; not total water"),
        ("E17", "forcing:E2_imerg_rain", "run:E2 C0 net_rain.rain", "rainfall input", "E2", "WP17: raw mm/hr old sum -> 2x depth (affected)"),
        ("E18", "forcing:guigang_era5_rain", "run:guigang rain.rain", "rainfall input", "guigang", "ERA5 only -> not IMERG affected"),
        ("E19", "forcing:jiulong_era5_rain", "run:jiulong rain.rain", "rainfall input", "jiulong", "ERA5 only -> not IMERG affected"),
    ]
    out = []
    for eid, a, b, rel, exp, note in edges:
        out.append(dict(edge_id=eid, from_node=a, to_node=b, relation=rel, experiment=exp, note=note))
    with open(REP / "WP16_QZ_DEPENDENCY.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys())); w.writeheader(); w.writerows(out)
    return out


# ------------------------------------------------------------------------- WP16-E
def _parse_s1_safe(p: Path) -> dict:
    z = zipfile.ZipFile(p)
    names = z.namelist()
    mname = next(n for n in names if n.lower().endswith("manifest.safe"))
    s = z.read(mname).decode("utf-8", "ignore")
    import re
    g = lambda pat: (re.search(pat, s).group(1).strip() if re.search(pat, s) else None)
    out = {
        "utm_start": g(r"<safe:startTime>([^<]+)"),
        "utm_stop": g(r"<safe:stopTime>([^<]+)"),
        "orbit_absolute": g(r'<safe:orbitNumber type="start">(\d+)'),
        "relative_orbit": g(r'<safe:relativeOrbitNumber type="start">(\d+)'),
        "orbit_direction": g(r"<s1:pass>([^<]+)"),
        "product_type": g(r"<s1sarl1:productType>([^<]+)"),
        "footprint": g(r"<gml:coordinates>([^<]+)"),
    }
    # incidence (first annotation file, may be VH)
    try:
        an = next(n for n in names if "/annotation/" in n and n.endswith(".xml") and "calibration" not in n and "noise" not in n and "rfi" not in n)
        sx = z.read(an).decode("utf-8", "ignore")
        out["incidence_angle_mid_deg"] = float(re.search(r"<incidenceAngleMid>([^<]+)", sx).group(1))
    except Exception:
        out["incidence_angle_mid_deg"] = None
    return out


def sar_metadata() -> list[dict]:
    rows = []
    s1dir = HIST / "data/S1_gxhydro/sentinel1"
    for site in ["guigang", "jiulong", "ningming"]:
        for p in sorted((s1dir / site).glob("*.SAFE.zip")):
            m = _parse_s1_safe(p)
            utc = m["utm_start"].replace("T", " ").split(".")[0].strip()
            from datetime import timedelta
            dt = datetime.strptime(m["utm_start"][:19], "%Y-%m-%dT%H:%M:%S")
            local = (dt + timedelta(hours=8)).strftime("%Y-%m-%dT%H:%M:%S+08:00")
            rows.append(dict(scene_id=p.name.split("_")[4] + "_" + p.name.split("_")[5][:15],
                             site=site, sensor="Sentinel-1A", product="IW GRDH 1SDV",
                             file=p.name, file_sha256=None,
                             processing_level="L1 GRD",
                             utc_start=m["utm_start"], utc_stop=m["utm_stop"],
                             local_start_asia_shanghai=local,
                             orbit_direction=m["orbit_direction"],
                             orbit_absolute=m["orbit_absolute"],
                             relative_orbit=m["relative_orbit"],
                             polarisation="VV+VH (1SDV)",
                             incidence_angle_mid_deg=m.get("incidence_angle_mid_deg"),
                             projection="WGS84 geographic (SAFE)",
                             footprint_wkt="POLYGON((" + m["footprint"].replace(",", " ") + "))"
                             if m["footprint"] else None,
                             registration_error="UNKNOWN",
                             processing_chain_version="stage3/s1_water_extract v2 (fixed -17 dB)",
                             source="2d_hydro_project/data/S1_gxhydro/sentinel1",
                             license="UNKNOWN", notes=""))
    # GF-3 Ningming: date-only, metadata NOT_RECORDED (P24R1-04)
    for d in ["2026-08-06", "2026-08-24"]:
        rows.append(dict(scene_id=f"gf3_ningming_{d.replace('-', '')}", site="ningming",
                         sensor="GF-3", product="SAR water mask (shp/tif)",
                         file=f"宁明县{'8月6日' if '06' in d else '8月24日'}SAR影像.tif",
                         file_sha256=None, processing_level="NOT_RECORDED",
                         utc_start=None, utc_stop=None, local_start_asia_shanghai=None,
                         orbit_direction="NOT_RECORDED", orbit_absolute=None,
                         relative_orbit=None, polarisation="NOT_RECORDED",
                         incidence_angle_mid_deg=None, projection="UNKNOWN",
                         footprint_wkt=None, registration_error="UNKNOWN",
                         processing_chain_version="P24R1-05 GF3 water mask",
                         source="data/raw/ningming_validation/淹没深度验证数据-崇左宁明县",
                         license="UNKNOWN",
                         notes="date_only; 无 acquisition time/极化/入射角元数据 (P24R1-04)"))
    cols = ["scene_id", "site", "sensor", "product", "file", "file_sha256", "processing_level",
            "utc_start", "utc_stop", "local_start_asia_shanghai", "orbit_direction",
            "orbit_absolute", "relative_orbit", "polarisation", "incidence_angle_mid_deg",
            "projection", "footprint_wkt", "registration_error",
            "processing_chain_version", "source", "license", "notes"]
    with open(REP / "WP16_SAR_METADATA.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader()
        for r in rows: w.writerow({k: r.get(k) for k in cols})
    return rows


def sar_time_evidence() -> list[dict]:
    from datetime import datetime, timedelta
    scene = datetime(2024, 9, 12, 10, 42, 22)      # UTC (SAFE startTime 10:42:22.387643)
    peak_local = datetime(2024, 9, 14, 5, 0, 0)     # +08
    peak_utc = peak_local - timedelta(hours=8)
    rec_local = datetime(2024, 9, 12, 14, 0, 0)     # +08
    rec_utc = rec_local - timedelta(hours=8)
    diffs = {
        "scene_utc": scene.isoformat(),
        "scene_local": (scene + timedelta(hours=8)).isoformat() + "+08:00",
        "official_peak_local": peak_local.isoformat() + "+08:00",
        "official_peak_utc": peak_utc.isoformat() + "Z",
        "record_1400_local": rec_local.isoformat() + "+08:00",
        "record_1400_utc": rec_utc.isoformat() + "Z",
        "delta_peak_minus_scene_s": int((peak_utc - scene).total_seconds()),
        "delta_peak_minus_scene_str": str(peak_utc - scene),
        "delta_record_minus_scene_s": int((rec_utc - scene).total_seconds()),
        "naive_mixed_clock_delta_s": int((datetime(2024, 9, 12, 14, 0, 0) - scene).total_seconds()),
        "naive_mixed_clock_delta_str": str(datetime(2024, 9, 12, 14, 0, 0) - scene),
    }
    out = [{"evidence_id": k, "value": v} for k, v in diffs.items()]
    with open(REP / "WP16_SAR_TIME_EVIDENCE.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=["evidence_id", "value"]); w.writeheader(); w.writerows(out)
    return diffs


def main() -> int:
    REP.mkdir(parents=True, exist_ok=True); CFG.mkdir(parents=True, exist_ok=True)
    gs = git_state()
    (REP / "WP16_GIT_STATE.json").write_text(json.dumps(gs, ensure_ascii=False, indent=2), encoding="utf-8")
    inv = asset_inventory()
    recs = observation_records()
    write_ledger(recs)
    sbr = site_boundary_relation()
    qzd = qz_dependency()
    sm = sar_metadata()
    ste = sar_time_evidence()
    print("WP16 script done:", len(inv), "assets;", len(recs), "observations;",
          len(sbr), "site rows;", len(qzd), "edges;", len(sm), "sar rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
