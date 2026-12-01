r"""第二期評分：烤雞馬（race＝kaoji2026）片段的 events.csv 對官方晶片通過時間（規格.md 第 2 節「評分規格」）。只在本機跑（官方成績不上傳）。

規則（2026-12-01 寫死，跑基準之前）：
- 答案：樂活報名網各檢查點的晶片通過時間（30_實驗/R20_烤雞馬素材/官方成績/分段時間.csv；P1→5.5K、P2→10.5K、SV→終點）。
- 時間換算：系統過線時鐘時間＝片段 clock_at_t0＋t_cross − δ(機位層)。δ＝晶片地墊和我們畫的計時線之間的系統差，
  **只用 dev 片段估**（--fit-offset，配到同號碼、|差| ≤ 10 秒的中位數），存 30_實驗/R20_烤雞馬素材/時間偏移.json 後凍結；沒有估過時 δ＝0。
- 評分窗：只算片段頭尾各 EDGE＝5 秒以外的官方通過與系統事件（避開片段切頭切尾的冷啟動）。
- 配對：官方通過（號碼 b、時間 t）被「找到」＝有一個系統事件號碼＝b 且 |系統時間 − t| ≤ τ＝2.0 秒；一個事件只能配一次（依時間差由小到大）。
- 主要指標：找到率＝找到的官方通過 ÷ 評分窗內的官方通過；P1、P2、SV 分開報，再按組別（21K／11K／6K／4K）拆。
- 次要：輸出正確率＝配到的事件 ÷ 有號碼的事件；錯誤分 4 類：dup（同號碼已配過）、time（這個人有通過但時間差 > τ）、
  not_here（名單上有、但評分窗內沒通過這個檢查點）、not_in_roster（不在報名名單）；時間誤差（配到者 |差| 的中位數、P90、平均偏差）。
- 信賴區間：以片段為單位的 bootstrap（2000 次、seed 0），95%。比較兩個版本：--compare A B，同片段成對 bootstrap 找到率差。
用法：
  python 20_測試基準/score_kaoji.py <out/設定檔名 資料夾> [--role dev] [--fit-offset]
  python 20_測試基準/score_kaoji.py --compare <outA> <outB> [--role dev]"""
import csv, json, os, random, statistics as st, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(HERE)
R20 = os.path.join(ROOT, '30_實驗', 'R20_烤雞馬素材')
OFFICIAL = os.path.join(R20, '官方成績', '分段時間.csv')
OFFSETS = os.path.join(R20, '時間偏移.json')
BIBS = os.path.join(ROOT, '10_程式', 'config', 'race', 'kaoji2026_bibs.txt')
TAU, EDGE, FIT_WIN, NBOOT = 2.0, 5.0, 10.0, 2000
FAR, PART_MIN, USEFUL = 5.0, 2, 10   # 假過線的範圍（秒）、部分號碼至少幾碼、「有用」的候選數上限
COL = {'5.5K': 'p5_5K', '10.5K': 'p10_5K', 'finish': 'finish'}
CAT = {'21': '21K', '11': '11K', '6': '6K', '4': '4K'}
CAM = {'5.5K': 'P1', '10.5K': 'P2', 'finish': 'SV'}


def hms(x):
    h, m, s = x.split(':'); return int(h) * 3600 + int(m) * 60 + float(s)


def load_official():
    if not os.path.exists(OFFICIAL): sys.exit(f'找不到官方成績 {OFFICIAL}（只在本機，不在 git）')
    import hashlib   # 答案凍結（2026-12-01）：答案檔被改過就停，避免拿不同答案比較
    fz = json.load(open(os.path.join(R20, '答案凍結.json'), encoding='utf-8'))
    if hashlib.sha256(open(OFFICIAL, 'rb').read().replace(b'\r\n', b'\n')).hexdigest() != fz['sha256']:
        sys.exit('官方答案檔和凍結的指紋不同（答案被改過）→ 停止。見 30_實驗/R20_烤雞馬素材/答案凍結.json')
    out = {k: [] for k in COL}
    for r in csv.DictReader(open(OFFICIAL, encoding='utf-8-sig')):
        for cp, c in COL.items():
            if r.get(c): out[cp].append((r['bib'], hms(r[c]), CAT.get(r.get('km', ''), r.get('km', ''))))
    return out


def clip_rows(outdir, man, role):
    for c in sorted(os.listdir(outdir)):
        p = os.path.join(outdir, c, 'events.csv'); e = man['clips'].get(c)
        if not e or e.get('race') != 'kaoji2026' or not os.path.exists(p): continue
        if role and e.get('role') != role: continue
        yield c, e, list(csv.DictReader(open(p, encoding='utf-8')))


