r"""R20：烤雞馬 3 個機位、75 個 5 分鐘原始檔 → 測試基準片段（全部素材都用到）＋登記 MANIFEST。
片段＝原始檔本身（整檔：用 NTFS 硬連結放進 20_測試基準/clips，不另佔空間、sha 相同）；
錄影中途移動攝影機的 3 個檔，在移機點切開（ffmpeg crf 16、無聲，同 R19），前後分屬不同機位層。
片段名：kj<機位>_<片段開始的檔名時鐘 HHMMSS>，例 kjP1_065428、kjSV_081241。
角色（寫在跑之前，依時間順序、每個機位各自輪流，涵蓋整場比賽的每個階段）：
  穩定片段（≥120 秒、機位層有計時線）依時間 dev → tune → dev → holdout 循環；其餘（架設中、移動中、短檔）一律 dev。
  holdout＝保留卷（規格.md 第 2 節：只能用新比賽／新機位；平常不看、不調參，定版時跑一次）。
用法：
  python 30_實驗/R20_烤雞馬素材/r20_make_clips.py            只算片段表（片段資訊.json、片段表.csv）
  python 30_實驗/R20_烤雞馬素材/r20_make_clips.py --make     放片段進主工作目錄的 20_測試基準/clips（硬連結／切檔）、算 sha256
  python 30_實驗/R20_烤雞馬素材/r20_make_clips.py --register 登記到本 repo 的 20_測試基準/MANIFEST.json（只新增）"""
import csv, hashlib, json, os, re, subprocess, sys
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..'))


def data_root():
    p = HERE
    for _ in range(8):
        if os.path.isdir(os.path.join(p, '00_原始素材')): return p
        p = os.path.dirname(p)
    raise SystemExit('找不到 00_原始素材')


ROOT = data_root()                                   # 主工作目錄（原始素材、clips 都在這裡）
RAW = os.path.join(ROOT, '00_原始素材', 'Raw')
CLIPS = os.path.join(ROOT, '20_測試基準', 'clips')
MANP = os.path.join(REPO, '20_測試基準', 'MANIFEST.json')
INFO = os.path.join(HERE, '片段資訊.json')

# 錄影中途移機（r20_move_point.py → 時鐘/移機時間.json）：(開始秒, 結束秒, 機位層)；None＝移動中
SPLIT = {
    'M0471_P1_20261025_064928.mp4': [(0, 263.2, 'kaoji_P1a'), (264.2, None, 'kaoji_P1')],
    'M0471_P2_20261025_080131.mp4': [(0, 40.0, 'kaoji_P2_moving'), (40.0, 130.0, 'kaoji_P2m'), (130.0, None, 'kaoji_P2b')],
    'M0471_SV_20261025_081059.mp4': [(0, 98.4, 'kaoji_SV_a'), (102.2, None, 'kaoji_SV_b')],
}
CHECKPOINT = {'P1': '5.5K', 'P2': '10.5K', 'SV': 'finish'}
CYCLE = ['dev', 'tune', 'dev', 'holdout']
NO_LINE = {'kaoji_P2_moving'}


def t0_of(f):
    m = re.search(r'_(\d{2})(\d{2})(\d{2})\.mp4$', f); return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))


def hhmmss(x):
    x = int(round(x)); return f'{x // 3600:02d}{x % 3600 // 60:02d}{x % 60:02d}'


def clock(x):
    return f'{int(x) // 3600:02d}:{int(x) % 3600 // 60:02d}:{x % 60:06.3f}'


def duration(p):
    return float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', p]).decode().strip())


def default_cam(cam, t):
    if cam == 'P1': return 'kaoji_P1'
    if cam == 'P2': return 'kaoji_P2' if t < t0_of('_080131.mp4') else 'kaoji_P2b'
    return 'kaoji_SV_a' if t < t0_of('_081059.mp4') else 'kaoji_SV_b'


