r"""R19 步驟 1：算各視窗的精確切點，剪片段到 20_測試基準\clips（原始影片唯讀；已存在的片段不覆寫）。
切點規則（計畫 ④，事前寫死）：
  - 終點視窗照計畫：P1 3720–3780、調整 2700–3000、測試 3300–3600（終點原片秒數）。
  - 終點原片 s 秒的槍聲時間 G = 10324.067 + s（R12）；轉角原片 t 秒的疊字時間 = C + t（r19_clock.py 量的 C）。
  - 預測行進時間 travel(G) = k × G（純比例模型，k 由 r19_clock_gun.py 用人工標註＋官方名單估；只用來決定剪哪一段）。
  - 轉角視窗 = [G(a) − travel(G(a)) − C − 20, G(b) − travel(G(b)) − C + 20]，向外取整秒；轉角 1885 秒後鏡頭平移 → 上限 1885。
剪法：
  - 終點：和 R12／R13 完全相同（fps=30、H.264 crf 16、無聲）。
  - 轉角：原片本來就是 30 格／秒、1920×1012，同樣 crf 16、無聲（和 tpe_A～D 格式一致）。
命名：tpej_<轉角起點秒數>、tpe2j_<終點起點秒數>；role：relay_dev／relay_tune／relay_test。
用法：
  python 30_實驗/R19_兩機位接力/r19_make_clips.py          只算切點 → 時鐘/切點.json
  python 30_實驗/R19_兩機位接力/r19_make_clips.py --cut    算切點＋剪片＋寫 片段資訊.json（sha256，給 MANIFEST 登記用）"""
import hashlib, json, math, os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from r19_clock import ROOT as DATA, SRC as SRC_CORNER, FINISH_OFFSET  # noqa: E402

SRC_FINISH = os.path.join(DATA, '00_原始素材', '【賽事精華】 台北馬最完整全馬終點衝線時刻  快找找看你在哪裡 ! [15_48-1_54_49].mp4')
CLIPDIR = os.path.join(DATA, '20_測試基準', 'clips')
FINISH_WIN = {'P1': (3720, 3780, 'relay_dev'), 'tune': (2700, 3000, 'relay_tune'), 'test': (3300, 3600, 'relay_test')}
MARGIN = 20.0
CORNER_MAX = 1885


def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''): h.update(b)
    return h.hexdigest()


def cuts():
    C = json.load(open(os.path.join(HERE, '時鐘', '疊字時間.json'), encoding='utf-8'))['C']
    k = json.load(open(os.path.join(HERE, '時鐘', '槍聲驗證.json'), encoding='utf-8'))['proportional']['k_per_1000s'] / 1000
    win = {}
    for name, (a, b, role) in FINISH_WIN.items():
        Ga, Gb = FINISH_OFFSET + a, FINISH_OFFSET + b
        ca = Ga - k * Ga - C - MARGIN; cb = Gb - k * Gb - C + MARGIN
        c0, c1 = math.floor(ca), min(math.ceil(cb), CORNER_MAX)
        win[name] = dict(role=role, finish=[a, b], corner=[c0, c1], corner_raw=[round(ca, 2), round(cb, 2)],
                         travel_pred=[round(k * Ga, 1), round(k * Gb, 1)], gun=[round(Ga, 3), round(Gb, 3)],
                         clips={'corner': f'tpej_{c0}', 'finish': f'tpe2j_{a}'})
    res = dict(C=C, k_per_1000s=k * 1000, finish_offset=FINISH_OFFSET, margin_s=MARGIN, corner_max=CORNER_MAX, windows=win)
    json.dump(res, open(os.path.join(HERE, '時鐘', '切點.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    return res


def cut_one(src, out, s, dur, fps30):
    if os.path.exists(out):
        print(f'[略過] {os.path.basename(out)} 已存在'); return
    tmp = out + '.part.mp4'
    vf = ['-vf', 'fps=30'] if fps30 else []
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(s), '-i', src, '-t', str(dur), *vf,
                    '-c:v', 'libx264', '-preset', 'medium', '-crf', '16', '-pix_fmt', 'yuv420p', '-an',
                    '-movflags', '+faststart', tmp], check=True)
    os.replace(tmp, out)


def probe(out):
    pr = json.loads(subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'v:0', '-count_frames', '-show_entries',
                                    'stream=width,height,r_frame_rate,nb_read_frames:format=duration', '-of', 'json', out],
                                   capture_output=True, text=True).stdout)
    st = pr['streams'][0]
    return dict(width=st['width'], height=st['height'], fps=st['r_frame_rate'], frames=int(st['nb_read_frames']), duration=float(pr['format']['duration']))


def main():
    res = cuts()
    print(json.dumps(res, ensure_ascii=False, indent=1))
    if '--cut' not in sys.argv: return
    info = {}
    for name, w in res['windows'].items():
        for side, src, (s, e), fps30 in [('corner', SRC_CORNER, w['corner'], False), ('finish', SRC_FINISH, w['finish'], True)]:
            clip = w['clips'][side]; out = os.path.join(CLIPDIR, clip + '.mp4')
            cut_one(src, out, s, e - s, fps30)
            info[clip] = dict(sha256=sha(out), source=os.path.basename(src), start_s=s, end_s=e, window=name, role=w['role'], **probe(out))
            print(clip, info[clip])
    json.dump(info, open(os.path.join(HERE, '片段資訊.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


if __name__ == '__main__':
    main()
