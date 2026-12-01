r"""R20：找出「錄影中途移動機位」的檔案裡，移動發生在第幾秒（每 0.5 秒和前後機位的參考格做背景相位相關）。
用法：python 30_實驗/R20_烤雞馬素材/r20_move_point.py → 時鐘/移機時間.json"""
import json, os
import cv2, numpy as np
HERE = os.path.dirname(os.path.abspath(__file__))
import importlib.util
spec = importlib.util.spec_from_file_location('d', os.path.join(HERE, 'r20_drift.py')); d = importlib.util.module_from_spec(spec); spec.loader.exec_module(d)
CASES = {'M0471_P1_20261025_064928.mp4': ('M0471_P1_20261025_065428.mp4', 0.5),
         'M0471_P2_20261025_080131.mp4': ('M0471_P2_20261025_080631.mp4', 0.5),
         'M0471_SV_20261025_081059.mp4': ('M0471_SV_20261025_081559.mp4', 0.5)}
res = {}
for f, (after, frac) in CASES.items():
    ref = d.prep(d.grab(os.path.join(d.RAW, after), frac))
    cap = cv2.VideoCapture(os.path.join(d.RAW, f)); fps = cap.get(cv2.CAP_PROP_FPS); n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    ser = []
    for i in range(0, n, int(fps / 2)):
        cap.set(cv2.CAP_PROP_POS_FRAMES, i); ok, img = cap.read()
        if not ok: break
        (dx, dy), r = cv2.phaseCorrelate(ref, d.prep(img)); ser.append((round(i / fps, 2), round(float(np.hypot(dx, dy)), 1), round(r, 3)))
    # 移動完成＝之後全部和「之後機位」一致（位移 < 3 像素）的最早時間
    ok_after = [t for k, (t, m, r) in enumerate(ser) if all(mm < 3 for _, mm, _ in ser[k:])]
    settle = ok_after[0] if ok_after else None
    last_before = max([t for t, m, r in ser if settle is None or t < settle and m >= 3] or [None])
    res[f] = dict(settled_at_s=settle, unstable_from_s=None, series=ser)
    # 移動開始：從頭算位移維持穩定（和第一格差 < 3 像素）到哪裡
    first = ser[0][1]; start = next((t for t, m, r in ser if abs(m - first) >= 3), None)
    res[f]['unstable_from_s'] = start
    print(f, '移動開始約', start, '秒；穩定於', settle, '秒')
json.dump(res, open(os.path.join(HERE, '時鐘', '移機時間.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
