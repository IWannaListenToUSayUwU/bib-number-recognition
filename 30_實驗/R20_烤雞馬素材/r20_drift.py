r"""R20：每個機位每個 5 分鐘檔的機位是否固定（背景相位相關，同 R19 r19_drift.py 的做法）。
每檔取 3 格（10%、50%、90%），和該機位的參考格（指定檔的中間格）比對上半部背景（天空、樹、電線桿，避開跑者）。
dx、dy＞0 ＝畫面內容往右、往下移。輸出 時鐘/機位漂移.json，每機位一張縮圖拼貼 時鐘/機位_<機位>.jpg（目視確認）。
用法：python 30_實驗/R20_烤雞馬素材/r20_drift.py"""
import json, os
import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def data_root():
    p = HERE
    for _ in range(8):
        if os.path.isdir(os.path.join(p, '00_原始素材')): return p
        p = os.path.dirname(p)
    raise SystemExit('找不到 00_原始素材')


RAW = os.path.join(data_root(), '00_原始素材', 'Raw')
OUT = os.path.join(HERE, '時鐘'); os.makedirs(OUT, exist_ok=True)
REF = {'P1': 'M0471_P1_20261025_072428.mp4', 'P2': 'M0471_P2_20261025_073631.mp4', 'SV': 'M0471_SV_20261025_084058.mp4'}
REGION = (20, 300, 0, 1280)    # y0, y1, x0, x1：上半部背景


def grab(path, frac):
    cap = cv2.VideoCapture(path); n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(n * frac)); ok, f = cap.read(); return f if ok else None


def prep(f):
    y0, y1, x0, x1 = REGION
    g = cv2.cvtColor(f[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY).astype(np.float32)
    return g * cv2.createHanningWindow(g.shape[::-1], cv2.CV_32F)


def main():
    res = {}
    for cam, ref in REF.items():
        r = prep(grab(os.path.join(RAW, ref), 0.5))
        files = sorted(f for f in os.listdir(RAW) if f'_{cam}_' in f and f.endswith('.mp4'))
        thumbs = []; per = {}
        for f in files:
            xs = []
            for frac in (0.1, 0.5, 0.9):
                img = grab(os.path.join(RAW, f), frac)
                if img is None: continue
                (dx, dy), resp = cv2.phaseCorrelate(r, prep(img))
                xs.append([round(dx, 1), round(dy, 1), round(resp, 3)])
                if frac == 0.5: thumbs.append(cv2.putText(cv2.resize(img, (320, 180)), f[10:-4], (5, 15), 0, 0.45, (0, 255, 255), 1))
            mag = max(np.hypot(a, b) for a, b, _ in xs)
            per[f] = dict(samples=xs, mag_max=round(float(mag), 1), min_resp=min(c for _, _, c in xs))
        res[cam] = dict(ref=ref, files=per)
        while len(thumbs) % 6: thumbs.append(np.zeros_like(thumbs[0]))
        grid = np.vstack([np.hstack(thumbs[i:i + 6]) for i in range(0, len(thumbs), 6)])
        cv2.imencode('.jpg', grid, [cv2.IMWRITE_JPEG_QUALITY, 80])[1].tofile(os.path.join(OUT, f'機位_{cam}.jpg'))   # imwrite 不支援中文路徑
        print(cam, {f[10:-4]: v['mag_max'] for f, v in per.items()}, flush=True)
    json.dump(dict(region=REGION, note='相對參考格的背景位移（像素，1280×720）；min_resp 低（＜0.1）代表畫面差很多（換角度或被擋），位移值不可信', cams=res),
              open(os.path.join(OUT, '機位漂移.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
