# P23-02 逐内部步质量账本校验

- 状态：**diagnostic_pass**（diagnostic_only）
- 输入：`runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v3/plan23_mass_steps.csv`（477873 行，218.2 MB，SHA256 `4a177885d16ccb43dc5bfedad266c983f7e9753814d145e742e47b219f3a6064`）
- 时间范围：t0=0.0 s … 863998.438 s；
  dt min/max=1.79999995 / 1.79999995 s；
  时间单调=True，dt>0=True。

## 守恒恒等式（有效域）

`R_step = dV_valid - V_rain - V_point - V_ext + V_to_nodata - V_drydelta - V_clip`

- 逐步恒等式最大偏差：1.047e-07 m³（CSV 复算）
- ΣR_step = 3842.463142 m³；R_cumulative 末值 = 3842.463142 m³
- max |R_step| = 0.639498 m³

## 分项累计（m³）

| 项 | 值 |
|---|---:|
| dV_valid_storage | 483041575.547 |
| V_rain_actual | 491768079.201 |
| V_point_source_net | 1490560405.427 |
| V_external_boundary_net_valid | -1499579778.012 |
| V_valid_to_nodata_net | 0.000 |
| V_drycheck_delta | 289026.434 |
| V_negative_clip_correction | 0.033 |
| V_face_mismatch_valid | 249705.069 |
| V_nodata_drain | 0.000 |
| V_rain_uniform_actual | 491768079.201 |
| V_rain_dynamic_actual | 0.000 |
| V_rain_expected | 492632001.831 |
| V_external_boundary_net | -1499579778.012 |
| V_internal_divergence_sum | -1499291390.113 |
| V_internal_face_mismatch | 249705.069 |
| V_massstats_in / out | 1490560405.427 / 0.000 |
| R_step | 3842.463142 |
| n_drycheck / n_clip | 557572 / 110873 |
| n_valid / n_nodata | 1596375 / 0 |

## 账本版本与 §6.8 产品

- audit 版本：**v2**；§6.3/§6.4 字段齐全：True
- dt_next 链一致：True；
  MassStats 与点源一致：True；
  雨量实际/理论相对差：1.754e-03
- 事件（§6.6）：{'face_mismatch': 71212, 'dry': 28788}
- 产品：{'plan23_mass_summary.json': {'exists': True, 'bytes': 7481}, 'plan23_mass_terms.csv': {'exists': True, 'bytes': 1465}, 'plan23_mass_events.csv': {'exists': True, 'bytes': 15501368}, 'plan23_mass_cells.csv': {'exists': False, 'bytes': None}, 'plan23_final_H.f32': {'exists': True, 'bytes': 6385500}}

## FP64 / FP32 储量对照

- V_all_fp64 末值：695566593.009000 m³
- V_all_fp32 末值：695566594.875000 m³
- FP64 − FP32：-1.865767 m³

## 结论

账本逐步记录完整、时间单调、恒等式闭合。R_step 与 dry-check/clip/face-mismatch
可区分并单独量化。该脚本不改变任何求解器文件。
状态：diagnostic_pass。
