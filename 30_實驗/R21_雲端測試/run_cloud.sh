#!/usr/bin/env bash
# 雲端執行腳本 v2（2026-12-01，第二期）：在 GPUtw 執行個體（Ubuntu 22.04＋CUDA 12 範本）上跑正式流程，一次可跑多段。
# 輸入都在 /vault/bibproject/：code.tar.gz、code_commit.txt（make_package.sh 產生）、requirements_linux_cu128.txt、clips/<片段>.mp4。
# 輸出：/vault/bibproject/out/<時間>_<實驗名>/ —— 每段一跑完就複製過去（中途失敗也保得住已完成的段）；最後寫 STATUS（ok／failed）。
# 用法：bash /vault/bibproject/run_cloud.sh <實驗名> <片段1> [片段2 ...]
#   保留卷要另外加環境變數 HOLDOUT=1（定版時才跑，會記進 holdout_曝光紀錄.md）。BIB_NODE＝節點代號（記進 run_info）。
set -euo pipefail
export UV_HTTP_TIMEOUT=600 UV_CONCURRENT_DOWNLOADS=3   # R21：pypi.nvidia.com 下載會逾時
EXP="${1:?要給實驗名}"; shift
[ "$#" -ge 1 ] || { echo "要給至少一個片段"; exit 2; }
CLIPS=("$@")
V=/vault/bibproject
STAMP=$(date +%Y%m%d_%H%M%S)
OUT=$V/out/${STAMP}_${EXP}; mkdir -p "$OUT"
exec > >(tee -a "$OUT/cloud_log.txt") 2>&1
t0=$(date +%s); STATUS=failed
P=/workspace/proj

sync_done() {   # 把跑完的段（有 DONE.txt）複製到 /vault；raw.jsonl 另存壓縮檔（之後下載回本機比較小）
  local d="$P/30_實驗/$EXP/out"
  [ -d "$d" ] || return 0
  for cd in "$d"/*/*/; do
    [ -f "$cd/DONE.txt" ] || continue
    local rel="${cd#"$d"/}"; local dst="$OUT/out/$rel"
    [ -f "$dst/DONE.txt" ] && continue
    mkdir -p "$dst"; cp -r "$cd". "$dst/"
    [ -f "$dst/raw.jsonl" ] && gzip -kf "$dst/raw.jsonl"
  done
  cp -f "$d"/*/run_info.json "$d"/*/log.txt "$OUT/" 2>/dev/null || true
}
finish() {
  local code=$?
  sync_done || true
  cp -f "$P/30_實驗/holdout_曝光紀錄.md" "$OUT/" 2>/dev/null || true
  echo "{\"exp\":\"$EXP\",\"clips\":${#CLIPS[@]},\"install_s\":${INSTALL_S:-null},\"run_s\":${RUN_S:-null},\"total_s\":$(( $(date +%s) - t0 )),\"exit_code\":$code}" > "$OUT/timing.json"
  echo "$STATUS (exit $code)" > "$OUT/STATUS"
  echo "== 結束：$STATUS（exit $code），結果在 $OUT"
}
trap finish EXIT

echo "== 開始 $STAMP 實驗 $EXP，${#CLIPS[@]} 段"; nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv

# 1. Python 3.11 環境（uv 固定版本；有鎖定檔就用鎖定檔）
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/0.13.10/install.sh | sh
rm -rf "$P" && mkdir -p "$P" && cd "$P"
uv venv -q -p 3.11 .venv && . .venv/bin/activate
REQ=$V/requirements_linux_cu128.txt; [ -f $V/requirements_lock_cu128.txt ] && REQ=$V/requirements_lock_cu128.txt
uv pip install -q -r "$REQ" --extra-index-url https://download.pytorch.org/whl/cu128 --index-strategy unsafe-best-match
# OCR 上 GPU：拿掉 rapidocr 帶進來的 CPU 版 onnxruntime，換成 GPU 版（CUDA 12；借用 torch 附的 CUDA／cuDNN）
uv pip uninstall -q onnxruntime || true
uv pip install -q --reinstall onnxruntime-gpu==1.26.0
uv pip freeze > "$OUT/pip_freeze.txt"
INSTALL_S=$(( $(date +%s) - t0 )); echo "== 環境安裝 $INSTALL_S 秒"
python -c "import torch;print('torch',torch.__version__,'cuda',torch.version.cuda,torch.cuda.get_device_name(0));import onnxruntime as o;print('onnxruntime',o.__version__,o.get_available_providers())"

# 2. 程式碼＋片段
tar -xzf $V/code.tar.gz
BIB_GIT_COMMIT=$(cat $V/code_commit.txt 2>/dev/null || echo unknown); export BIB_GIT_COMMIT
mkdir -p 20_測試基準/clips
for c in "${CLIPS[@]}"; do cp "$V/clips/$c.mp4" 20_測試基準/clips/; done

# 3. 跑（同一個行程跑全部段 → OCR 引擎只暖機一次）；背景每 30 秒把跑完的段存到 /vault
( while sleep 30; do sync_done || true; done ) & SYNC=$!
t2=$(date +%s)
EXTRA=(--novideo --ocr-gpu); [ "${HOLDOUT:-0}" = 1 ] && EXTRA+=(--holdout)
python 30_實驗/run_experiment.py "$EXP" GLOBAL_v3_1 "${CLIPS[@]}" "${EXTRA[@]}"
kill $SYNC 2>/dev/null || true
RUN_S=$(( $(date +%s) - t2 )); echo "== 辨識 $RUN_S 秒（${#CLIPS[@]} 段）"
STATUS=ok
