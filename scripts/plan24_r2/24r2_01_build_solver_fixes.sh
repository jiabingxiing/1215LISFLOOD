#!/usr/bin/env bash
# P24R2-01：在隔离源码副本上构建 CUDA ACC 数值修复二进制（不覆盖生产二进制）。
#
# 源码基线 = models/lisflood-fp-8.3-p23 @ 7ab2474（= 生产源码状态：上游 5d9b579e + 3 个本地补丁）。
# 三个构建目录：
#   build-plan24r2-acc-A0   基线原样重建（用于检验工具链在输出层面逐位复现生产二进制）
#   build-plan24r2-acc-A    + 0001 补丁：dt_field 零初始化（initcheck 发现的未初始化读取；数值中性）
#   build-plan24r2-acc-AB   + 0002 补丁：干湿限制器逐面唯一系数（R02）
# 用法：bash scripts/plan24_r2/24r2_01_build_solver_fixes.sh [A0] [A] [AB]   （cwd = 仓库根；缺省全部）
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
M="$ROOT/models"
CE="/data/xiongjiabing/Projects/1023 久隆 贵港 宁明 二维水动力模拟/2d_hydro_project/gpu/build/conda-env"
CMAKE="$CE/bin/cmake"
SRC_TREE="$M/lisflood-fp-8.3-p24r2"
LOG="$ROOT/runs/plan24_r2/P24R2_01_builds"
PATCH_DIR="$ROOT/models/patches/plan24_r2"
P1="$PATCH_DIR/0001-acc-zero-init-dt-field.patch"
P2="$PATCH_DIR/0002-acc-face-unique-drycheck-limiter.patch"
mkdir -p "$LOG" "$PATCH_DIR"

if [ ! -d "$SRC_TREE/source" ]; then
  mkdir -p "$SRC_TREE"
  git -C "$M/lisflood-fp-8.3-p23" archive 7ab2474 | tar -x -C "$SRC_TREE"
  (cd "$SRC_TREE" && git init -q && git add -A \
     && git -c user.name=p24r2 -c user.email=p24r2@local commit -qm "base: lisflood-fp-8.3-p23@7ab2474")
fi
reset_tree() { (cd "$SRC_TREE" && git reset -q --hard && git clean -fdq); }

configure_and_build () {  # $1 = 构建目录名
  local B="$M/$1"
  rm -rf "$B"
  "$CMAKE" -S "$SRC_TREE/source" -B "$B" \
    -DCMAKE_BUILD_TYPE=Release -D_CONFIG="$SRC_TREE/config.float.cmake" \
    -DCMAKE_CUDA_ARCHITECTURES=90 -DCMAKE_CUDA_COMPILER=/usr/bin/nvcc \
    -DCMAKE_CXX_COMPILER=/usr/bin/g++-12 -DCMAKE_C_COMPILER=/usr/bin/cc \
    -DCMAKE_PREFIX_PATH="$CE" -DHDF5_DIR="$CE/lib/cmake/hdf5" -DNetCDF_DIR="$CE/lib/cmake/netCDF" \
    -DNUMA_INCLUDE_DIRS="$CE/include" -DNUMA_LIBRARIES="$CE/lib/libnuma.so" \
    > "$LOG/$1.configure.log" 2>&1
  "$CMAKE" --build "$B" --target lisflood -j 16 > "$LOG/$1.build.log" 2>&1
  sha256sum "$B/lisflood" | tee "$LOG/$1.sha256"
}

build_A0()  { echo "== A0: pristine rebuild";     reset_tree; configure_and_build build-plan24r2-acc-A0; }
build_A()   { echo "== A: +0001 zero-init dt_field"; reset_tree
              (cd "$SRC_TREE" && git apply "$P1")
              configure_and_build build-plan24r2-acc-A; }
build_AB()  { echo "== AB: +0002 face-unique dry-check limiter"; reset_tree
              (cd "$SRC_TREE" && git apply "$P1" && git apply "$P2")
              (cd "$SRC_TREE" && git diff --stat) | tee "$LOG/patches_applied.txt"
              configure_and_build build-plan24r2-acc-AB; }

for t in "${@:-A0 A AB}"; do "build_$t"; done
reset_tree
echo "== done"