def sv_offsets():
    """每個 SV 檔的時鐘差：看板 OCR 每格的差，去掉離群（|差| > 30 秒，OCR 讀錯）後取中位數；讀不到的檔用相鄰檔（同一次開機）的值。"""
    import statistics as st
    p = os.path.join(HERE, '時鐘', 'SV時鐘.csv')
    if not os.path.exists(p): return {}
    by = defaultdict(list)
    for r in csv.DictReader(open(p, encoding='utf-8-sig')):
        if r['offset'] and abs(float(r['offset'])) <= 30: by[r['file']].append(float(r['offset']))
    files = sorted(set(r['file'] for r in csv.DictReader(open(p, encoding='utf-8-sig'))))
    out = {f: st.median(by[f]) if by[f] else None for f in files}
    last = None
    for f in files:   # 往前補
        if out[f] is None: out[f] = last
        last = out[f]
    return out


def plan():
    offs = sv_offsets(); segs = []
    for f in sorted(x for x in os.listdir(RAW) if x.endswith('.mp4')):
        cam = f.split('_')[1]; dur = duration(os.path.join(RAW, f)); ft0 = t0_of(f)
        pieces = SPLIT.get(f, [(0, None, default_cam(cam, ft0))])
        for a, b, layer in pieces:
            b = dur if b is None else b
            # P1、P2：用檔名時間（動作量互相關驗證：P1 差 0 秒、P2 差 0.5～1 秒，含地墊位置效應 → 不另外校正）
            off = offs.get(f) if cam == 'SV' else 0.0
            if cam == 'SV' and off is None: off = 0.0
            segs.append(dict(clip=f'kj{cam}_{hhmmss(ft0 + a)}', source=f, cam=cam, camera=layer, start_s=a, end_s=round(b, 3), dur_s=round(b - a, 3),
                             whole=(a == 0 and b == dur), clock_offset=off, clock_at_t0=round(ft0 + a + off, 3),
                             checkpoint=CHECKPOINT[cam]))
    # 角色：每個機位各自依時間順序
    for cam in ('P1', 'P2', 'SV'):
        k = 0
        for s in sorted((s for s in segs if s['cam'] == cam), key=lambda s: s['clock_at_t0']):
            stable = s['dur_s'] >= 120 and s['camera'] not in NO_LINE and s['camera'] not in ('kaoji_P1a', 'kaoji_P2m')
            if stable: s['role'] = CYCLE[k % 4]; k += 1
            else: s['role'] = 'dev'
    # 官方答案數：該檢查點的官方通過時間（樂活分段時間，時鐘時間）落在片段內的人。
    # 沒有分段時間檔時，終點退回 RaceLog 完賽成績（到秒），P1、P2 留空。
    sp = os.path.join(HERE, '官方成績', '分段時間.csv')
    col = {'P1': 'p5_5K', 'P2': 'p10_5K', 'SV': 'finish'}
    if os.path.exists(sp):
        rows = list(csv.DictReader(open(sp, encoding='utf-8-sig')))
        cat = {'21': '21K', '11': '11K', '6': '6K', '4': '4K'}
        pts = {c: [(hms_s(r[k]), cat.get(r['km'], r['km'])) for r in rows if r.get(k)] for c, k in col.items()}
        src = '樂活分段時間'
    else:
        fin = list(csv.DictReader(open(os.path.join(HERE, '官方成績', '完賽成績.csv'), encoding='utf-8-sig')))
        pts = {'SV': [(float(r['finish_clock_s']), r['cat']) for r in fin]}; src = 'RaceLog 完賽成績'
    for s in segs:
        a, b = s['clock_at_t0'], s['clock_at_t0'] + s['dur_s']
        if s['cam'] in pts:
            xs = [c for t, c in pts[s['cam']] if a <= t < b]
            s['n_official'] = len(xs); s['n_official_by_cat'] = dict(Counter(xs)); s['official_source'] = src
        else:
            s['n_official'] = None; s['n_official_by_cat'] = None
    return segs


def hms_s(x):
    h, m, s = x.split(':'); return int(h) * 3600 + int(m) * 60 + float(s)



def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as fo:
        for b in iter(lambda: fo.read(1 << 22), b''): h.update(b)
    return h.hexdigest()


def make(segs):
    os.makedirs(CLIPS, exist_ok=True)
    for s in segs:
        dst = os.path.join(CLIPS, s['clip'] + '.mp4'); src = os.path.join(RAW, s['source'])
        if not os.path.exists(dst):
            if s['whole']:
                os.link(src, dst); s['made'] = 'hardlink'
            else:
                subprocess.check_call(['ffmpeg', '-v', 'error', '-y', '-ss', str(s['start_s']), '-i', src, '-t', str(s['dur_s']),
                                       '-c:v', 'libx264', '-crf', '16', '-preset', 'medium', '-an', dst]); s['made'] = 'ffmpeg crf16'
        else:
            s['made'] = s.get('made') or 'exists'
        s['sha256'] = sha(dst); s['clip_dur_s'] = round(duration(dst), 3)
        print(s['clip'], s['made'], s['sha256'][:12], flush=True)


