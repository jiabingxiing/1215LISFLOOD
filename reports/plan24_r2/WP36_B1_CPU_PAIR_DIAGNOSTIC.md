# WP36-B：贵港 B0/B1 同二进制 CPU 配对（DIAGNOSTIC_ONLY）

- 状态：`EXECUTED_DIAGNOSTIC`（沿用 WP26）；Path A `BLOCKED_SOLVER_IDENTITY`；B2 `BLOCKED_INSUFFICIENT_Q_PROVENANCE`
- 二进制：`models/lisflood-fp-8.1/...` Linux CPU full-double，sha256 `067376a68e5992ab788bff343074d0ff1f0a5a6c716c26ff5054fa9061778674`（B0/B1 相同）
- 历史 B0 为 Windows PE `65130608…` → 不同二进制，Path A 仍不可比；本配对**不是**历史 B0 续算。
- 输入：B0_CPU_CONTROL 与历史 B0 的 dem/rain/par/bci 同哈希；B1_CPU 仅 `yujiang.bdy` 不同；
  `WP16-B1-H1` 是已停机的不完整 run，不引用。

| 量 | B0_CPU_CONTROL | B1_CPU | Δ |
|---|---:|---:|---:|
| v_in (m³) | 5,378,394,899.0 | 4,992,101,772.9 | −386,293,126.1 (−7.18%) |
| v_end (m³) | 1,758,292,323.7 | 1,695,979,222.6 | −62,313,101.1 (−3.54%) |
| e_mass | 6.055e−05 | 7.972e−05 | +1.917e−05 |
| wse_peak (相对, m) | 28.336 | 28.278 | −0.058 |
| wse_peak_time (h) | 234 | 234 | 0 |
| 5×5 max wet cells | 41 | 41 | 0 |

- 边界解释：B1-H1 把 B0 三角线整体乘 0.928177，使 Q(230 h)=10500 m³/s；峰 10674 @228 h，峰早于锚点 2 h。
- 峰值 WSE 28.3 m 是 config anchor 5×5 相对水位；G7 未闭合，**不得**与站点 43.09 m 绝对水位直接比较。
- 结论：只说明“在该 CPU 参考求解器、336 h、该缩放情景下，缩小边界幅值后相对水位降低约 0.058 m、峰时不变”；
  不是历史 GPU 结果，不是独立验证，不能支持 B2。
