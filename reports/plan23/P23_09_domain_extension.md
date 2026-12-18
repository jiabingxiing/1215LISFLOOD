# P23-09 E07-B 下游 5 km 域扩展（已构建并运行 OUT-A/OUT-B）

- 状态：**diagnostic_pass**（diagnostic_only；独立工程分支）
- 扩展：北界 +5 km = 100 行 50 m；y 2485147.62 → 2490147.62；新域 1175×1485。
- 原域行列号整体 +100，无重采样/半格平移；xll/yll/res 不变。
- 扩展栅格/强迫均在独立目录 `data/processed/plan23_ext/`、`data/interim/plan23_ext/`；原 `data/processed` 未改。

## 1. 覆盖审计（需要 22.5066°N）

| 源 | 类型 | 可用 | 北界 lat | 覆盖 |
|---|---|---:|---:|---:|
| main_dem_raw | raw | True | 26.5134 | True |
| processed_dem | processed | True | 22.4615 | False |
| extended_dem | processed | True | 22.5066 | True |
| merit_d8 | raw | True | 24.9996 | True |
| worldcover | raw | True | 24.0000 | True |
| grwl | raw | True | 23.9999 | True |
| imerg_raw | raw | True | 89.9500 | True |
| imerg_E2_grid | processed | True | 22.4500 | False |
| config_aoi | config | True | 22.4500 | False |

- 阻塞源：无；需重算但已重建：['processed_dem', 'imerg_E2_grid', 'config_aoi']。
- 结论：原始 DEM/MERIT/WorldCover/GRWL 与 IMERG 全球原始网格都覆盖 22.45–22.51°N；旧 AOI 配置与 interim 网格是唯一缺口，已用 CLI 覆盖在独立目录重建（未改 config、未改原 processed/interim）。

## 1b. 输入 SHA256

| 输入 | SHA256 |
|---|---|
| ext_dem | `4e076e30d0d47382964203e17d786ce01d9c655122235ebf73b01b5e8862c426` |
| ext_bed | `3facaff4ebe3ead3c5185eee5234116a8121eb70936c49c76b2ebb2469c91c5c` |
| ext_manning | `f26571700dc77c53ce70f64895989c14a2c322c342f93162f66e7c8d8173fea2` |
| ext_rain | `5cbfedd73a81d5251c142da984eed57c3257a4af365fbac8305ef8656c07806a` |
| outa_dem | `38910793c9fd2a304be49549e1b7f08c9b63284f599bb9e965ad7c52785b7806` |
| outb_dem | `9dbdd4990695b9445f759a28b69721cafb6a43c5fa836870923bc3b3deb48fff` |
| outa_bdy | `a7eaa657f7e4a444f9a29a357a999cb49f87655b348f02cbd612308db00c85c0` |
| outb_bdy | `a7eaa657f7e4a444f9a29a357a999cb49f87655b348f02cbd612308db00c85c0` |
| outa_rain | `6e20d61d1a6f04b1615e2786b615745a71aa070a5f3465634094fafd665f9341` |
| outb_rain | `b9fdf2dff8b8049ac8ac17676a8b07d03951d82c032fb09057d27e8b247dca98` |
| outa_start | `99baac81a6f52feeb0b78095d31f36231f6d57a287fcdf41ba0f76c1c4440739` |
| outb_start | `17cf07c1b6983a04e3a403e4b43a5a26bae072da5c55f8ae55a273d7b85dff5a` |
| outa_bci | `d19c8f37254e2f334e6e940cc196d7af66e38499fe7a2d29812747ca44bd10c4` |
| outb_bci | `c3ee5fc76bf5372a39e36f02f7ca425c1d03b3ed4332a40e8d64142bc18611e9` |
| outbr_rain | `6e20d61d1a6f04b1615e2786b615745a71aa070a5f3465634094fafd665f9341` |

## 2. 构建步骤与实际命令

