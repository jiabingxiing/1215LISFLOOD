#!/usr/bin/env bash
# 检查宁明优先下载是否完成；供定时任务调用。
# 打印：状态行 + 计数 + 体积；若完成，输出 DONE 标记。
set -u
cd /data/xiongjiabing/Projects/1215LISFLOOD
STATUS_FILE="logs/swot_download_status.txt"
REACH_DIR="/data/xiongjiabing/Datasets/洪涝相关数据/SWOT/river_reach_D"
NODE_DIR="/data/xiongjiabing/Datasets/洪涝相关数据/SWOT/river_node_D"
PROC=$(pgrep -f "01c_swot_download.sh" | head -1 || true)

echo "orchestrator_pid=${PROC:-none}"
echo "reach_zip_count=$(ls "$REACH_DIR"/*.zip 2>/dev/null | wc -l)"
echo "node_zip_count=$(ls "$NODE_DIR"/*.zip 2>/dev/null | wc -l)"
echo "reach_dir_size=$(du -sh "$REACH_DIR" 2>/dev/null | cut -f1)"
echo "node_dir_size=$(du -sh "$NODE_DIR" 2>/dev/null | cut -f1)"
if [ -f logs/swot_ningming_reach_done.flag ]; then echo "NINGMING_REACH_DONE=yes"; else echo "NINGMING_REACH_DONE=no"; fi
if [ -f logs/swot_ningming_node_done.flag ]; then echo "NINGMING_NODE_DONE=yes"; else echo "NINGMING_NODE_DONE=no"; fi
if [ -f logs/swot_ningming_reach_done.flag ] && [ -f logs/swot_ningming_node_done.flag ]; then
  echo "NINGMING_ALL_DONE=yes"
else
  echo "NINGMING_ALL_DONE=no"
fi
tail -3 "$STATUS_FILE" 2>/dev/null || true
