"""PLAN22 自动化质量检查（§17）。

覆盖：配置/基线哈希、几何审计、断面顺序、床面连续性、NoData 储量、
边界通量符号与角点、不等时间积分、降雨/QVAR 体积、降雨与 QVAR 重复计量、
不覆盖 run 目录、S11 未通过禁止 E1、峰现时差符号。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from lfp import geometry_audit, mass_balance, plan22  # noqa: E402
from lfp.diagnostics import peak_timing, qc_flags  # noqa: E402
from lfp.geometry_audit import (bed_profile_continuity, connectivity,  # noqa: E402
                                cross_section, trace_main_chainage)


# ---------- 1. 配置/基线哈希 ----------
def test_plan22_config_requires_baseline_hashes(tmp_path):
    cfg = tmp_path / "plan22.yaml"
    cfg.write_text("""
plan_id: PLAN22_S11_1
baseline:
  run_id: REQUIRED_FROM_MANIFEST
  manifest: reports/plan22/P22_00_baseline_manifest.json
  solver_binary_sha256: REQUIRED
""")
    with pytest.raises(ValueError):
        plan22.load_plan22_config(cfg)


def test_baseline_hashes_valid():
    m = ROOT / "reports/plan22/P22_00_baseline_manifest.json"
    assert m.exists()
    assert plan22.baseline_hashes_valid(m, check_files=False)


def test_no_overwrite_run_directory(tmp_path):
    d = tmp_path / "run"
    d.mkdir()
    (d / "res.mass").write_text("x")
    with pytest.raises(FileExistsError):
        plan22.check_no_overwrite(d)


def test_e1_blocked_before_s11_pass(tmp_path):
    # 无 gate 文件 -> 禁止
    assert plan22.e1_allowed(tmp_path / "missing.json") is False
    g = tmp_path / "gate.json"
    g.write_text(json.dumps({"pass": False, "s11_pass": False}))
    assert plan22.e1_allowed(g) is False
    g.write_text(json.dumps({"pass": True, "s11_pass": True}))
    assert plan22.e1_allowed(g) is True


# ---------- 2. 几何 ----------
def test_channel_centerline_offset():
    # 合成：中心线在一条直线上，走廊在两侧 ±2 格；中心线到走廊距离应为 0
    from scipy.ndimage import distance_transform_edt
    cl = np.zeros((21, 21), dtype=bool)
    cl[10, 2:19] = True
    cor = np.zeros_like(cl)
    cor[8:13, 2:19] = True
    dist = distance_transform_edt(~cor) * 10.0
    ys, xs = np.where(cl)
    assert np.all(dist[ys, xs] == 0.0)
    # 偏距统计函数
    class T:
        a = 10.0; c = 0.0; f = 210.0; e = -10.0
    off = geometry_audit.centerline_offsets(cl, cor, T())
    assert off["cl_to_corridor_m"]["p100"] == 0.0


def test_channel_mask_connectivity():
    m = np.zeros((20, 20), dtype=bool)
    m[2:18, 5] = True          # 连通主槽
    m[5:7, 10:12] = True       # 孤立斑块
    c = connectivity(m)
    assert c["n_components"] == 2
    assert c["largest"] == 16
    # 断槽
    m2 = m.copy(); m2[10, 5] = False
    assert connectivity(m2)["n_components"] == 3


def test_cross_section_order():
    # 合成南北向河道（x 固定，y 变化），横断面沿东西方向，左右岸偏移单调
    tr = type("T", (), dict(c=0.0, f=1000.0, a=10.0, e=-10.0))()
    chain = dict(x=np.array([100.0, 100.0]), y=np.array([900.0, 800.0]))
    arr = np.zeros((100, 100))
    cs = cross_section(chain, 10, 10, tr, {"dem": arr}, half_width_m=50.0, step_m=10.0)
    assert cs is not None
    assert np.all(np.diff(cs["offset_m"]) > 0)
    # 法向应与主流方向正交：x 随 offset 单调
    assert np.all(np.diff(cs["x"]) > 0)
    assert np.allclose(cs["y"], cs["y"][0])


def test_bed_profile_continuity():
    km = np.arange(0, 10, 0.25)
    z = 100 - 0.2 * km
    ok = bed_profile_continuity(km, z)
    assert ok["n_reverse"] == 0
    assert ok["n_jump"] == 0
    z2 = z.copy(); z2[10] += 3.0; z2[11] += 4.0
    bad = bed_profile_continuity(km, z2)
    assert bad["n_reverse"] >= 1
    assert bad["n_jump"] >= 1


def test_trace_chainage_loop_guard():
    # D8 小网格内成环时必须在有限步内停止
    dirn = np.full((5, 5), 1, dtype=np.uint8)   # 全部向东 -> 出界
    class T:
        c = 0.0; f = 0.0; a = 1.0; e = -1.0
    tr = type("T", (), dict(c=0.0, f=500.0, a=100.0, e=-100.0))()
    class NT:
        c = 0.0; f = 0.0; a = 0.01; e = -0.01
    ntr = NT()
    # 用坐标系一致的最小情形：只检查不会无限循环/越界
    ch = trace_main_chainage((0, 0), dirn, ntr, tr, (5, 5), max_km=1.0)
    assert ch["x"].size <= 5


# ---------- 3. 水量守恒 ----------
def test_nodata_excluded_from_storage():
    wd = np.array([[1.0, -9999.0], [2.0, 3.0]])
    v = mass_balance.storage_volume(wd, res=10.0, nodata=-9999.0)
    assert v == pytest.approx((1.0 + 2.0 + 3.0) * 100.0)


def test_boundary_flux_sign():
    res = 10.0
    # 北边界 qy[0] 负 = 流出（向南为正，北边界流出是负）
    qy = np.zeros((3, 2)); qy[0, :] = -1.0     # 北边界流出
    qx = np.zeros((2, 3))
    f = mass_balance.boundary_fluxes(qx, qy, res)
    assert f["north"] == pytest.approx(20.0)   # 2 格 * 1 m2/s * 10 m
    assert f["south"] == 0.0
    # 西边界 qx[:,0] 正 = 流入（向西为负 -> 外法向流出为负）
    qx[:, 0] = 1.0
    f = mass_balance.boundary_fluxes(qx, qy, res)
    assert f["west"] == pytest.approx(-20.0)
    # 东边界 qx[:,-1] 正 = 流出
    qx[:, -1] = 1.0
    f = mass_balance.boundary_fluxes(qx, qy, res)
    assert f["east"] == pytest.approx(20.0)


def test_boundary_corner_not_double_counted():
    res = 10.0
    qx = np.ones((4, 6)) * 2.0
    qy = np.ones((5, 5)) * 3.0
    f = mass_balance.boundary_fluxes(qx, qy, res)
    # 各边只计各自边界面：north 5 格、south 5 格、west 4 格、east 4 格
    assert f["north"] == pytest.approx(-5 * 3.0 * res)
    assert f["south"] == pytest.approx(5 * 3.0 * res)
    assert f["west"] == pytest.approx(-4 * 2.0 * res)
    assert f["east"] == pytest.approx(4 * 2.0 * res)


def test_irregular_time_integration():
    t = np.array([0.0, 10.0, 30.0, 100.0])
    v = np.array([1.0, 2.0, 3.0, 1.0])
    cum = mass_balance.cum_integral(t, v)
    # 梯形：0-10: 15; 10-30: 50; 30-100: 140
    assert cum[1] == pytest.approx(15.0)
    assert cum[2] == pytest.approx(65.0)
    assert cum[3] == pytest.approx(205.0)
    # 精确分段线性积分与解析值一致
    q = np.array([5.0, 25.0, 30.0])
    vals = mass_balance.integrate_piecewise_linear(t, v, q)
    # [0,5] 上 v 从 1 到 1.5，积分 = 6.25
    assert vals[0] == pytest.approx(6.25)
    # [0,30] = 65
    assert vals[2] == pytest.approx(65.0)


def test_rainfall_volume():
    # 1 h 内 3.6 mm/h，100 m²：体积 = 3.6/1000/3600 * 3600 * 100 = 0.36 m³
    area = 100.0
    rain = np.array([[3.6, 0.0], [3.6, 1.0]])
    v = mass_balance.rain_volume(rain, np.array([0.0, 3600.0]), area)
    assert v[-1] == pytest.approx(0.36)
    # 线性插值：0→7.2 mm/h 在 1h，平均 3.6 -> 同上
    rain2 = np.array([[0.0, 0.0], [7.2, 1.0]])
    v2 = mass_balance.rain_volume(rain2, np.array([0.0, 3600.0]), area)
    assert v2[-1] == pytest.approx(0.36)


def test_qvar_volume():
    res = 50.0
    # 点源 QVAR：value=Q/dx，Q=100 m³/s 恒定 1 h -> 体积 360000 m³
    bdy = {"upstream": np.array([[100.0 / res, 0.0], [100.0 / res, 3600.0]])}
    v = mass_balance.qin_volume(bdy, np.array([0.0, 3600.0]), res, point_source=True)
    assert v[-1] == pytest.approx(360000.0)
    # 侧边界 QVAR：value=单宽 m²/s（这里 100 m²/s），1 h -> 100*3600 m³
    bdy2 = {"side": np.array([[100.0, 0.0], [100.0, 3600.0]])}
    v2 = mass_balance.qin_volume(bdy2, np.array([0.0, 3600.0]), res, point_source=False)
    assert v2[-1] == pytest.approx(100.0 * 3600.0)


def test_no_double_count_rain_and_qvar_catchment():
    upa = np.array([[100.0, 500.0], [4000.0, 6000.0]])
    mask = plan22.rain_allowed_mask(upa, boundary_upa_km2=3090.5)
    assert mask[0, 0] and mask[0, 1]      # 局地汇水区允许降雨
    assert not mask[1, 0] and not mask[1, 1]   # 上游 QVAR 汇水区不重复降雨


# ---------- 4. 指标 ----------
def test_metrics_peak_lag_sign():
    # 模拟峰晚于观测 -> 正时差
    assert peak_timing(152.0, 144.0) == pytest.approx(8.0)
    assert peak_timing(137.0, 138.0) == pytest.approx(-1.0)


def test_qc_flags_long_gap():
    z = np.array([1.0, 1.0, np.nan, np.nan, np.nan, 1.0])
    q = np.array([1.0, 1.0, np.nan, np.nan, np.nan, 1.0])
    qc = qc_flags(z, q, max_gap_h=2)
    assert qc["n_missing"] == 3
    assert qc["n_long_gap"] == 3
    assert qc["long_gap"].sum() == 3
