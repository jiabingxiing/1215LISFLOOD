# WP06 粗糙度基准测试

- `WP06_CRITERIA_EVALUATION.csv`：44 条（场景×变体）预注册判据逐条布尔（P1–P5）+ PASS。
- `tests/plan24_r2/test_wp06_roughness_benchmark.py`：pytest 回归测试（判据、量化、方向模型、manifest）。

预注册判据：P1 稳态流量相对误差 ≤5%；P2 稳态水位 RMSE ≤0.05 m；P3 |Qin−Qout|/Qin ≤1e-3；
P4 t50 ≤10% 且出口峰值 ≤10%；P5 均匀流不劣化 |ΔQ/Q|≤1%。
PASS = P1–P4 全满足（P5 只对均匀场景适用，6/6 通过）。结果 25/44 PASS，19 场景中 6 个无解。
t50 采用相邻快照线性插值值（`t50_rel_err`）；300 s 快照档位原值列 `t50_snap_rel_err`。
