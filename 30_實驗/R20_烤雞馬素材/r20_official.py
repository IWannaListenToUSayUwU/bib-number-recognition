r"""R20：2026 虎馬第八屆全國烤雞馬拉松（樂活 M0471，2026-10-25，雲林高鐵站）的答案與比賽層。
  1. 官方完賽成績：RaceLog（https://racelog.tw/event.php?id=112，四個組別頁）→ 只留 號碼、組別、性別、大會成績（槍聲時間），不存姓名（原始網頁也不存檔）。
     存 官方成績/完賽成績.csv（不上傳 GitHub）。加上各組鳴槍時刻（樂活報名網個人頁的「鳴槍」列）→ 完賽時鐘時間。
  2. 比賽層號碼名單：主辦單位報名名單 00_原始素材/Raw/烤雞馬名單.xlsx → 只取「號碼布」（不取身分證、姓名）→ 10_程式/config/race/kaoji2026_bibs.txt。
用法：python 30_實驗/R20_烤雞馬素材/r20_official.py [--offline]（--offline：用已下載的 官方成績/racelog_*.html）"""
import csv, json, os, re, sys, urllib.request
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..'))
OFF = os.path.join(HERE, '官方成績'); os.makedirs(OFF, exist_ok=True)


def data_root():
    p = HERE
    for _ in range(8):
        if os.path.isdir(os.path.join(p, '00_原始素材')): return p
        p = os.path.dirname(p)
    raise SystemExit('找不到 00_原始素材')


ROSTER = os.path.join(data_root(), '00_原始素材', 'Raw', '烤雞馬名單.xlsx')
CATS = {438: '11K', 439: '21K', 440: '4K', 441: '6K'}
# 各組鳴槍時刻（樂活報名網個人成績頁「鳴槍」列，2026-12-01 查：10262、30021、50266、70003）
GUN = {'21K': '06:33:00', '11K': '06:40:00', '6K': '06:50:00', '4K': '06:50:00'}
# 有晶片地墊的分段點（同上個人頁）：21K 5.5K、10.5K；11K 5.5K；6K、4K 只有終點
SPLITS = {'21K': ['5.5K', '10.5K'], '11K': ['5.5K'], '6K': [], '4K': []}
ROSTER_CAT = {'半馬組(21K)': '21K', '挑戰組(11K)': '11K', '樂活組(6K)': '6K', '健走組(4K)': '4K'}


def hms(s):
    h, m, x = (s.split(':') + ['0'])[:3]; return int(h) * 3600 + int(m) * 60 + float(x)


def clock(x):
    x = round(x); return f'{x // 3600:02d}:{x % 3600 // 60:02d}:{x % 60:02d}'


def fetch(cid):
    # 原始網頁有跑者姓名 → 只在記憶體裡解析，不存檔（2026-12-01 起；之前存過的 racelog_*.html 要刪）
    p = os.path.join(OFF, f'racelog_{cid}.html')
    if '--offline' in sys.argv: return open(p, encoding='utf-8').read()   # 舊檔還在時才用得到
    req = urllib.request.Request(f'https://racelog.tw/event.php?id=112&category={cid}&view=individual', headers={'User-Agent': 'Mozilla/5.0'})
    return urllib.request.urlopen(req, timeout=60).read().decode('utf-8')


def main():
    rows = []
    for cid, cat in CATS.items():
        h = fetch(cid)
        for r in re.findall(r'<tr>(.*?)</tr>', h, re.S):
            c = [re.sub(r'<[^>]+>', '', x).strip() for x in re.findall(r'<td[^>]*>(.*?)</td>', r, re.S)]
            if len(c) == 9 and c[1].isdigit():   # 總排名, 號碼布, 選手(不存), 組別, 性別, 年齡組, 完賽時間, 性別排名, 分組排名
                g = hms(c[6]); rows.append(dict(bib=c[1], cat=cat, sex=c[4], gun_time=c[6], gun_s=g,
                                                finish_clock=clock(hms(GUN[cat]) + g), finish_clock_s=hms(GUN[cat]) + g))
    rows.sort(key=lambda r: r['finish_clock_s'])
    with open(os.path.join(OFF, '完賽成績.csv'), 'w', newline='', encoding='utf-8-sig') as fo:
        w = csv.DictWriter(fo, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

    import openpyxl
    ws = openpyxl.load_workbook(ROSTER, read_only=True).worksheets[0]
    it = ws.iter_rows(values_only=True); hdr = next(it); bi, ci = hdr.index('號碼布'), hdr.index('賽種名稱')
    roster = [(str(r[bi]).strip(), ROSTER_CAT[r[ci]]) for r in it if r[bi]]
    bibs = sorted(b for b, _ in roster)
    open(os.path.join(REPO, '10_程式', 'config', 'race', 'kaoji2026_bibs.txt'), 'w', encoding='utf-8').write('\n'.join(bibs) + '\n')
    rs = set(bibs); fin = set(r['bib'] for r in rows)
    lead = Counter((b[0], c) for b, c in roster)
    summ = dict(
        event='2026 虎馬第八屆全國烤雞馬拉松', lohas_pjid='M0471', date='2026-10-25', place='雲林縣 高鐵雲林站旁',
        results_source='RaceLog https://racelog.tw/event.php?id=112（四組別頁；大會成績＝槍聲時間，只到秒）',
        gun=GUN, splits_with_mats=SPLITS,
        finishers=dict(Counter(r['cat'] for r in rows)), finishers_total=len(rows),
        roster_total=len(bibs), roster_by_cat=dict(Counter(c for _, c in roster)),
        roster_lead_digit={f'{d}xxxx': c for (d, c) in sorted(lead)},
        finishers_not_in_roster=sorted(fin - rs), roster_not_finished=len(rs - fin),
        first_finish={c: min((r for r in rows if r['cat'] == c), key=lambda r: r['gun_s'])['finish_clock'] for c in GUN},
        last_finish={c: max((r for r in rows if r['cat'] == c), key=lambda r: r['gun_s'])['finish_clock'] for c in GUN})
    json.dump(summ, open(os.path.join(HERE, '官方成績摘要.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print(json.dumps(summ, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
