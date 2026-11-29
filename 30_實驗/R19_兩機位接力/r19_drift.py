r"""R19 步驟 1：轉角各視窗的機位漂移（只看畫面，不看任何分數；不用 GPU）。
參考格：轉角原片 1830 秒（D 段中間，計時線 tpe_corner_CD 就是在 C、D 上點的）。
每 5 秒取一格，背景區域（y 100–450、x 0–1700：建築、天空、路樹；避開跑者和右上角疊字）灰階縮半，
用相位相關（cv2.phaseCorrelate，Hanning 視窗）量相對參考格的位移 (dx, dy)，換回原尺寸像素。
判定（計畫 ④，事前寫死）：視窗內 |位移| 的 95 百分位 > 10 像素 → 該視窗要用背景配準平移計時線；否則沿用 tpe_corner_CD。
用法：python 30_實驗/R19_兩機位接力/r19_drift.py
輸出：時鐘/機位漂移.json"""
import json, os, sys
import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from r19_clock import SRC  # noqa: E402

REF_T = 1830.0
REGION = (100, 450, 0, 1700)
STEP = 5.0
WINDOWS = json.load(open(os.path.join(HERE, '時鐘', '切點.json'), encoding='utf-8'))['windows']


def grab(cap, t):
    cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0); ok, f = cap.read()
    if not ok: return None
    y0, y1, x0, x1 = REGION
    g = cv2.cvtColor(f[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    return np.float32(cv2.resize(g, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA))


def main():
    cap = cv2.VideoCapture(SRC)
    ref = grab(cap, REF_T); win = cv2.createHanningWindow(ref.shape[::-1], cv2.CV_32F)
    res = {}
    for name, w in WINDOWS.items():
        a, b = w['corner']
        sh = []
        t = a
        while t <= b:
            g = grab(cap, t)
            if g is not None:
                (dx, dy), resp = cv2.phaseCorrelate(ref, g, win)
                sh.append((round(t, 1), round(dx * 2, 1), round(dy * 2, 1), round(resp, 3)))
            t += STEP
        mag = np.array([np.hypot(x[1], x[2]) for x in sh]); dys = np.array([x[2] for x in sh]); dxs = np.array([x[1] for x in sh])
        p95 = float(np.percentile(mag, 95))
        res[name] = dict(corner=[a, b], samples=len(sh), dx_median=round(float(np.median(dxs)), 1), dy_median=round(float(np.median(dys)), 1),
                         mag_p95=round(p95, 1), mag_max=round(float(mag.max()), 1), low_response=int(sum(1 for x in sh if x[3] < 0.1)),
                         need_shift=bool(p95 > 10), series=sh)
        print(name, {k: v for k, v in res[name].items() if k != 'series'})
    json.dump(dict(ref_t=REF_T, region=REGION, step_s=STEP, rule='|位移| 95 百分位 > 10 像素 → 平移計時線', windows=res),
              open(os.path.join(HERE, '時鐘', '機位漂移.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
