# P23-00 基线、源码与运行环境冻结

**状态：PASS**

## 1. 基线核对（P22 manifest）
- 基线：`runs/E2/50m-s11best-imerg`
- P22 manifest 记录哈希 39 条；本次重算 39 条；
  核心物理输入不一致 0 条；缺失 0 条；
  provenance 脚本差异 1 条（`scripts/09_case.py`：P22 执行期间
  增补 PLAN22 几何覆盖参数；基线 run 输入未被改动，见 json `provenance_changed`）。
- 基线 solver binary SHA256：`e076598c5120c963ac8e09087180bf556762e1d9b0ba433caabd0570ca60ab16`（与 P22 记录一致：True）。
- CPU build binary SHA256：`da32cda8e82a67268264f45e796aee14b169b957a1d21353657e42a9b7b6d3ab`。
- 安全锁：`allow_e1_execution=False`，
  `allow_threshold_change=False`，
  S11 gate pass=False。

## 2. 源码版本
- 主仓库 commit：`2e5f0ba767af7563974e43a03d466fcef8d5b376`，branch `master`。
- 求解器源码目录：`/data/xiongjiabing/Projects/1215LISFLOOD/models/lisflood-fp-8.3`，remote `https://github.com/ihaseeburrehman/LISFLOOD-FP-8.3.git`，
  commit `5d9b579e32b7fd18bdb31f0d74c746ff7afe5eb1`，dirty 文件 6 个
  （P22 构建时已存在的本地改动：NUMA optional、snapshot.wait、HAVE_NUMA guard；
  dirty diff SHA256 `e5f222e7cf4c121ee0d68e2c22dc1622bf69e18cbafd083b25f64833e79bb882`）。
- 构建选项见 `P23_00_cmake_cache_excerpt.txt`；`NUMERIC_TYPE=float`
  （`config.float.cmake` `_NUMERIC_MODE=0`）；`_NETCDF=1`。

## 3. 运行环境
- `gcc (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0`；`g++ (Ubuntu 13.3.0-6ubuntu2~24.04.1) 13.3.0`；CUDA：`nvcc: NVIDIA (R) Cuda compiler driver`。
- GPU（运行时查询）：
```
0, NVIDIA RTX PRO 5000 72GB Blackwell, 71440 MiB, 73415 MiB, 89 %, 620.73.04
1, NVIDIA RTX PRO 5000 72GB Blackwell, 67734 MiB, 73415 MiB, 91 %, 620.73.04
2, NVIDIA RTX PRO 5000 72GB Blackwell, 122 MiB, 73415 MiB, 0 %, 620.73.04
3, NVIDIA RTX PRO 5000 72GB Blackwell, 18 MiB, 73415 MiB, 0 %, 620.73.04
```
- 磁盘可用 4.3 TB、内存 251 GB。

## 4. 阻塞项
- 无

## 5. 后续工作树策略
- 不修改/不覆盖 `models/lisflood-fp-8.3/build/lisflood`。
- PLAN23 instrumentation 在独立副本/工作树中实现，补丁保存至 `models/patches/plan23/`，
  诊断二进制单独命名（`lisflood-plan23-audit`）。
