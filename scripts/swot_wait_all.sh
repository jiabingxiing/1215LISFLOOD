#!/usr/bin/env bash
# Block until both five-province stages finish (ALL DONE in status log) or orchestrator exits.
set -u
cd /data/xiongjiabing/Projects/1215LISFLOOD
for i in $(seq 1 8000); do
  if grep -q "ALL DONE" logs/swot_download_status.txt 2>/dev/null; then
    echo "ALL_STAGES_DONE"
    bash scripts/swot_check_progress.sh
    exit 0
  fi
  if ! pgrep -f "01c_swot_download.sh" >/dev/null 2>&1; then
    echo "ORCHESTRATOR_EXITED"
    tail -6 logs/swot_download_status.txt
    exit 1
  fi
  sleep 60
done
echo "TIMEOUT"
exit 2
