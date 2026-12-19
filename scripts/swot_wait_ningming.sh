#!/usr/bin/env bash
# Block until Ningming Reach+Node downloads finish (or orchestrator exits), then print a summary.
set -u
cd /data/xiongjiabing/Projects/1215LISFLOOD
for i in $(seq 1 2000); do
  if [ -f logs/swot_ningming_reach_done.flag ] && [ -f logs/swot_ningming_node_done.flag ]; then
    echo "NINGMING_ALL_DONE"
    bash scripts/swot_check_progress.sh
    exit 0
  fi
  if ! pgrep -f "01c_swot_download.sh" >/dev/null 2>&1; then
    echo "ORCHESTRATOR_EXITED"
    bash scripts/swot_check_progress.sh
    exit 1
  fi
  sleep 30
done
echo "TIMEOUT_WAITING"
exit 2
