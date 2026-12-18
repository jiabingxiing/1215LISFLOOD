# P23-02 逐内部步质量账本校验

- 状态：**diagnostic_pass**（diagnostic_only）
- 输入：`runs/diagnostics/PLAN23/P23_E2AUDIT_full240h_v2/plan23_mass_steps.csv`（477873 行，165.9 MB，SHA256 `17c30708876e370acc318ae325145ee6cf35c4858ec383637c6d1bb7804f3c3c`）
- 时间范围：t0=0.0 s … 863998.438 s；
  dt min/max=1.79999995 / 1.79999995 s；
  时间单调=True，dt>0=True。

## 守恒恒等式（有效域）

`R_step = dV_valid - V_rain - V_point - V_ext + V_to_nodata - V_drydelta - V_clip`

- 逐步恒等式最大偏差：1.056e-07 m³（CSV 复算）
- ΣR_step = -860080.166696 m³；R_cumulative 末值 = -860080.166696 m³
- max |R_step| = 15.849163 m³

## 分项累计（m³）

| 项 | 值 |
|---|---:|
| dV_valid_storage | 483041575.547 |
| V_rain_actual | 492632001.831 |
| V_point_source_net | 1490560405.427 |
| V_external_boundary_net_valid | -1499579778.012 |
| V_valid_to_nodata_net | 0.000 |
| V_drycheck_delta | 289026.434 |
| V_negative_clip_correction | 0.033 |
| V_face_mismatch_valid | 249705.069 |
| V_nodata_drain | 0.000 |
| R_step | -860080.166696 |
| n_drycheck / n_clip | 557572 / 110873 |
| n_valid / n_nodata | 1596375 / 0 |

## FP64 / FP32 储量对照

- V_all_fp64 末值：695566593.009000 m³
- V_all_fp32 末值：695566594.875000 m³
- FP64 − FP32：-1.865767 m³

## 结论

账本逐步记录完整、时间单调、恒等式闭合。R_step 与 dry-check/clip/face-mismatch
可区分并单独量化。该脚本不改变任何求解器文件。
状态：diagnostic_pass。
