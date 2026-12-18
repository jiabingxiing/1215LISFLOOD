# P23-02 逐内部步质量账本校验

- 状态：**diagnostic_pass**（diagnostic_only）
- 输入：`runs/diagnostics/PLAN23/P23_E2AUDIT_short6h/plan23_mass_steps.csv`（12000 行，3.6 MB，SHA256 `e2ccecc09ad6b5edec2d8a96f3dde9be13f5e173d49715f7d3ccc9b2e61422ae`）
- 时间范围：t0=0.0 s … 21599.209 s；
  dt min/max=1.79999995 / 1.79999995 s；
  时间单调=True，dt>0=True。

## 守恒恒等式（有效域）

`R_step = dV_valid - V_rain - V_point - V_ext + V_to_nodata - V_drydelta - V_clip`

- 逐步恒等式最大偏差：1.074e-08 m³（CSV 复算）
- ΣR_step = 17.164359 m³；R_cumulative 末值 = 17.164359 m³
- max |R_step| = 0.171617 m³

## 分项累计（m³）

| 项 | 值 |
|---|---:|
| dV_valid_storage | 684749.640 |
| V_rain_actual | 0.000 |
| V_point_source_net | 29073599.133 |
| V_external_boundary_net_valid | -28388866.657 |
| V_valid_to_nodata_net | 0.000 |
| V_drycheck_delta | 0.000 |
| V_negative_clip_correction | 0.000 |
| V_face_mismatch_valid | 0.000 |
| V_nodata_drain | 0.000 |
| R_step | 17.164359 |
| n_drycheck / n_clip | 0 / 0 |
| n_valid / n_nodata | 1596375 / 0 |

## FP64 / FP32 储量对照

- V_all_fp64 末值：213209767.102000 m³
- V_all_fp32 末值：213209767.438000 m³
- FP64 − FP32：-0.335394 m³

## 结论

账本逐步记录完整、时间单调、恒等式闭合。R_step 与 dry-check/clip/face-mismatch
可区分并单独量化。该脚本不改变任何求解器文件。
状态：diagnostic_pass。
