#!/usr/bin/env bash
# 等当前 IMERG 主进程退出后，自动续跑剩余事件（新脚本带检索重试与断点续跑）。
set -u
cd /data/xiongjiabing/Projects/1215LISFLOOD
while pgrep -f "01_download_imerg.py" >/dev/null 2>&1; do
  sleep 60
done
for attempt in 1 2 3 4 5 6 7 8; do
  echo "$(date -Is) resume attempt $attempt" >> logs/imerg_resume.log
  .venv/bin/python -u scripts/01_download_imerg.py >> logs/imerg_resume.log 2>&1
  rc=$?
  echo "$(date -Is) attempt $attempt exit=$rc" >> logs/imerg_resume.log
  # 两个事件都齐了就停
  e2=$(ls data/raw/imerg/E2/*.HDF5 2>/dev/null | wc -l)
  e1=$(ls data/raw/imerg/E1/*.HDF5 2>/dev/null | wc -l)
  echo "$(date -Is) e2=$e2 e1=$e1" >> logs/imerg_resume.log
  if [ "$e2" -ge 577 ] && [ "$e1" -ge 529 ]; then
    echo "$(date -Is) all done" >> logs/imerg_resume.log
    break
  fi
  sleep 120
done
