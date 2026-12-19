#!/usr/bin/env bash
# SWOT RiverSP Version D 五省区下载编排：
#   1) 宁明优先：Reach (仅真正覆盖宁明的 4 个 pass) -> Node (同上)
#   2) 五省剩余：Reach -> Node
# 每个阶段自动重跑（断点续传），全部完成后写 done 标记。
set -u
cd /data/xiongjiabing/Projects/1215LISFLOOD
source ~/.venvs/swot/bin/activate

LOG_DIR=logs
mkdir -p "$LOG_DIR"
STATUS_FILE="$LOG_DIR/swot_download_status.txt"

note() { echo "$(date -Is) $*" | tee -a "$STATUS_FILE"; }

run_stage() {
  local label="$1" product="$2" scope="$3" threads="$4"
  local attempt=1
  while [ "$attempt" -le 8 ]; do
    note "[$label] attempt $attempt start"
    python -u scripts/swot_download.py --product "$product" --manifest "$scope" \
      --threads "$threads" >> "$LOG_DIR/swot_${label}.log" 2>&1
    local rc=$?
    note "[$label] attempt $attempt exit=$rc"
    if [ "$rc" -eq 0 ]; then
      return 0
    fi
    attempt=$((attempt + 1))
    sleep 60
  done
  note "[$label] FAILED after retries"
  return 1
}

# 1) 宁明优先：Reach
run_stage "ningming_reach" reach ningming 6
touch "$LOG_DIR/swot_ningming_reach_done.flag"
note "NINGMING REACH DONE"

# 2) 宁明优先：Node
run_stage "ningming_node" node ningming 6
touch "$LOG_DIR/swot_ningming_node_done.flag"
note "NINGMING NODE DONE"

# 3) 五省剩余：Reach, then Node（已存在文件自动跳过）
run_stage "all_reach" reach all 6
touch "$LOG_DIR/swot_all_reach_done.flag"
note "ALL REACH DONE"

run_stage "all_node" node all 6
touch "$LOG_DIR/swot_all_node_done.flag"
note "ALL NODE DONE"

note "ALL DONE"
