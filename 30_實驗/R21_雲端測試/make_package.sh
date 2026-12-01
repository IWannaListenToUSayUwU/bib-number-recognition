#!/usr/bin/env bash
# 打包雲端要用的程式（雲端運算規則.md 第 5 節 A-1）。只包 git 追蹤、且已 commit 的檔案：程式、設定、模型、評分、正確答案。
# 不含：官方成績、報名名單、原始影片、片段（片段另外上傳到 /vault/bibproject/clips/）。
# 用法（在專案根目錄）：bash 30_實驗/R21_雲端測試/make_package.sh [輸出路徑，預設 ./code.tar.gz]
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
OUT="${1:-code.tar.gz}"
if [ -n "$(git status --porcelain -- 10_程式/src 10_程式/config 30_實驗/run_experiment.py 20_測試基準/MANIFEST.json)" ]; then
  echo "[停止] 程式或設定有沒 commit 的修改；雲端跑的是 commit 過的版本，請先 commit。"; exit 2
fi
git archive --format=tar.gz -o "$OUT" HEAD -- 10_程式/src 10_程式/config 10_程式/models 10_程式/requirements.txt \
  20_測試基準/MANIFEST.json 20_測試基準/gt 20_測試基準/gt_crossing 20_測試基準/score.py 20_測試基準/score_v2.py 20_測試基準/scorecard.py \
  30_實驗/run_experiment.py
if tar -tzf "$OUT" | grep -qiE '官方成績|xlsx|名單'; then echo "[停止] 程式包裡出現官方成績或名單，不能上傳"; rm -f "$OUT"; exit 3; fi
git rev-parse --short HEAD > "$(dirname "$OUT")/code_commit.txt"   # 一起上傳到 /vault/bibproject/，run_info 會記
echo "commit $(git rev-parse --short HEAD) → $OUT（$(du -h "$OUT" | cut -f1)）sha256 $(sha256sum "$OUT" | cut -c1-16)；另寫 code_commit.txt"
