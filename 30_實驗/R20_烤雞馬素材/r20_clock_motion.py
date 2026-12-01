r"""R20：沒有時鐘的機位（P1、P2）怎麼對時 —— 地墊上的「動作量」對官方「每秒通過人數」做互相關。
做法（不用 GPU、不用辨識）：
  1. 每個片段每秒取 10 格，裁晶片地墊區域（灰階、縮小），和前一格相減的平均值＝動作量；用片段的 clock_at_t0 換成時鐘時間。
  2. 官方：該檢查點每位跑者的通過時間（樂活分段時間，時鐘時間）→ 每 0.5 秒的人數。
  3. 兩條時間序列（去掉慢變化後）做互相關，找讓兩者最一致的時間差 lag（官方時間 ≈ 攝影機時間 − lag）。
  SV 已用計時看板驗證（差 0～1 秒），用來檢查這個方法本身的誤差。
用法：python 30_實驗/R20_烤雞馬素材/r20_clock_motion.py P1|P2|SV   → 時鐘/動作量_<機位>.npz、時鐘/動作對時.json"""
import csv, json, os, sys
import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import r20_make_clips as mk

# 地墊區域（x0, y0, x1, y1，1280×720），每個機位層一個；跑者經過地墊時這裡的畫面會變
MAT = {'kaoji_P1a': (580, 405, 945, 497), 'kaoji_P1': (615, 425, 985, 520),
       'kaoji_P2': (190, 585, 680, 690), 'kaoji_P2m': (40, 520, 500, 612), 'kaoji_P2b': (100, 550, 560, 645),
       'kaoji_SV_a': (120, 540, 960, 630), 'kaoji_SV_b': (100, 530, 930, 620)}
COL = {'P1': 'p5_5K', 'P2': 'p10_5K', 'SV': 'finish'}
BIN = 0.5


def motion(cam):
    segs = [s for s in json.load(open(mk.INFO, encoding='utf-8')) if s['cam'] == cam and s['camera'] in MAT]
    ts, ms = [], []
    for s in segs:
        cap = cv2.VideoCapture(os.path.join(mk.CLIPS, s['clip'] + '.mp4')); fps = cap.get(cv2.CAP_PROP_FPS)
        x0, y0, x1, y1 = MAT[s['camera']]; prev = None; i = -1
        while True:
            ok = cap.grab(); i += 1
            if not ok: break
            if i % 3: continue
            ok, f = cap.retrieve()
            if not ok: break
            g = cv2.resize(cv2.cvtColor(f[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY), None, fx=0.25, fy=0.25).astype(np.float32)
            if prev is not None: ts.append(s['clock_at_t0'] + i / fps); ms.append(float(np.abs(g - prev).mean()))
            prev = g
        print(s['clip'], len(ts), flush=True)
    np.savez(os.path.join(HERE, '時鐘', f'動作量_{cam}.npz'), t=np.array(ts), m=np.array(ms))


def hms(x):
    h, m, s = x.split(':'); return int(h) * 3600 + int(m) * 60 + float(s)


def analyze(cam):
    z = np.load(os.path.join(HERE, '時鐘', f'動作量_{cam}.npz')); t, m = z['t'], z['m']
    off = [hms(r[COL[cam]]) for r in csv.DictReader(open(os.path.join(HERE, '官方成績', '分段時間.csv'), encoding='utf-8-sig')) if r.get(COL[cam])]
    a, b = t.min(), t.max(); edges = np.arange(a, b + BIN, BIN)
    cm = np.histogram(t, edges, weights=m)[0] / np.maximum(np.histogram(t, edges)[0], 1)
    best = None; curve = {}
    for k in range(-120, 121):            # lag −60…+60 秒（每 0.5 秒）
        lag = k * BIN
        co = np.histogram(np.array(off) + lag, edges)[0].astype(float)
        x = cm - np.convolve(cm, np.ones(61) / 61, 'same'); y = co - np.convolve(co, np.ones(61) / 61, 'same')
        r = float(np.corrcoef(x, y)[0, 1]); curve[lag] = round(r, 4)
        if best is None or r > best[1]: best = (lag, r)
    srt = sorted(curve.values(), reverse=True)
    res = dict(cam=cam, n_official=len(off), lag_s=best[0], r=round(best[1], 4), second_best_r=srt[1] if len(srt) > 1 else None,
               note='lag＝攝影機時鐘（檔名時間＋校正）比官方通過時間晚多少秒（官方＋lag 和動作量最一致）；解析度 0.5 秒。'
                    '動作量在地墊中央附近，晶片天線位置和人身體的位置差一點 → 有約 0.5 秒的系統差',
               curve={k: v for k, v in curve.items() if abs(k) <= 10})
    p = os.path.join(HERE, '時鐘', '動作對時.json')
    allr = json.load(open(p, encoding='utf-8')) if os.path.exists(p) else {}
    allr[cam] = res; json.dump(allr, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != 'curve'}, ensure_ascii=False))


if __name__ == '__main__':
    cam = sys.argv[1]
    if '--analyze' not in sys.argv: motion(cam)
    analyze(cam) if os.path.exists(os.path.join(HERE, '官方成績', '分段時間.csv')) else print('還沒有 分段時間.csv，只算了動作量')