def register(segs):
    man = json.load(open(MANP, encoding='utf-8'))
    for s in segs:
        e = dict(sha256=s['sha256'], gt_sha256=None, source=f"Raw/{s['source']}", start_s=s['start_s'], end_s=s['end_s'],
                 format='1280x720、每秒 30 格（原片格式）' + ('；整檔硬連結，與原始檔同一份' if s['whole'] else '；從原片切出（crf 16、無聲）'),
                 n_sure=None, n_partial=None, used_in='R20（烤雞馬素材整理；尚未跑實驗）', role=s['role'],
                 line=None if s['camera'] in NO_LINE else s['camera'],
                 clock=dict(kind='wall_clock', clock_at_t0=s['clock_at_t0'], clock_at_t0_hms=clock(s['clock_at_t0']), offset_vs_filename=s['clock_offset'],
                            note=('檔名時間＋計時看板 OCR 校正（r20_clock_sv.py）' if s['cam'] == 'SV' else '檔名時間（地墊動作量對官方通過時間互相關驗證，差 ≤ 1 秒，r20_clock_motion.py）') +
                                 '；官方「通過時間」也是時鐘時間 → 直接相減'),
                 checkpoint=s['checkpoint'], n_official=s['n_official'], n_official_by_cat=s['n_official_by_cat'],
                 official_source=s.get('official_source'),
                 note='R20 烤雞馬：答案用官方成績（樂活報名網各檢查點通過時間：5.5K、10.5K、終點），只評分，不做人工標註' +
                      ('；攝影機移動中，沒有計時線，只能輸出出現的號碼' if s['camera'] in NO_LINE else ''),
                 camera=s['camera'], race='kaoji2026')
        if s['clip'] in man['clips']:
            if man['clips'][s['clip']]['sha256'] != e['sha256']: raise SystemExit(f"{s['clip']} 已登記但 sha 不同，停止")
            if man['clips'][s['clip']].get('race') != 'kaoji2026': raise SystemExit(f"{s['clip']} 不是 R20 的條目，停止")
        man['clips'][s['clip']] = e   # R20 自己的條目：sha 相同時更新時鐘校正、答案數（片段內容不變）
    open(MANP, 'w', encoding='utf-8').write(json.dumps(man, ensure_ascii=False, indent=1))
    print('MANIFEST 片段數', len(man['clips']))


def main():
    if '--register' in sys.argv:
        segs = json.load(open(INFO, encoding='utf-8')); register(segs); return
    segs = plan()
    old = {s['clip']: s for s in json.load(open(INFO, encoding='utf-8'))} if os.path.exists(INFO) else {}
    for s in segs:   # 重算片段表（例如時鐘校正更新）時，保留已算好的 sha
        for k in ('made', 'sha256', 'clip_dur_s'):
            if k in old.get(s['clip'], {}): s[k] = old[s['clip']][k]
    if '--make' in sys.argv:
        make(segs)
    json.dump(segs, open(INFO, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    with open(os.path.join(HERE, '片段表.csv'), 'w', newline='', encoding='utf-8-sig') as fo:
        keys = ['clip', 'cam', 'camera', 'role', 'source', 'start_s', 'end_s', 'dur_s', 'clock_at_t0', 'clock_offset', 'n_official']
        w = csv.DictWriter(fo, fieldnames=keys, extrasaction='ignore'); w.writeheader(); w.writerows(segs)
    agg = defaultdict(lambda: [0, 0.0, 0])
    for s in segs:
        a = agg[(s['cam'], s['role'])]; a[0] += 1; a[1] += s['dur_s']; a[2] += s['n_official'] or 0
    for k in sorted(agg): print(k, f'{agg[k][0]} 段、{agg[k][1] / 60:.1f} 分鐘、官方通過 {agg[k][2]} 人')
    print('總計', len(segs), '段', round(sum(s['dur_s'] for s in segs) / 3600, 2), '小時')


if __name__ == '__main__':
    main()
