#!/usr/bin/env bash
# P24R2-01：组装可用的 compute-sanitizer（不动系统、不动项目 .venv）。
#
# 本机 /usr/bin/compute-sanitizer（2022.4.1）与其注入库被 Ubuntu 分放在不同目录，且运行时还需要
# 同目录下的 TreeLauncherSubreaper 助手；直接运行报 “Unable to find injection library”
# （即上一轮 exit 13 的真实原因，与有无 GPU 无关）。2022.4.1 对当前驱动/Blackwell 还会以
# “Target application terminated before first instrumented API call” 失败。
# 这里把 NVIDIA 官方 PyPI 包 nvidia-cuda-sanitizer-api-cu12（12.9.79，sanitizer 2025.2.1.0）
# 装到 runs/plan24_r2/ 下的隔离 venv，再与系统的两个 TreeLauncher 助手拼成一个私有目录。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
TOOL="$ROOT/runs/plan24_r2/P24R2_01_sanitizer_tool"
VENV="$TOOL/venv"
rm -rf "$TOOL"; mkdir -p "$TOOL/cs"
uv venv "$VENV" --python /usr/bin/python3 >/dev/null
uv pip install --python "$VENV/bin/python" "nvidia-cuda-sanitizer-api-cu12==12.9.79" >/dev/null
SP="$VENV/lib/python3.12/site-packages/nvidia/cuda_sanitizer_api"
cp "$SP/bin/compute-sanitizer" "$TOOL/cs/" && chmod +x "$TOOL/cs/compute-sanitizer"
cp "$SP/lib/"*.so "$TOOL/cs/"
cp /usr/bin/TreeLauncherSubreaper /usr/bin/TreeLauncherTargetLdPreloadHelper "$TOOL/cs/"
"$TOOL/cs/compute-sanitizer" --version | tail -1
sha256sum "$TOOL/cs/compute-sanitizer" "$TOOL/cs/libsanitizer-collection.so" "$TOOL/cs/TreeLauncherSubreaper" | tee "$TOOL/tool.sha256"
echo "sanitizer dir: $TOOL/cs"