def score_clip(c, e, events, official, offsets, roster):
    t0 = e['clock']['clock_at_t0']; dur = e['end_s'] - e['start_s']; cp = e['checkpoint']
    d = offsets.get(e['camera'], 0.0); a, b = t0 + EDGE, t0 + dur - EDGE
    offs = [(bib, t, cat) for bib, t, cat in official[cp] if a <= t < b]
    sys_ev = []; guesses = []
    for r in events:
        if not r.get('t_cross'): continue
        t = t0 + float(r['t_cross']) - d
        if a <= t < b: sys_ev.append((r.get('bib') or '', t)); guesses.append((r.get('guess') or '').strip())
    pairs = sorted(((abs(t - to), i, j) for i, (bib, to, _) in enumerate(offs) for j, (sb, t) in enumerate(sys_ev) if sb == bib and abs(t - to) <= TAU))
    used_o, used_s, dts = set(), set(), []
    for dt, i, j in pairs:
        if i in used_o or j in used_s: continue
        used_o.add(i); used_s.add(j); dts.append(sys_ev[j][1] - offs[i][1])
    here = Counter(bib for bib, _, _ in offs); matched_bibs = {offs[i][0] for i in used_o}
    err = Counter()
    for j, (sb, t) in enumerate(sys_ev):
        if not sb or j in used_s: continue
        err['dup' if sb in matched_bibs else 'time' if sb in here else 'not_here' if sb in roster else 'not_in_roster'] += 1
    # ── 過線／追蹤指標（不看號碼，2026-12-01 加）：官方通過和「任何」系統過線事件依時間一對一配對（|差| ≤ τ，時間差由小到大）
    tp = sorted(((abs(t - to), i, j) for i, (_, to, _) in enumerate(offs) for j, (_, t) in enumerate(sys_ev) if abs(t - to) <= TAU))
    co, cs = {}, {}
    for dt, i, j in tp:
        if i in co or j in cs: continue
        co[i] = j; cs[j] = i
    extra = sum(1 for j, (_, t) in enumerate(sys_ev) if j not in cs and any(abs(t - to) <= TAU for _, to, _ in offs))        # 碎片：附近的官方通過都已配過
    false = sum(1 for j, (_, t) in enumerate(sys_ev) if j not in cs and not any(abs(t - to) <= FAR for _, to, _ in offs))    # 假過線：±FAR 秒內沒有任何官方通過
    # ── 部分號碼指標（2026-12-01 加）：沒有定案號碼、但有讀到一部分（guess）的事件，配到的官方號碼是否相容、名單上有幾個候選
    part = []
    for j, (sb, t) in enumerate(sys_ev):
        g = guesses[j]
        if sb or len(g.replace('?', '')) < PART_MIN or j not in cs: continue
        truth = offs[cs[j]][0]
        part.append((compatible(g, truth), sum(1 for x in roster if compatible(g, x))))
    return dict(clip=c, cam=CAM[cp], camera=e['camera'], n_off=len(offs), found=len(used_o),
                n_ev=len(sys_ev), det=len(co), extra=extra, false=false, part=part,
                n_out=sum(1 for sb, _ in sys_ev if sb), correct=len(used_s), err=dict(err), dts=dts,
                by_cat={k: [sum(1 for i, o in enumerate(offs) if o[2] == k and i in used_o), sum(1 for o in offs if o[2] == k)] for k in set(o[2] for o in offs)})


def compatible(guess, bib):
    """部分號碼和完整號碼相容嗎：有 '?' 時當成同長度的樣式（? 是任一碼）；沒有 '?' 時當成連續片段（OCR 只讀到中間幾碼，例：429 ⊂ 04297）。"""
    if '?' in guess:
        return len(guess) == len(bib) and all(g == '?' or g == x for g, x in zip(guess, bib))
    return guess in bib


def boot(rows, num, den, seed=0):
    rnd = random.Random(seed); vals = []
    for _ in range(NBOOT):
        s = [rows[rnd.randrange(len(rows))] for _ in rows]
        D = sum(den(r) for r in s); vals.append(sum(num(r) for r in s) / D if D else 0)
    vals.sort(); return round(vals[int(0.025 * NBOOT)], 3), round(vals[int(0.975 * NBOOT) - 1], 3)


