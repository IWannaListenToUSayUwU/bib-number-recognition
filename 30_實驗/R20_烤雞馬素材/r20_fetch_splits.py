r"""R20：樂活報名網（M0471）每位跑者的分段時間（起點、5.5K、10.5K、終點的時鐘時間，到毫秒）。
2026-12-01 使用者放行用程式讀樂活成績查詢的資料介面（和成績頁本身用的同一個：POST /scorequery/participant）。
號碼來源＝報名名單號碼清單（10_程式/config/race/kaoji2026_bibs.txt，3,058 個），一次一筆、每筆間隔 0.3 秒。
**只存號碼、組別、狀態、時間**，不存姓名、團體、組別名稱。輸出（不上傳 GitHub）：
  官方成績/分段時間.csv：每人一列（bib, km, status, gun_shot, official, chip, start, p5_5K, p10_5K, finish）
  官方成績/分段_raw.jsonl：每人一行（只含上面欄位＋各點 km／類型），可續抓（已抓過的號碼略過）
用法：python 30_實驗/R20_烤雞馬素材/r20_fetch_splits.py"""
import csv, json, os, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..'))
OFF = os.path.join(HERE, '官方成績'); os.makedirs(OFF, exist_ok=True)
RAWP = os.path.join(OFF, '分段_raw.jsonl')
URL = 'https://timing-s03.lohas.app/scorequery/participant'
KEEP = ('pNO', 'cID', 'km', 'pStatus', 'officialTime', 'chipTime', 'shotDate')


def get(bib):
    req = urllib.request.Request(URL, data=json.dumps({'pjid': 'M0471', 'pno': bib}).encode(), method='POST',
                                 headers={'Content-Type': 'application/json', 'User-Agent': 'Mozilla/5.0',
                                          'Origin': 'https://timing.lohasnet.tw', 'Referer': 'https://timing.lohasnet.tw/'})
    d = json.loads(urllib.request.urlopen(req, timeout=30).read())
    if str(d.get('status')).lower() != 'true' or not d.get('data'): return dict(pNO=bib, missing=True)
    x = d['data']; r = {k: x.get(k) for k in KEEP}
    r['points'] = [dict(no=p.get('pINo'), km=p.get('km'), type=p.get('pointType'), t=p.get('pResult')) for p in (x.get('ppi') or [])]
    return r


def main():
    bibs = open(os.path.join(REPO, '10_程式', 'config', 'race', 'kaoji2026_bibs.txt'), encoding='utf-8').read().split()
    done = set()
    if os.path.exists(RAWP):
        done = {json.loads(l)['pNO'] for l in open(RAWP, encoding='utf-8') if l.strip()}
    with open(RAWP, 'a', encoding='utf-8') as fo:
        for i, b in enumerate(bibs):
            if b in done: continue
            for k in range(3):
                try:
                    r = get(b); break
                except Exception as e:
                    print('重試', b, e, flush=True); time.sleep(3 * (k + 1)); r = dict(pNO=b, error=str(e))
            fo.write(json.dumps(r, ensure_ascii=False) + '\n'); fo.flush()
            if i % 200 == 0: print(i, len(bibs), flush=True)
            time.sleep(0.3)
    rows = []
    for l in open(RAWP, encoding='utf-8'):
        r = json.loads(l)
        if r.get('missing') or r.get('error'): rows.append(dict(bib=r['pNO'], status='missing' if r.get('missing') else 'error')); continue
        pt = {(p['type'], p['km']): (p['t'] or '')[11:] for p in r['points']}
        rows.append(dict(bib=r['pNO'], km=r['km'], status=r['pStatus'], gun_shot=(r['shotDate'] or '')[11:19], official=r['officialTime'], chip=r['chipTime'],
                         start=next((v for (t, k), v in pt.items() if t == 'S'), ''), p5_5K=pt.get(('P', '5.5'), ''), p10_5K=pt.get(('P', '10.5'), ''),
                         finish=next((v for (t, k), v in pt.items() if t == 'E'), '')))
    with open(os.path.join(OFF, '分段時間.csv'), 'w', newline='', encoding='utf-8-sig') as fo:
        keys = ['bib', 'km', 'status', 'gun_shot', 'official', 'chip', 'start', 'p5_5K', 'p10_5K', 'finish']
        w = csv.DictWriter(fo, fieldnames=keys, extrasaction='ignore', restval=''); w.writeheader(); w.writerows(rows)
    print('完成', len(rows))


if __name__ == '__main__':
    main()
