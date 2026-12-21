# WP06 细-粗参考解

- `WP06_fine_coarse_summary.csv`：19 个场景 x 44 条（variant）对照（10 m 细网格参考解 vs 50 m 等效）。
- `WP06_case_registry.csv`：63 个 run（19 个 fine + 44 个 coarse）的 run 目录、返回码。
细网格 120x60@10 m（1200x600 m），粗网格 24x12@50 m，S0=0.002，Q=0.5 m2/s 单宽（总 300 m3/s），7200 s，存快照每 300 s。所有 run 的 manifest 在 `manifests/plan24_r2/P24R2_WP06_roughness_benchmark.json`。
