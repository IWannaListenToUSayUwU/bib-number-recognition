r"""R19 步驟 1：疊字時間是不是槍聲時間？（不用 GPU，純 Python）
資料：轉角 A、B（舊 gt，sure 的出現區間取中點）、C、D（過線答案 v1_1 的 sure 過線時間）——都是人工標註，不是系統輸出；
      官方完賽名單（號碼＋槍聲完賽時間，只用來驗證時鐘，不當融合輸入）。
想法：同一人 轉角→終點 的行進時間 travel = 官方完賽時間 − 疊字時間(轉角過線)。
  若疊字＝槍聲時間，travel 只含「跑完最後一段距離」的時間 → 大致和這個人的平均配速成正比：travel ≈ k × 完賽時間，截距 ≈ 0。
  若疊字和槍聲時間差一個常數 c，回歸 travel = k × T + c 的截距會是 c。
  （注意：T 的範圍只有 3:28～3:54，截距是外插，信賴區間會寬；這只是旁證。常數偏移本來就會被融合的行進時間模型吸收。）
用法：python 30_實驗/R19_兩機位接力/r19_clock_gun.py
輸出：時鐘/槍聲驗證.json（只有彙總）；逐筆對照寫在 官方對照/轉角行進時間_逐筆.csv（不上傳，.gitignore）"""
import csv, json, os, random
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..'))


def data_root():
    p = HERE
    for _ in range(8):
        if os.path.isdir(os.path.join(p, '30_實驗', 'R13_新機位讀號碼', '官方成績')): return p
        p = os.path.dirname(p)
    raise SystemExit('找不到官方成績（只在主工作目錄）')


OFF = os.path.join(data_root(), '30_實驗', 'R13_新機位讀號碼', '官方成績', '官方完賽名單_全馬.json')
MAN = json.load(open(os.path.join(REPO, '20_測試基準', 'MANIFEST.json'), encoding='utf-8'))


def sec(s):
    h, m, x = map(int, s.split(':')); return h * 3600 + m * 60 + x


def main():
    ck = json.load(open(os.path.join(HERE, '時鐘', '疊字時間.json'), encoding='utf-8'))
    C = ck['C']
    off = {r['bib']: sec(r['time']) for r in json.load(open(OFF, encoding='utf-8'))['rows']}
    pts = []
    for clip in ['tpe_A_300', 'tpe_B_1200']:
        g = json.load(open(os.path.join(REPO, '20_測試基準', 'gt', clip + '.json'), encoding='utf-8'))
        for e in g['sure']:
            pts.append((clip, e['bib'], MAN['clips'][clip]['start_s'] + (e['t0'] + e['t1']) / 2, 'appear_mid'))
    for clip in ['tpe_C_600', 'tpe_D_1800']:
        g = json.load(open(os.path.join(REPO, '20_測試基準', 'gt_crossing', clip + '.v1_1.json'), encoding='utf-8'))
        for e in g['events']:
            if e.get('status') == 'sure' and e.get('bib'):
                pts.append((clip, e['bib'], MAN['clips'][clip]['start_s'] + e['t'], 'cross'))
    rows = []
    for clip, bib, tv, kind in pts:
        if bib not in off: continue
        ov = C + tv; T = off[bib]
        rows.append(dict(clip=clip, kind=kind, bib=bib, corner_video_s=round(tv, 3), overlay=round(ov, 2), finish=T, travel=round(T - ov, 2)))
    os.makedirs(os.path.join(HERE, '官方對照'), exist_ok=True)
    with open(os.path.join(HERE, '官方對照', '轉角行進時間_逐筆.csv'), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

    tr = np.array([r['travel'] for r in rows]); med = np.median(tr)
    keep = [r for r in rows if abs(r['travel'] - med) <= 30]          # 排除走路、標錯（事前寫死 ±30 秒）
    per = {}
    for clip in ['tpe_A_300', 'tpe_B_1200', 'tpe_C_600', 'tpe_D_1800']:
        t = np.array([r['travel'] for r in keep if r['clip'] == clip]); T = np.array([r['finish'] for r in keep if r['clip'] == clip])
        mad = float(np.median(np.abs(t - np.median(t))))
        per[clip] = dict(n=len(t), travel_median=round(float(np.median(t)), 1), travel_MAD=round(mad, 1),
                         finish_median_s=int(np.median(T)), ratio_travel_over_finish=round(float(np.median(t / T)) * 1000, 3))
    X = np.array([r['finish'] for r in keep], float); Y = np.array([r['travel'] for r in keep], float)

    def fit(x, y):
        k, c = np.polyfit(x, y, 1); return k, c
    k, c = fit(X, Y)
    random.seed(0); bs = []
    idx = list(range(len(X)))
    for _ in range(2000):
        s = [random.choice(idx) for _ in idx]; bs.append(fit(X[s], Y[s])[1])
    lo, hi = np.percentile(bs, [2.5, 97.5])
    kp = float(np.median(Y / X))                                         # 純比例模型（截距 0）
    resid_p = Y - kp * X
    res = dict(C=C, n_total=len(rows), n_kept=len(keep), outlier_rule='|travel − 中位數| ≤ 30 秒', per_clip=per,
               linear=dict(k_per_1000s=round(k * 1000, 3), intercept_c=round(float(c), 1), intercept_95CI=[round(float(lo), 1), round(float(hi), 1)]),
               proportional=dict(k_per_1000s=round(kp * 1000, 3), resid_median=round(float(np.median(resid_p)), 2),
                                 implied_distance_m_at_avg_pace=round(kp * 42195, 0)),
               note='截距＝疊字時間和槍聲時間的常數差（若有）。逐筆對照只留本機（官方對照/）。')
    json.dump(res, open(os.path.join(HERE, '時鐘', '槍聲驗證.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(res, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
