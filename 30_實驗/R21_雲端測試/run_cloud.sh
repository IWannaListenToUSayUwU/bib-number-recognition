#!/usr/bin/env bash
# R21 雲端測試：在 GPUtw 執行個體（Ubuntu 22.04＋CUDA 12 範本）上跑 GLOBAL_v3_1 一個片段。
# 輸入都在 /vault/bibproject/（code.tar.gz、requirements_linux_cu128.txt、clips/<片段>.mp4），
# 輸出寫回 /vault/bibproject/out/<執行時間>/（/workspace 關機就清空）。
# 用法：bash /vault/bibproject/run_cloud.sh tpe_D_1800
set -euo pipefail
export UV_HTTP_TIMEOUT=600 UV_CONCURRENT_DOWNLOADS=3   # R21 第一次：pypi.nvidia.com 下載逾時
CLIP="${1:-tpe_D_1800}"
V=/vault/bibproject
STAMP=$(date +%Y%m%d_%H%M%S)
OUT=$V/out/$STAMP; mkdir -p "$OUT"
exec > >(tee -a "$OUT/cloud_log.txt") 2>&1
t0=$(date +%s)
echo "== 開始 $STAMP 片段 $CLIP"; nvidia-smi --query-gpu=name,driver_version,memory.total --format=csv

# 1. Python 3.11 環境（numpy 2.4 需要 3.11；用 uv 安裝，快）
export PATH="$HOME/.local/bin:$PATH"
command -v uv >/dev/null || curl -LsSf https://astral.sh/uv/install.sh | sh
cd /workspace && rm -rf proj && mkdir proj && cd proj
uv venv -q -p 3.11 .venv && . .venv/bin/activate
uv pip install -q -r $V/requirements_linux_cu128.txt --extra-index-url https://download.pytorch.org/whl/cu128 --index-strategy unsafe-best-match
# OCR 上 GPU：拿掉 rapidocr 帶進來的 CPU 版 onnxruntime，換成 GPU 版（CUDA 12；借用 torch 附的 CUDA／cuDNN）
uv pip uninstall -q onnxruntime || true
uv pip install -q --reinstall onnxruntime-gpu==1.26.0
t1=$(date +%s); echo "== 環境安裝 $((t1 - t0)) 秒"
python -c "import torch;print('torch',torch.__version__,'cuda',torch.version.cuda,torch.cuda.get_device_name(0));import onnxruntime as o;print('onnxruntime',o.__version__,o.get_available_providers())"

# 2. 程式碼＋片段
tar -xzf $V/code.tar.gz
mkdir -p 20_測試基準/clips && cp $V/clips/$CLIP.mp4 20_測試基準/clips/
sha256sum 20_測試基準/clips/$CLIP.mp4

# 3. 跑（和本機相同的正式流程；不輸出標註影片）
t2=$(date +%s)
python 30_實驗/run_experiment.py R21_雲端測試 GLOBAL_v3_1 $CLIP --novideo --ocr-gpu
t3=$(date +%s); echo "== 辨識 $((t3 - t2)) 秒（片段 60 秒）"

# 4. 結果存回 /vault
cp -r 30_實驗/R21_雲端測試/out "$OUT/"
uv pip freeze > "$OUT/pip_freeze.txt"
echo "{\"clip\":\"$CLIP\",\"install_s\":$((t1 - t0)),\"run_s\":$((t3 - t2)),\"total_s\":$(( $(date +%s) - t0 ))}" > "$OUT/timing.json"
echo "== 完成，結果在 $OUT"; touch "$OUT/DONE"
