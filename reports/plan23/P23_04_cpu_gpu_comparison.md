# P23-04 CPU ACC 与 CUDA ACC 一致性诊断

- 状态：**diagnostic_pass**（diagnostic_only；不进入正式门禁）
- 输入：P23-03 合成算例；E2 6 h/24 h 成对运行（CPython 只读比较）。
- 精度：solver 均为 float（`_NUMERIC_MODE=0`）；对比快照 precision=6。

## 结论

1. E2 计算路径：CPU 与 CUDA ACC 的前 6 h 水深最大差 `2.28e-4 m`、RMSE `2.2e-6 m`，尾时刻储量差 `3.77 m3`（2.13e8 m3 的 1.8e-8），负水深/NaN 均为 0；边界流量在修正 CPU Q 单位后逐快照一致。
2. 但 CPU/CUDA 的单位约定不同：CPU `.Qx/.Qy` 为 **m3/s**（`fp_acc.cpp` 返回 `Q*dx`），CUDA 为 **m2/s**（快照写 `Qxold`，已 `/dx`）。6 h 第一快照北边界 CUDA 72.129 vs CPU(原始) 3606.45，除以 50 后 72.12903 才一致。这是 P23-01/R07 系列记账问题的又一实例，不表示动力学差异。
3. 合成算例的差异集中在 limiter/NoData：M04-B/C/D 最大水深差 2.87 m、M01-B 980.65 m、M05-A/B 3–5 m；M01-A、M02、M03 在精度量级。因此不能把 E2 的一致性外推为『所有分支等价』；但也不能用合成差异宣称 E2 存在 CUDA 专有质量误差。
4. 源码结构差异（R02）：CPU `DryCheck`（util.cpp）原地缩放共享 Q，CUDA 用单元局部 `WDweight` 缩放副本且不写回 Q。E2 全事件 dry-check 触发 557572 次，但两侧同干的情形下该差异不改变 H；合成 M04 的极端薄层才是其显著场景。

## 成对运行

| 对照 | 快照数 | max abs Δh (m) | RMSE (m) | CUDA 末储量 (m3) | CPU 末储量 (m3) |
|---|---:|---:|---:|---:|---:|
| C04E2_6h | 13 | 0.000232 | 2.2e-06 | 213209767.025 | 213209763.253 |
| C04E2_24h | 49 | 0.000411 | 2.35e-06 | 212898018.977 | 212898012.278 |

## P23-04 需要保留的保留意见（已写入 P23-03 更正）

- P23-03 原报告称 CPU/CUDA 『一致（精度量级）』过于笼统；正确表述是：封闭/降雨/QVAR 路径一致，**湿干/NoData 极薄层路径显著不同**，详见上表合成差异。

## 可复算

- JSON：`reports/plan23/P23_04_cpu_gpu_comparison.json`（含逐快照/通量序列）。
- CSV：`reports/plan23/P23_04_cpu_gpu_comparison.csv`（合成 + E2 汇总）。
- 账本：`ledger.cuda6` / `ledger.cuda24` 给出逐内部步 R（audit v2，50 列全字段）；CPU 无 audit CSV。
- 6 h 成对运行：`P23_E2AUDIT_short6h_p6_v3` vs `P23_C04E2_cpu_acc_2e5f0ba_20261218T083400`；24 h：`P23_C04E2_cuda_acc_24h_v3` vs `P23_C04E2_cpu_acc_2e5f0ba_20261218T104500`。v2 构建与 v1 快照逐字节一致。
