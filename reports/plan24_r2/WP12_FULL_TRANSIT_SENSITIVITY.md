# WP12：完整传播窗口敏感性（`WP12_FULL_TRANSIT_SENSITIVITY`）

## 0. 工作包交付格式（10 项）

1. **状态：** `DIAGNOSTIC_ONLY__COMPLETE__STOPPED_FOR_HUMAN_REVIEW`（未提交）。
2. **实际执行命令与退出码：** 同 `WP12_UNGAUGED_INFLOW_ENSEMBLE.md`（build/run/post 全 rc=0；
   `24r2_wp12_summary.py` rc=0）。
3. **代码与配置：** `scripts/plan24_r2/24r2_wp12_full_transit.py`、`24r2_wp12_summary.py`；
   `config/experiments/plan24_r2/wp12_inflow_matrix.yaml` 的 `window` 段（0–240 h、481 快照）。
4. **正式文件未改证明：** 同主报告（未改 C0/正式评分/输入，未重建 reach）。
5. **SHA-256：** `manifests/plan24_r2/wp12_manifest.json`。
6. **测试：** `tests/plan24_r2/test_wp12_full_transit.py`。
7. **量化结果：** 全窗口传播（表在 §2–§4）：peak_lag 7.23–15.23 h、rise50_lag 5.53–6.17 h、
   河段法向断面 qpeak_lag 0.50–11.50 h、S_max_delta 27.97–31.29 Mm³、transect_in 535.7–626.6 Mm³。
8. **证据等级：** `DIAGNOSTIC_ONLY`；`REPRODUCED`。
9. **未解决问题：** 见 §5。
10. **下一步允许性：** 只可人审；不改门禁、不用于正式 E2。

---

## 1. 全传播窗口（为什么不是 6 h）

- 窗口：**0–240 h，481 个 1800 s 快照**（`sim_time 864000`、`saveint 1800`、`massint 60`）。
  阶段划分：**0–48 h 起涨前基线**（b0 锚定 `upstream_at_48h=206`）、48–116 h 上游涨水、
  116 h 总峰值、116 h 后至 240 h 退水。
- 6 h 窗口不够（WP10 的 `WP10_T50_RAW_INTERP_AUDIT.csv`）：t50 未到、峰值/退水都没有，raw t50 与插值
  t50 在 6 h 窗内均不可用。这在任务里要求“完整传播窗口覆盖起涨前基线、上游涨水、到达宁明和县城、峰值、退水”。
- 全窗口下 2 个站（80704000 宁明、80704100 县城）WSE 序列、峰值/峰时/涨水速率/退水、传播滞后、
  法向断面通量、河段蓄量、外/内账本、解释方差 全量产出（`WP12_MEMBER_SUMMARY.csv`）。

## 2. 传播敏感性：结构成员（12）与单因素/组合的跨成员范围

| 量 | 结构 12 成员范围 | 单因素（5） | 组合（3） |
|---|---:|---:|---:|
| `peak_lag_h` (80704100−80704000) | 7.23–15.23 | 12.52–15.38 | 7.50–15.38 |
| `rise50_lag_h` | 5.53–6.17 | — | — |
| `qpeak_lag_h`（河段法向断面 Q_n） | 0.50–11.50 | — | — |
| `S_max_delta_Mm3`（河段蓄量峰增量） | 27.97–31.29 | — | — |
| `transect_in_cum_Mm3` | 535.7–626.6 | — | — |
| `s80704100_nse` | 0.830–0.961 | 0.810–0.911 | 0.690–0.956 |

- 观测对照：80704000 t50 113 h / peak 137 h；80704100 t50 119 h / peak 144 h（`WP12_TRANSIT_SENSITIVITY.csv`
  的 obs 列）→ obs `t50_lag`=6 h、obs `peak_lag`=7 h。全窗口下大多数成员 peak_lag 12–15 h（偏大），
  ERA5 组 7.23 h 最接近 → **这是诊断量、不是选优**（不选最优，HOO 候选全部并列保留）。
- **法向断面通量**：`qpeak_upstream_k0_m3s`、`qpeak_downstream_m3s`、`max_abs_Qn_m3s` 在 `WP12_MEMBER_METRICS.json`
  的 `reach` 段；`transect_in_cum_mm`、`transect_out_cum_mm`、`face_closure_max_abs_mm`（内部账本分解）
  也在同段。**face_closure_max_abs_pct ~84.3%** 是 face-ledger 与 transect-ledger 的已知差异（WP09/WP15 已解释，
  不在此重复审计；只按原口径保留，不改写）。
- **河段蓄量**：`S_at_event_Mm3`（8.64）、`S_max_delta_Mm3`、`t_S_max_event_h`、`S_end_delta_Mm3`。

## 3. 单因素测试（在 A_CN65_k9 的异常过程上；`WP12_SINGLE_FACTOR_COMPARISON.csv`）

| 扰动 | Δtotal_peak | total_peak_t | NSE 80704100 | peak_lag h |
|---|---:|---:|---:|---:|
| P_PEAK_PLUS20（峰 +20%） | +3.8% | 116 | 0.857 | 14.52 |
| P_VOL_MINUS20（体积 −20%） | +5.1% | 116 | 0.856 | 14.45 |
| P_WIDTH_X1P5（峰宽 ×1.5） | +0.1% | 116 | 0.810 | 15.38 |
| P_EARLY4（峰时 −4 h） | −0.1% | 116 | 0.911 | 12.52 |
| P_LATE4（峰时 +4 h） | −0.5% | 116 | 0.902 | 13.08 |

**来源配对组合**（未跨来源混配）：C1_IMERG_CN65_PEAK20_WIDTH150（NSE 0.69，最差）、
C2_ERA5_CN65_PEAK20（NSE 0.956）、C3_IMERG_CN75_EARLY4（待 C2/C3 全部入表）。
组合只在不跨来源的配对内部做（“少量来源配对组合”）。

## 4. 解释方差 / HOO

- 9 个 A 网格的 `total_peak_m3s` 方差：CN 单独 R²=0.42，k 单独 R²=0.58，CN+k 可加 R²=0.996（残差 1703）。
  → 结构成员 spread 几乎全被 CN/k 两先验解释；**不能把 spread 当“不确定性概率分布”**。
- RHO/HOO：每成员 `wp12_hoo_metrics.csv` 保存 **40 个候选 / 16 个几何 ID** 与 4 个 HOO 类别（`hoo_summary`），
  **全部并列、不选最优**（不把某个候选当“正确边界”）；`n_hoo_candidates=40` 对所有 20 成员一致。

## 5. 局限与下一步

- 全部 `DIAGNOSTIC_ONLY`：不是对 1272.4 km² 的独立观测/真值；不用于新 E2 正式评分；不改门禁。
- 未解决的问题：无独立降水/径流观测；CN/k、alpha 是结构先验（非校准）；
  peak_lag 的 12–15 h 范围大且与观测 7 h 有系统差（诊断，非调参）。
- 下一步允许性：仅人审 → 不得据此改 C0/评分或声称达到 E2 精度。