def summarize(rows):
    res = {}
    for cam in ('P1', 'P2', 'SV'):
        R = [r for r in rows if r['cam'] == cam]
        if not R: continue
        N = sum(r['n_off'] for r in R); F = sum(r['found'] for r in R); O = sum(r['n_out'] for r in R); C = sum(r['correct'] for r in R)
        dts = [x for r in R for x in r['dts']]; err = Counter(); cat = defaultdict(lambda: [0, 0])
        for r in R:
            err.update(r['err'])
            for k, (f, n) in r['by_cat'].items(): cat[k][0] += f; cat[k][1] += n
        res[cam] = dict(clips=len(R), n_official=N, found=F, found_rate=round(F / N, 3) if N else None,
                        found_ci95=boot(R, lambda r: r['found'], lambda r: r['n_off']) if N else None,
                        n_output=O, output_precision=round(C / O, 3) if O else None, errors=dict(err),
                        time_err=dict(median_abs=round(st.median([abs(x) for x in dts]), 3), p90_abs=round(sorted(abs(x) for x in dts)[int(0.9 * (len(dts) - 1))], 3),
                                      mean_bias=round(st.mean(dts), 3)) if dts else None,
                        by_category={k: dict(found=f, n=n, rate=round(f / n, 3) if n else None) for k, (f, n) in sorted(cat.items())})
        E = sum(r['n_ev'] for r in R); P = [x for r in R for x in r['part']]
        res[cam]['crossing'] = dict(
            detection_rate=round(sum(r['det'] for r in R) / N, 3) if N else None,
            detection_ci95=boot(R, lambda r: r['det'], lambda r: r['n_off']) if N else None,
            fragment_per_official=round(sum(r['extra'] for r in R) / N, 3) if N else None,
            false_crossing_rate=round(sum(r['false'] for r in R) / E, 3) if E else None,
            n_events=E, note='不看號碼：反映追蹤＋過線偵測。碎片＝附近官方通過都已配過的多餘事件；假過線＝±5 秒內沒有官方通過的事件')
        res[cam]['partial'] = dict(
            n=len(P), compatible_rate=round(sum(1 for ok, _ in P if ok) / len(P), 3) if P else None,
            median_candidates=st.median([k for _, k in P]) if P else None,
            useful_share=round(sum(1 for ok, k in P if ok and k <= USEFUL) / len(P), 3) if P else None,
            note=f'沒有定案號碼、但讀到 ≥ {PART_MIN} 碼的事件（只算過線時間配得到官方通過的）；相容＝和真正號碼對得上；候選＝報名名單裡相容的號碼數；有用＝相容且候選 ≤ {USEFUL}')
    return res


def fit_offset(outdir, man, official):
    diffs = defaultdict(list)
    for c, e, events in clip_rows(outdir, man, 'dev'):
        t0 = e['clock']['clock_at_t0']; offs = defaultdict(list)
        for bib, t, _ in official[e['checkpoint']]: offs[bib].append(t)
        for r in events:
            if r.get('bib') and r.get('t_cross') and offs.get(r['bib']):
                t = t0 + float(r['t_cross']); dt = min((t - x for x in offs[r['bib']]), key=abs)
                if abs(dt) <= FIT_WIN: diffs[e['camera']].append(dt)
    res = {k: round(st.median(v), 3) for k, v in diffs.items() if len(v) >= 10}
    json.dump(dict(offsets=res, support={k: len(v) for k, v in diffs.items()}, fitted_from=os.path.abspath(outdir).replace(ROOT, '').lstrip('\\/'),
                   note='只用 dev 片段估；δ＝系統過線時間 − 官方晶片時間 的中位數（配到同號碼、|差| ≤ 10 秒）；估好後凍結，不准用 tune／holdout 重估'),
              open(OFFSETS, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('δ（只用 dev）：', res)


def main():
    a = [x for x in sys.argv[1:] if not x.startswith('--')]
    role = sys.argv[sys.argv.index('--role') + 1] if '--role' in sys.argv else None
    if role and role in a: a.remove(role)
    man = json.load(open(os.path.join(HERE, 'MANIFEST.json'), encoding='utf-8')); official = load_official()
    roster = set(open(BIBS, encoding='utf-8').read().split())
    if '--fit-offset' in sys.argv: fit_offset(a[0], man, official); return
    offsets = json.load(open(OFFSETS, encoding='utf-8'))['offsets'] if os.path.exists(OFFSETS) else {}
    if role == 'holdout' and '--holdout' not in sys.argv: sys.exit('保留卷的分數只在定版時看一次：要加 --holdout')
    runs = [[score_clip(c, e, ev, official, offsets, roster) for c, e, ev in clip_rows(d, man, role)] for d in a]
    if '--compare' in sys.argv:
        A = {r['clip']: r for r in runs[0]}; B = {r['clip']: r for r in runs[1]}; common = sorted(set(A) & set(B))
        out = {}
        for cam in ('P1', 'P2', 'SV'):
            cs = [c for c in common if A[c]['cam'] == cam]
            if not cs: continue
            rows = [(A[c]['found'], B[c]['found'], A[c]['n_off']) for c in cs]; N = sum(r[2] for r in rows)
            rnd = random.Random(0); diffs = []
            for _ in range(NBOOT):
                s = [rows[rnd.randrange(len(rows))] for _ in rows]; n = sum(r[2] for r in s)
                diffs.append((sum(r[1] for r in s) - sum(r[0] for r in s)) / n if n else 0)
            diffs.sort()
            out[cam] = dict(clips=len(cs), A=round(sum(r[0] for r in rows) / N, 3), B=round(sum(r[1] for r in rows) / N, 3),
                            diff_B_minus_A=round((sum(r[1] for r in rows) - sum(r[0] for r in rows)) / N, 3),
                            diff_ci95=[round(diffs[int(0.025 * NBOOT)], 3), round(diffs[int(0.975 * NBOOT) - 1], 3)])
        print(json.dumps(out, ensure_ascii=False, indent=1)); return
    res = dict(rules=dict(tau_s=TAU, edge_s=EDGE, offsets=offsets, role=role), result=summarize(runs[0]))
    print(json.dumps(res, ensure_ascii=False, indent=1))
    json.dump(res, open(os.path.join(a[0], f'score_kaoji{"_" + role if role else ""}.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
