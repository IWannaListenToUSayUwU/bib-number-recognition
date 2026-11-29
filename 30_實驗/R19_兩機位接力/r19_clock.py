r"""R19 步驟 1：轉角影片右上角疊字時間的驗證（不用 GPU；OCR 用 CPU 的 RapidOCR，只讀小塊疊字）。
做法：
  1. 逐格解碼轉角原片（30 格／秒），裁疊字時間的「秒數個位」區域，二值化（白字）後和前一格比 → 變化大的格＝秒數跳動（tick）。
  2. 相鄰 tick 之間是同一個顯示值；每段取中間那格裁整個疊字 OCR，解析成 H:MM:SS。
  3. 驗證：每段長度是否 30 格（每秒加 1）、顯示值是否每段 +1、顯示值對 tick 時間做線性回歸（斜率是否 1、殘差多大）、有沒有跳號（剪接）。
  4. 輸出「轉角影片秒數 → 疊字時間」公式：疊字(t) = C + t，C 由各 tick 推得（tick 在 f/30 秒時顯示變成 S → C ∈ [S − f/30 − 1/30, S − f/30]）。
終點機位沿用 R12：槍聲時間 = 10324.067 + 終點影片秒數（R12 時鐘對照.json，R13 自動讀時鐘誤差 0.18 秒）。
必須用 bibread 環境的 python：
  %USERPROFILE%\anaconda3\envs\bibread\python.exe 30_實驗/R19_兩機位接力/r19_clock.py
輸出：本資料夾 時鐘/疊字時間.json（彙總）、時鐘/ticks.csv（每個 tick 的格號與 OCR 值）"""
import csv, json, math, os, re, sys
from collections import Counter
import cv2
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))


def data_root():
    """原始影片只在主工作目錄（worktree 沒有 00_原始素材）→ 往上找。"""
    p = HERE
    for _ in range(8):
        if os.path.isdir(os.path.join(p, '00_原始素材')): return p
        p = os.path.dirname(p)
    raise SystemExit('找不到 00_原始素材')


ROOT = data_root()
SRC = os.path.join(ROOT, '00_原始素材', '【4k】2022年台北馬拉松 全馬終點前最後轉角 四小時以內完賽跑友 [54_38-1_32_11].mp4')
OUT = os.path.join(HERE, '時鐘'); os.makedirs(OUT, exist_ok=True)
FPS = 30.0
BOX = (40, 90, 1755, 1895)          # 整個疊字（y0, y1, x0, x1），1920×1012 畫面
DIGIT = (44, 84, 1858, 1886)        # 秒數個位
WHITE = 190                          # 白字門檻
TICK_MIN = 25                        # 個位區二值化後翻轉的像素數 ≥ 此值才算 tick
FINISH_OFFSET = 10324.067            # 終點：槍聲時間 = 此值 + 終點影片秒數（R12）
CORNER_PRIOR = 3 * 3600 + 22 * 60 + 40   # 事前量測：轉角 0 秒 ≈ 3:22:40


def parse(texts):
    s = re.sub(r'[^0-9]', '', ''.join(texts))
    if len(s) == 5:
        h, m, x = int(s[0]), int(s[1:3]), int(s[3:5])
        if m < 60 and x < 60: return h * 3600 + m * 60 + x
    return None


