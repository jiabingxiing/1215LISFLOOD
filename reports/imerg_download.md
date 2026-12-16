# IMERG 下载与校验记录

## 数据源与窗口

| 项 | 值 |
|---|---|
| 产品 | GPM_3IMERGHHL（IMERG Late），V07 / V07C |
| 为什么不是 Final | `GPM_3IMERGHH` 的 CMR 覆盖止于 2025-09-30，2026 年事件检索为 0；Late 滚动更新覆盖到 2026-12 |
| 认证 | `earthaccess.login(strategy="netrc")`，`~/.netrc` 已含 `urs.earthdata.nasa.gov`、`gpm1.gesdisc.eosdis.nasa.gov` |
| AOI 检索框 | 106.90–107.70°E / 21.60–22.45°N（bbox 只影响检索，文件本体为全球 0.1° 网格） |
| 窗口配置 | `config/events.yaml`（唯一来源）：E2 = 2026-07-01~07-13，E1 = 2026-08-18~08-29，均含 2 天 spin-up |

## 已完成：E2（2026-07，率定事件）

| 项 | 值 |
|---|---|
| 检索文件数 | 577 |
| 已下载 | **577**（全部） |
| 预期时间点数 | 576（7/1 00:00 → 7/12 23:30 每半小时） |
| 缺失 | **0** |
| 网格 | 全部 `[1, 3600, 1800]` |
| 体积 | 4,500,339,955 B（4.19 GiB） |
| manifest | `data/raw/imerg/E2/manifest.json`（含逐文件 sha256） |
| 校验报告 | `data/raw/imerg/E2/verify.json` |

> 577 与 576 的差 1：检索把窗口右端 7/13 00:00 的 granule 也纳入（闭区间），属正常，不是重复。

## 已完成：E1（2026-08，验证事件）

| 项 | 值 |
|---|---|
| 检索文件数 | 529 |
| 已下载 | **529**（全部） |
| 校验 | missing 0，网格 `[1,3600,1800]`，4,315,839,579 B（4.02 GiB） |

## 下载实现要点（`scripts/01_download_imerg.py`）

1. `earthaccess.search_data` 做了 **6 次重试**（CMR 偶发 `ConnectionResetError(104)` / 网络不可达）。
2. 逐个 granule 下载，失败重试 5 次，仍失败写入 `failed.json`，**不静默跳过**。
3. 断点续跑：已存在且大小与 CMR `size`（单位 MiB × 1048576）一致的文件跳过。
4. 清理 `partial_*` 临时文件时只清理 **超过 1 小时** 的，避免多进程并发下载时互删。
5. 结束写 `manifest.json`（逐文件 sha256、字节数）。
6. 并发：E2、E1 各一个 screen 会话；实测单会话吞吐约 1 文件/22 s，双会话聚合约 1 文件/17 s（NASA 端限速为主）。

## 校验实现（`scripts/02_verify_imerg.py`）

- 文件名解析：`3B-HHR-L.MS.MRG.3IMERG.YYYYMMDD-SHHMMSS-EHHMMSS.nnnn.V07C.HDF5`，取 `YYYYMMDD` + `S` 后 6 位。
- 检查：时间戳连续（每 30 min）、HDF5 可读、`Grid/precipitation` 形状一致、缺失清单。
- 输出 `verify.json`。

## 运行状态（2026-12-15 15:55 全部结束）

| screen 会话 | 作用 |
|---|---|
| `imerg-dl` | E2 主下载（已结束） |
| `imerg-e1` | E1 下载（已结束，574/529→529 全部完成） |
| `imerg-resume` | 自动续跑守护（已退出） |

全部 screen 会话已清理，无残留进程。

## 收尾统计

| 事件 | 文件 | 字节 | 缺失 |
|---|---:|---:|---:|
| E2 | 577 | 4,500,339,955 | 0 |
| E1 | 529 | 4,315,839,579 | 0 |
| 合计 | 1106 | 8,816,179,534 | 0 |

## 下一步（降雨使用）

- 按 AOI 从全球 0.1° 网格裁出研究区（`Grid/lat`、`Grid/lon` 为 ±0.05 中心点）。
- 半小时累计 mm → 逐时求和，与 ERA5 逐时做累计量对比（偏差 > 20% 需在报告说明）。
- 净雨（SCS-CN / Green-Ampt）由 `scripts/08_forcing.py` 生成 `.rain`；模型降雨单位为 mm/h（S1 已实测）。
- **不要把 IMERG 与 ERA5 两源混成一个驱动**；报告须给出两套结果作为驱动不确定性带。