- DEM：`scripts/02_dem.py --utm-bbox <xll> <yll> <right> <top> --out data/processed/plan23_ext/terrain --skip-glo`
- 河槽：`scripts/03_channel.py --terrain-dir data/processed/plan23_ext/terrain --out-dir data/processed/plan23_ext/channel`
- Manning：`scripts/06_manning.py --channel-dir data/processed/plan23_ext/channel --out-dir data/processed/plan23_ext/roughness`
- IMERG：`scripts/07_imerg.py --event E2 --bbox 106.90 21.96 107.70 22.51 --out-dir data/processed/plan23_ext/forcing --interim-dir data/interim/plan23_ext/imerg`
- 净雨：`scripts/08_forcing.py --forcing-dir data/processed/plan23_ext/forcing --event E2`
- 算例：`scripts/09_case.py ... --terrain-dir/--channel-dir/--roughness-dir/--forcing-dir/--imerg-interim-dir --start-wd <spin>/start_steady.wd`
- 预热：`scripts/09b_spinup.py --case <...> --hours 144 --run --gpu 2`（A/B 各一次）
- 运行：CUDA ACC 原生产二进制，GPU 2，240 h；CUDA_VISIBLE_DEVICES=2。
- 同雨对照 OUT-BR：复制 OUT-B 的 dem/manning/start/bci/bdy/run.par，仅把 `net_rain.rain` 换成 OUT-A 的 124.28 mm 序列，再跑 240 h（run_id `P23_OUTBR_cuda_acc_e076598c_20261218130000`）。

## 3. 构造一致性与对齐校验

- 12.5 m 网格上，扩展分支与原分支的重叠区中 **depth/centerline/upa/channel_mask/manning/manning_floodplain 逐格完全相同**；dem_smooth 最北 1 行 137 格（≤1 m）不同；河槽烧槽 dem_channel/宽度/corridor 在重叠区最北 0–42 行有局部差（最多 1581/153/79 格，宽/掩膜最大 255/185），是 12.5 m 河槽烧槽与 3×3 平滑/走廊膨胀在接缝处的边界效应，未影响重叠区以南。
- 时间-空间一致性：`model.bdy`（QVAR）A/B 逐字节相同（240 h，从 2026-07-01 起）；降雨由扩展 AOI 重算，B 的 7×8 IMERG 格覆盖到 22.507°N（A 为 6×9 格到 22.461°N），净雨总量 A 124.3 mm、B 116.9 mm（域平均随 AOI 变化，已登记为 A/B 的混杂因素）；startfile 由各自 144 h 预热末态提供。
- 50 m 算例中，OUT-B 第 100–1174 行与 OUT-A 第 0–1074 行的 DEM 差 197 格（最大 9.12 m，位于北侧接缝 0–10 行），Manning 差 13 格，start.wd 差 9 格；主要来自新域预热初场差异，不是重采样。

## 4. 站点指标（window-wet-max depth，base=48 h）

| 域 | 站 | NSE_rise | RMSE_rise (m) | 峰现时差 (h) |
|---|---|---:|---:|---:|
| OUT-A | 80704100 | 0.8700 | 1.0103 | +7.95 |
| OUT-A | 80704000 | 0.8755 | 1.2348 | +1.52 |
| OUT-B | 80704100 | 0.8734 | 0.9969 | +8.02 |
| OUT-B | 80704000 | 0.8727 | 1.2490 | +1.52 |
| OUT-BR | 80704100 | 0.8700 | 1.0103 | +7.97 |
| OUT-BR | 80704000 | 0.8755 | 1.2348 | +1.53 |

## 5. 质量账本（外部、快照）

| 域 | E_mass | ΔV (m3) | Qin (m3) | Rain (m3) | Qout (m3) | 残差 (m3) |
|---|---:|---:|---:|---:|---:|---:|
| OUT-A | 0.002317 | 483,339,927 | 1,498,088,228 | 496,001,704 | 1,506,130,344 | -4,619,660 |
| OUT-B | 0.002306 | 494,926,105 | 1,498,088,228 | 509,801,012 | 1,508,332,810 | -4,630,326 |
| OUT-BR | 0.002339 | 521,748,625 | 1,498,088,228 | 542,141,397 | 1,513,708,004 | -4,772,997 |

- 三者都超 0.001 门限、量级相同；北界扩展没有改善质量门。
- 出口仍 100% 在北边界；South/West/East 出流为 0。
- BR（扩展几何 + OUT-A 雨）的 E_mass 0.002339 与 A 0.002317 同量级，说明质量门压力也不是出口几何造成的。

## 6. 原域内每格水深差（OUT-B − OUT-A，裁回原域）

| 快照 | t (h) | 差异格数 | max |Δh| (m) | RMSE (m) | RMSE 行0-60 / 60-400 / 400+ |
|---:|---:|---:|---:|---:|---|
| 0 | 0.5 | 2924 | 9.377 | 0.079 | 0.328 / 0.032 / 0.000 |
| 30 | 15.5 | 2929 | 9.398 | 0.080 | 0.328 / 0.032 / 0.000 |
| 240 | 120.5 | 229871 | 9.048 | 0.078 | 0.316 / 0.033 / 0.017 |
| 300 | 150.5 | 142257 | 12.541 | 0.129 | 0.501 / 0.080 / 0.030 |
| 480 | 240.5 | 161133 | 9.749 | 0.126 | 0.495 / 0.056 / 0.044 |