def hms(x):
    x = float(x); h = int(x // 3600); m = int(x % 3600 // 60); return f'{h}:{m:02d}:{x - h * 3600 - m * 60:05.2f}'


def pass1():
    cap = cv2.VideoCapture(SRC); prev = None; flips = []; fi = -1
    crops = {}   # 每 5 格存一張整個疊字（之後挑段中間的來 OCR）
    while True:
        ok, f = cap.read()
        if not ok: break
        fi += 1
        y0, y1, x0, x1 = DIGIT
        m = cv2.cvtColor(f[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY) > WHITE
        flips.append(0 if prev is None else int(np.count_nonzero(m ^ prev))); prev = m
        if fi % 5 == 0:
            a, b, c, d = BOX; crops[fi] = f[a:b, c:d].copy()
        if fi % 6000 == 0: print(f'  解碼 {fi} 格（{fi / FPS:.0f} 秒）', flush=True)
    return np.array(flips), crops, fi + 1


def analyze(rows, nframes):
    """乾淨的 tick＝前一段和本段都讀到、且顯示值剛好 +1（排除背景雜訊把同一秒切成兩段、OCR 把冒號讀成數字的段）。
    tick 在第 f 格第一次顯示 S → 真正的跳秒在 ((f−1)/30, f/30] → C ∈ [S − f/30, S − (f−1)/30)。用每個 tick 的區間中點做線性回歸，看漂移。"""
    inner = rows[1:-1]
    lens = Counter(r['n'] for r in inner)
    parsed = [r for r in rows if r['S'] is not None]
    steps = Counter(); clean = []
    for r0, r1 in zip(rows, rows[1:]):
        if r0['S'] is not None and r1['S'] is not None:
            steps[r1['S'] - r0['S']] += 1
            if r1['S'] - r0['S'] == 1: clean.append(r1)
    t = np.array([r['start_f'] / FPS for r in clean]); cl = np.array([r['S'] - r['start_f'] / FPS for r in clean])
    mid = cl + 0.5 / FPS
    b, a = np.polyfit(t, mid, 1)                         # mid ≈ a + b·t（b＝每秒漂移）
    resid = mid - (a + b * t)
    phase = Counter(int(round((x - math.floor(x)) * FPS)) for x in cl)
    by250 = {}
    for ti, x in zip(t, cl): by250.setdefault(int(ti // 250 * 250), Counter())[int(round((x - math.floor(x)) * FPS))] += 1
    C = float(a + b * 1200)                              # 代表值：取影片中段（R19 視窗都在 765–1885 秒）
    unparsed = Counter()
    for r in rows:
        if r['S'] is None: unparsed['冒號讀成數字（6 碼）' if len(re.sub(r'[^0-9]', '', r['ocr'])) == 6 else '其他'] += 1
    return dict(
        source=os.path.basename(SRC), frames=nframes, duration_s=nframes / FPS,
        segments=len(rows), inner_segment_lengths=dict(sorted(lens.items())),
        short_segments_note='不是 30 格的段＝背景雜訊把同一秒切成兩段（前後兩段 OCR 值相同），不是疊字本身跳號',
        ocr_parsed=len(parsed), ocr_unparsed=dict(unparsed), display_steps=dict(sorted(steps.items())),
        clean_ticks=len(clean), tick_phase_frames=dict(sorted(phase.items())),
        tick_phase_by_250s={k: dict(v) for k, v in sorted(by250.items())},
        drift=dict(C_at_t0=round(float(a), 4), slope_minus_1=float(b), drift_over_video_s=round(float(b) * nframes / FPS, 4),
                   resid_abs_max=round(float(np.abs(resid).max()), 4)),
        C=round(C, 4), C_hms=hms(C), C_note='疊字(t) ≈ C + t；整支影片內誤差 ≤ 1 格（0.033 秒，漂移見 drift）',
        prior_C=CORNER_PRIOR,
        formula=f'疊字時間(t) = {C:.3f} + t（t＝轉角原片秒數）',
        finish_formula=f'槍聲時間 = {FINISH_OFFSET} + 終點原片秒數（R12）',
        corner_minus_finish_video=f'同一時刻：轉角秒數 = 終點秒數 − {C - FINISH_OFFSET:.3f}（若疊字＝槍聲時間）')


def from_csv():
    rows = list(csv.DictReader(open(os.path.join(OUT, 'ticks.csv'), encoding='utf-8-sig')))
    for r in rows:
        r['S'] = int(r['S']) if r['S'] else None
        for k in ('seg', 'start_f', 'end_f', 'n'): r[k] = int(r[k])
    return rows, rows[-1]['end_f']


def main():
    if '--from-csv' in sys.argv:
        rows, nframes = from_csv()
        res = analyze(rows, nframes)
        json.dump(res, open(os.path.join(OUT, '疊字時間.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print(json.dumps(res, ensure_ascii=False, indent=1)); return
    from rapidocr_onnxruntime import RapidOCR
    nt = int(os.environ.get('BIB_OCR_THREADS', '4'))
    ocr = RapidOCR(det_intra_op_num_threads=nt, rec_intra_op_num_threads=nt, cls_intra_op_num_threads=nt)
    flips, crops, nframes = pass1()
    print(f'共 {nframes} 格；翻轉像素分布：中位數 {np.median(flips):.0f}、99% {np.percentile(flips, 99):.0f}')
    ticks = [i for i in range(1, nframes) if flips[i] >= TICK_MIN and flips[i] >= flips[i - 1] and (i + 1 >= nframes or flips[i] >= flips[i + 1])]
    # 合併相鄰（同一次跳動拆成兩格）
    merged = []
    for t in ticks:
        if merged and t - merged[-1] <= 3: continue
        merged.append(t)
    ticks = merged
    bounds = [0] + ticks + [nframes]
    rows = []
    for k in range(len(bounds) - 1):
        a, b = bounds[k], bounds[k + 1]
        mid = (a + b) // 2; mid -= mid % 5
        if mid < a: mid += 5
        img = crops.get(mid)
        S = None; txt = ''
        if img is not None:
            out, _ = ocr(cv2.resize(img, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC), use_cls=False)
            txt = ''.join(x[1] for x in (out or [])); S = parse([txt])
        rows.append(dict(seg=k, start_f=a, end_f=b, n=b - a, ocr=txt, S=S))
    with open(os.path.join(OUT, 'ticks.csv'), 'w', newline='', encoding='utf-8-sig') as fo:
        w = csv.DictWriter(fo, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

    res = analyze(rows, nframes)
    json.dump(res, open(os.path.join(OUT, '疊字時間.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
