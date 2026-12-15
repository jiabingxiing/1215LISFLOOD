# S1 环境与求解器门禁

- 平台：4× NVIDIA RTX PRO 5000 72GB Blackwell（CC 12.0），CUDA 12.0.140；本项目使用 GPU 2/3（GPU 0/1 被占用）。
- 仓库：https://github.com/ihaseeburrehman/LISFLOOD-FP-8.3 分支 main，提交 `5d9b579e32b7fd18bdb31f0d74c746ff7afe5eb1`。
- 许可：`LICENSE` sha256 `3972dc9744f6499f0f9b2dbf76696f2ae7ad8af9b23dde66d6af86c9dfb36986`（GPLv3；Zenodo 元数据写 GPL-2.0，冲突待作者确认）。
- 构建配置：`config.float.cmake`（_NETCDF=1, 单精度, _ONLY_RECT=1, _DISABLE_WET_DRY=0, _CALCULATE_Q_MODE=1）。
- CUDA 架构：`-DCMAKE_CUDA_ARCHITECTURES=90`（CUDA 12.0 不支持 sm_120，由 Blackwell 驱动 JIT）。
- NetCDF：复用本机已有 conda 前缀 `…/2d_hydro_project/gpu/build/conda-env` 的 libnetcdf 4.10.1。
- 源码改动（仅两处，均单独存 patch）：
  1. `models/patches/0001-numa-optional.patch`：Linux 下 NUMA 改为可选并加 `HAVE_NUMA` 守卫（本机无 libnuma 开发库）。
  2. `models/patches/0002-acc-snapshot-wait.patch`：ACC 路径末尾恢复 `snapshot.wait()`。原官方代码注释掉该调用，导致异步快照线程与 `write_max_files` 并发读写 `U.H`，`tests/quick_test.sh` 的 T01/acc 用例随机段错误（gdb 栈：`AsciiRaster::write` ← `Snapshot::write` 异步线程）。这是运行期崩溃修复，不改变数值公式。

## 门禁结果

- `build/lisflood -version` → `LISFLOOD-FP 8.3`, `CUDA supported`, `Rectangular channels only`, `_CALCULATE_Q_MODE 1`。
- `tests/quick_test.sh build/lisflood`（CUDA_VISIBLE_DEVICES=3）→ `QUICK TEST PASSED`（15/15；日志 `logs/s1_quick_test.log`）。
- 二进制 sha256 见 `models/manifest.json`。
- CPU 参照：`build-cpu/lisflood`（同源码，`-DCMAKE_CUDA_COMPILER=OFF`，仍为单精度配置）用于 CPU/GPU 合成算例对照，见 `reports/benchmarks.md`。