## 7. 判定与范围

- 出口下移 5 km 后，县城/宁明的水位指标变化很小（NSE 差 <0.01、RMSE 差 <0.02 m、峰现时差差 <0.1 h）；**当前出口几何不是站点误差主因**。
- 同雨对照 OUT-BR（扩展几何 + OUT-A 雨）的站点指标与 OUT-A 完全同量级（NSE 0.8700/0.8755），甚至比 OUT-B 更接近 OUT-A；这说明 OUT-B 与 OUT-A 的微小指标差来自 AOI 变化导致的域平均雨量（124.3→116.9 mm），而不是出口下移。
- 站点误差仍是 RMSE ≈1.0–1.25 m、县城峰现晚 8 h；这些属于水位/结构/边界误差，不是出口位置问题。
- 原域水深差主要在北侧接缝行（0–60）且 RMSE ~0.08–0.13 m；个别格 max 9–12 m 是河槽回水位的局部差，需在后续回水区评估中单独核查。
- 未做 HVAR（出口控制水位/垂向基准未闭合）；5 km 仍可能位于回水区，如后续需要可加长延伸，但不得机械固定 5 km。

## 8. 限制与混杂因素

- 扩展只做北界 +5 km（100×50 m 行）；未评估更下游或支流延伸。
- OUT-A/OUT-B 的初始条件来自各自 144 h 预热，不是同一 startfile；对照中这引入约 0.08 m 的原域初始水深差（北侧 0–60 行最大 9.4 m）。
- A/B 的净雨序列也不同（A 124.3 mm、B 116.9 mm，AOI 北扩后域平均改变 7.4 mm）；因此 A/B 差异包含“域几何 + 雨量域平均”两种因素，不能全部归因于出口位置。为此跑了同雨对照 OUT-BR（扩展几何 + OUT-A 雨），其指标与 OUT-A 一致，支持“差异来自雨量域平均”的判断。
- 未做 HVAR（出口控制水位/垂向基准仍不可信）；未改正式 config/processed。
- 扩展路径未修改 config/events.yaml 的 AOI；脚本通过 --bbox/--utm-bbox 与独立目录实现。

## 9. 产物

- terrain: `data/processed/plan23_ext/terrain`
- channel: `data/processed/plan23_ext/channel`
- roughness: `data/processed/plan23_ext/roughness`
- forcing: `data/processed/plan23_ext/forcing`
- imerg: `data/interim/plan23_ext/imerg`
- case_outb: `runs/diagnostics/PLAN23/OUT-B/case_run`
- case_outa: `runs/diagnostics/PLAN23/OUT-A/case_run`
- run_outb: `runs/diagnostics/PLAN23/P23_OUTB_cuda_acc_e076598c_20261218121500`
- run_outa: `runs/diagnostics/PLAN23/P23_OUTA_cuda_acc_e076598c_20261218121500`
- run_outbr: `runs/diagnostics/PLAN23/P23_OUTBR_cuda_acc_e076598c_20261218130000`

## 10. 停止条件与下一步

- 未触发数据缺失停止条件（原始源全覆盖；旧 AOI/processed 用 CLI 覆盖在独立目录重建，未改正式配置）。
- 未做 HVAR：出口控制水位/垂向基准不可信，触发 §13.3 的 HVAR 前置条件。
- 下一步（只列允许项）：若继续，应按 §13.3 用证据决定是否加长延伸；优先转向站点水位幅度误差（P23-06）与外部/内部账本缺口（P23-05/P23-10），而不是机械固定 5 km。

## 11. 代码改动

- `scripts/02_dem.py`：新增 `--utm-bbox`（显式 UTM 窗口，保持原生对齐）。
- `scripts/03_channel.py`：新增 `--terrain-dir`/`--out-dir`。
- `scripts/06_manning.py`：新增 `--channel-dir`/`--out-dir`。
- `scripts/07_imerg.py`：新增 `--bbox`/`--out-dir`/`--interim-dir`。
- `scripts/08_forcing.py`：新增 `--forcing-dir`/`--event`。
- `scripts/09_case.py`：新增 `--terrain-dir`/`--channel-dir`/`--roughness-dir`/`--forcing-dir`/`--imerg-interim-dir`；manifest 增加 `plan23_extension` 记录目录与 extent。
- `src/lfp/domain_builder.py`：更新覆盖审计（区分 raw/processed/config）与 `extension_artifacts()`。
- 全部为可选参数，默认值保持原行为；未修改任何正式配置/门禁。
