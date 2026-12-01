r"""R20：終點機位（SV）畫面上的比賽時鐘（「半馬組 HH:MM:SS」）→ 驗證檔名時間是否準、算「檔案秒數 → 時鐘時間」。
每個 SV 檔取幾格（預設每 30 秒一格），裁時鐘區域 OCR，解析成秒數；
時鐘輪流顯示各組的槍聲時間（標籤：健走組／樂活組 06:50、挑戰組 06:40、半馬組 06:33，樂活報名網）→ 時鐘時間 = 該組鳴槍 + 顯示值。
差值 offset = 時鐘時間 − (檔名開始時間 + 檔案秒數)：每個檔應該是常數（攝影機時鐘誤差）。
必須用 bibread 環境：%USERPROFILE%\anaconda3\envs\bibread\python.exe 30_實驗/R20_烤雞馬素材/r20_clock_sv.py
輸出：時鐘/SV時鐘.csv（每格）、時鐘/SV時鐘.json（每檔彙總）"""
import csv, json, os, re, statistics as st, sys
import cv2

HERE = os.path.dirname(os.path.abspath(__file__))


def data_root():
    p = HERE
    for _ in range(8):
        if os.path.isdir(os.path.join(p, '00_原始素材')): return p
        p = os.path.dirname(p)
    raise SystemExit('找不到 00_原始素材')


RAW = os.path.join(data_root(), '00_原始素材', 'Raw')
OUT = os.path.join(HERE, '時鐘'); os.makedirs(OUT, exist_ok=True)
ROI_A = (325, 380, 1030, 1280)      # y0, y1, x0, x1（1280×720）：SV_a 機位（08:12:37 以前），時鐘在畫面右緣
ROI_B = (322, 372, 1020, 1250)      # SV_b 機位（08:12:41 以後），「半馬組 02:10:27」
SV_B_FROM = 8 * 3600 + 10 * 60 + 59 + 102.2   # r20_move_point.py：SV 081059 檔第 102.2 秒移機完成
# 時鐘顯示的組別 → 該組鳴槍時刻（樂活報名網）：前段顯示健走／樂活組、再來挑戰組、之後半馬組
GUNS = [('半馬', 6 * 3600 + 33 * 60), ('馬組', 6 * 3600 + 33 * 60), ('挑', 6 * 3600 + 40 * 60), ('戰', 6 * 3600 + 40 * 60),
        ('樂活', 6 * 3600 + 50 * 60), ('健走', 6 * 3600 + 50 * 60)]
STEP = float(sys.argv[1]) if len(sys.argv) > 1 else 30.0


def fname_t0(f):
    m = re.search(r'_(\d{8})_(\d{2})(\d{2})(\d{2})\.mp4$', f)
    return int(m.group(2)) * 3600 + int(m.group(3)) * 60 + int(m.group(4))


def parse(txt):
    ms = re.findall(r'(\d{2})[:：.](\d{2})[:：.](\d{2})', txt)
    if not ms: return None
    h, mi, s = map(int, ms[-1])
    if mi >= 60 or s >= 60: return None
    return h * 3600 + mi * 60 + s


def main():
    from rapidocr_onnxruntime import RapidOCR
    ocr = RapidOCR()
    files = sorted(f for f in os.listdir(RAW) if '_SV_' in f and f.endswith('.mp4'))
    rows = []
    for f in files:
        cap = cv2.VideoCapture(os.path.join(RAW, f)); n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); fps = cap.get(cv2.CAP_PROP_FPS)
        t = 1.0
        while t < n / fps - 0.5:
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(t * fps)); ok, img = cap.read()
            if not ok: break
            y0, y1, x0, x1 = ROI_B if fname_t0(f) + t >= SV_B_FROM else ROI_A
            out, _ = ocr(cv2.resize(img[y0:y1, x0:x1], None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC), use_cls=False)
            txt = ''.join(x[1] for x in (out or []))
            v = parse(txt); gun = next((g for k, g in GUNS if k in txt.replace('组', '組')), None)
            off = None if v is None or gun is None else round(gun + v - (fname_t0(f) + t), 3)
            rows.append(dict(file=f, t=round(t, 3), ocr=txt, clock_s=v, gun_s=gun, offset=off))
            t += STEP
        print(f, [r['offset'] for r in rows if r['file'] == f], flush=True)
    with open(os.path.join(OUT, 'SV時鐘.csv'), 'w', newline='', encoding='utf-8-sig') as fo:
        w = csv.DictWriter(fo, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    summ = {}
    for f in files:
        offs = [r['offset'] for r in rows if r['file'] == f and r['offset'] is not None]
        summ[f] = dict(n=len([r for r in rows if r['file'] == f]), n_read=len(offs),
                       offset_median=st.median(offs) if offs else None,
                       offset_range=[min(offs), max(offs)] if offs else None)
    allo = [r['offset'] for r in rows if r['offset'] is not None]
    res = dict(roi_a=ROI_A, roi_b=ROI_B, guns={k: g for k, g in GUNS}, step_s=STEP,
               note='offset＝(時鐘上組別的鳴槍時刻＋時鐘顯示值) − (檔名開始時間＋檔案秒數)。時鐘只顯示到秒、取樣格不對齊跳秒 → 單格誤差 0～1 秒（中位數約 −0.5 秒代表檔名準）',
               offset_all_median=st.median(allo), n_read=len(allo), n=len(rows), files=summ)
    json.dump(res, open(os.path.join(OUT, 'SV時鐘.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in res.items() if k != 'files'}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
