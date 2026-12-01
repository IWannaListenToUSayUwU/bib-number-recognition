r"""R19 步驟 1：把剪好的 6 段登記到 20_測試基準/MANIFEST.json（只新增，不改既有條目；已登記的同名條目 sha 不同就停止）。
讀 片段資訊.json（r19_make_clips.py --cut 產生）＋ 時鐘/切點.json、時鐘/機位漂移.json。
用法：python 30_實驗/R19_兩機位接力/r19_register.py"""
import json, os
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.abspath(os.path.join(HERE, '..', '..'))
MANP = os.path.join(REPO, '20_測試基準', 'MANIFEST.json')
USED = {'relay_dev': 'R19（兩機位接力，開發窗 P1：可反覆看）',
        'relay_tune': 'R19（兩機位接力，調整窗：調融合門檻、權重）',
        'relay_test': 'R19（兩機位接力，測試窗：方法定案前不看，只評一次）'}


def main():
    info = json.load(open(os.path.join(HERE, '片段資訊.json'), encoding='utf-8'))
    cuts = json.load(open(os.path.join(HERE, '時鐘', '切點.json'), encoding='utf-8'))
    drift = json.load(open(os.path.join(HERE, '時鐘', '機位漂移.json'), encoding='utf-8'))['windows']
    C = cuts['C']; F = cuts['finish_offset']
    man = json.load(open(MANP, encoding='utf-8'))
    for clip, x in info.items():
        w = cuts['windows'][x['window']]
        corner = clip.startswith('tpej_')
        if corner:
            d = drift[x['window']]
            e = dict(sha256=x['sha256'], gt_sha256=None, source=x['source'], start_s=x['start_s'], end_s=x['end_s'],
                     format=f"{x['width']}x{x['height']}、每秒 30 格（原片格式，未轉格）",
                     n_sure=None, n_partial=None, used_in=USED[x['role']], role=x['role'], line='LINE_tpe_v1',
                     clock=dict(kind='overlay', clock_at_t0=round(C + x['start_s'], 3), note='右上角疊字時間＝槍聲時間（R19 r19_clock.py／r19_clock_gun.py 驗證）；整支影片誤差 ≤ 1 格'),
                     pair=w['clips']['finish'], window=x['window'],
                     drift=dict(dy_range=[min(s[2] for s in d['series']), max(s[2] for s in d['series'])], mag_p95=d['mag_p95'], need_shift=d['need_shift'],
                                note='相對 1830 秒（D 段）的背景位移；need_shift＝true 時，R19 融合程式離線用時間序列平移後重算過線（v3.1 照樣用 tpe_corner_CD 跑）'),
                     note='R19 轉角視窗：答案用官方成績（只評分），不做人工標註', camera='tpe_corner_CD', race='tpe2022_full')
        else:
            e = dict(sha256=x['sha256'], gt_sha256=None, source=x['source'], start_s=x['start_s'], end_s=x['end_s'],
                     format=f"{x['width']}x{x['height']}、每秒 30 格（原片 59.94 格轉 30 格）",
                     n_sure=None, n_partial=None, used_in=USED[x['role']], role=x['role'], line='LINE_tpe2_v1',
                     clock=dict(kind='finish_clock', clock_at_t0=round(F + x['start_s'], 3), note='槍聲時間＝10324.067＋原片秒數（R12）'),
                     pair=w['clips']['corner'], window=x['window'],
                     note='R19 終點視窗：答案用官方成績（只評分），不做人工標註', camera='tpe2_finish', race='tpe2022_full')
        if clip in man['clips']:
            if man['clips'][clip]['sha256'] != e['sha256']: raise SystemExit(f'{clip} 已登記但 sha 不同，停止')
            print(f'[略過] {clip} 已登記'); continue
        man['clips'][clip] = e; print('登記', clip, e['start_s'], e['end_s'], e['role'])
    s = json.dumps(man, ensure_ascii=False, indent=1)
    open(MANP, 'w', encoding='utf-8').write(s)


if __name__ == '__main__':
    main()
