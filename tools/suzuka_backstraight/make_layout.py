#!/usr/bin/env python3
"""rt_suzuka (Reboot Team の鈴鹿) に、バックストレートの勾配を大会資料の標高図に合わせたレイアウト suzukagp_ene1 を作る。

  python3 tools/suzuka_backstraight/make_layout.py "C:/.../content/tracks/rt_suzuka" 出力フォルダ

- 元のファイルは読むだけで、何も書き換えない。出力フォルダに、新しいファイルだけ (rt_suzuka_ene1.kn5 などの
  *_ene1.kn5、models_suzukagp_ene1.ini、suzukagp_ene1/、ui/suzukagp_ene1/) を書く。それを rt_suzuka に足すと、
  CM でレイアウト「Japan GP (Ene-1 back straight)」が選べる
- 直す量 (CORR): 鈴鹿シミュ (ene1 の suzuka-sim.js) の ELEVATION_RAW (大会資料の標高図の読み取り) と、suzukagp の
  AI ラインの標高の差。距離はシミュの距離 (コントロールラインから)。4,200〜4,800m で全部、外の 40m でなめらかに 0 に
  する (35m の平均)。AC のスプライン 0 はシミュの 5,501.5m (AI ラインの標高を図に重ねて決めた。RMS 0.25m)
- 動かすのは、各点にいちばん近い AI ラインの点 (高さの差を 3 倍に数える) の直す量 x 横の重み (AI ラインから 25m まで 1、
  70m で 0) x 縦の重み (AI ラインより 3m 下まで 1、6m 下で 0。立体交差の下の道は動かさない)。路面の 3D モデル
  (見た目と当たり判定)、壁・柵・看板など、AI ライン (fast_lane.ai・ideal_line.ai)、コースのふちの線 (side_l/r.csv)
- 要るもの: Python 3、NumPy、SciPy
"""
import sys, os, struct, json, shutil
import numpy as np
from scipy.spatial import cKDTree
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kn5

# 直す量 [m] (シミュの距離 [m] ごと)。make したときの値をそのまま持つ (ene1 リポジトリがなくても動くように)
CORR_G = [4100.0, 4105.0, 4110.0, 4115.0, 4120.0, 4125.0, 4130.0, 4135.0, 4140.0, 4145.0, 4150.0, 4155.0, 4160.0, 4165.0, 4170.0, 4175.0, 4180.0, 4185.0, 4190.0, 4195.0, 4200.0, 4205.0, 4210.0, 4215.0, 4220.0, 4225.0, 4230.0, 4235.0, 4240.0, 4245.0, 4250.0, 4255.0, 4260.0, 4265.0, 4270.0, 4275.0, 4280.0, 4285.0, 4290.0, 4295.0, 4300.0, 4305.0, 4310.0, 4315.0, 4320.0, 4325.0, 4330.0, 4335.0, 4340.0, 4345.0, 4350.0, 4355.0, 4360.0, 4365.0, 4370.0, 4375.0, 4380.0, 4385.0, 4390.0, 4395.0, 4400.0, 4405.0, 4410.0, 4415.0, 4420.0, 4425.0, 4430.0, 4435.0, 4440.0, 4445.0, 4450.0, 4455.0, 4460.0, 4465.0, 4470.0, 4475.0, 4480.0, 4485.0, 4490.0, 4495.0, 4500.0, 4505.0, 4510.0, 4515.0, 4520.0, 4525.0, 4530.0, 4535.0, 4540.0, 4545.0, 4550.0, 4555.0, 4560.0, 4565.0, 4570.0, 4575.0, 4580.0, 4585.0, 4590.0, 4595.0, 4600.0, 4605.0, 4610.0, 4615.0, 4620.0, 4625.0, 4630.0, 4635.0, 4640.0, 4645.0, 4650.0, 4655.0, 4660.0, 4665.0, 4670.0, 4675.0, 4680.0, 4685.0, 4690.0, 4695.0, 4700.0, 4705.0, 4710.0, 4715.0, 4720.0, 4725.0, 4730.0, 4735.0, 4740.0, 4745.0, 4750.0, 4755.0, 4760.0, 4765.0, 4770.0, 4775.0, 4780.0, 4785.0, 4790.0, 4795.0, 4800.0, 4805.0, 4810.0, 4815.0, 4820.0, 4825.0, 4830.0, 4835.0, 4840.0, 4845.0, 4850.0, 4855.0, 4860.0, 4865.0, 4870.0, 4875.0, 4880.0, 4885.0, 4890.0, 4895.0, 4900.0]
CORR = [0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0, -0.0, -0.0, -0.0011, -0.0062, -0.0171, -0.0333, -0.0508, -0.0733, -0.1033, -0.1367, -0.1727, -0.2154, -0.2654, -0.326, -0.386, -0.4406, -0.4864, -0.5294, -0.5691, -0.604, -0.6307, -0.6497, -0.664, -0.6779, -0.6825, -0.6791, -0.6708, -0.6617, -0.6498, -0.6342, -0.6167, -0.5995, -0.5837, -0.5679, -0.5519, -0.5376, -0.5239, -0.5078, -0.4914, -0.4735, -0.4547, -0.4343, -0.4118, -0.3877, -0.3638, -0.3397, -0.3164, -0.2945, -0.2736, -0.2551, -0.2396, -0.2272, -0.2172, -0.2086, -0.2008, -0.1936, -0.1847, -0.174, -0.1617, -0.1466, -0.1293, -0.111, -0.0909, -0.0685, -0.0448, -0.02, 0.0042, 0.0263, 0.0486, 0.0694, 0.087, 0.103, 0.1175, 0.1311, 0.1456, 0.1598, 0.1734, 0.1866, 0.198, 0.2079, 0.215, 0.2216, 0.2267, 0.2328, 0.2388, 0.2458, 0.2537, 0.2642, 0.2741, 0.2848, 0.295, 0.3086, 0.3229, 0.3377, 0.3514, 0.3665, 0.3828, 0.4003, 0.4161, 0.432, 0.4508, 0.4741, 0.5007, 0.5311, 0.5661, 0.6062, 0.6524, 0.6938, 0.726, 0.7485, 0.7586, 0.756, 0.7401, 0.7073, 0.6653, 0.6196, 0.5696, 0.5195, 0.4684, 0.4168, 0.3675, 0.3193, 0.2707, 0.2235, 0.1739, 0.123, 0.0696, 0.0207, -0.0218, -0.0589, -0.0884, -0.1007, -0.0948, -0.0739, -0.048, -0.0236, -0.0062, -0.0, -0.0, -0.0, -0.0, -0.0, -0.0, -0.0, -0.0, -0.0, -0.0, 0.0, 0.0, 0.0]
LAYOUT = 'suzukagp_ene1'
K = 5501.5          # AC のスプライン 0 = シミュの距離 5,501.5m
LAP = 5807.0
LAT_FULL, LAT_ZERO = 25.0, 70.0     # m: 横の重み
DY_FULL, DY_ZERO = -3.0, -6.0       # m: 縦の重み (AI ラインより下)

def read_ai(path):
    d = open(path, 'rb').read()
    n = struct.unpack_from('<i', d, 4)[0]
    P = np.array([struct.unpack_from('<3f', d, 16 + i * 20) for i in range(n)])
    return d, n, P

SRC = sys.argv[1] if len(sys.argv) > 1 else '.'
OUT_BASE = sys.argv[2] if len(sys.argv) > 2 else 'out'
OUT = os.path.join(OUT_BASE, 'rt_suzuka')
KN5_MAIN = os.path.join(SRC, 'rt_suzuka.kn5')
fd, n, P = read_ai(SRC + '/suzukagp/ai/fast_lane.ai')
s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))]); L = s[-1]
dsim = (s / L * LAP + K) % LAP
cAI = np.interp(dsim, CORR_G, CORR, left=0, right=0)
tree = cKDTree(np.column_stack([P[:, 0], P[:, 2], 3 * P[:, 1]]))

def delta_for(xyz):
    """dy for world points (N,3)"""
    q = np.column_stack([xyz[:, 0], xyz[:, 2], 3 * xyz[:, 1]])
    # quick reject far from the corrected stretch
    dist, idx = tree.query(q)
    c = cAI[idx]
    lat = np.hypot(xyz[:, 0] - P[idx, 0], xyz[:, 2] - P[idx, 2])
    wl = np.clip((LAT_ZERO - lat) / (LAT_ZERO - LAT_FULL), 0, 1)
    dy = xyz[:, 1] - P[idx, 1]
    wv = np.clip((dy - DY_ZERO) / (DY_FULL - DY_ZERO), 0, 1)
    return c * wl * wv

# bounding box of the corrected stretch (+ margin) to skip far meshes fast
sel = abs(cAI) > 1e-6
bb_lo = P[sel].min(axis=0) - LAT_ZERO - 5; bb_hi = P[sel].max(axis=0) + LAT_ZERO + 5

def process_kn5(path, outpath):
    b = bytearray(open(path, 'rb').read())
    ver, meshes, end = kn5.parse(b)
    assert end == len(b)
    nmesh = nvert = 0; maxd = 0.0
    for m in meshes:
        a = np.frombuffer(b, dtype=np.float32, count=m['nv'] * m['stride'] // 4, offset=m['off']).reshape(m['nv'], m['stride'] // 4)
        M = m['M']
        loc = a[:, :3].astype(np.float64)
        world = loc @ M[:3, :3] + M[3, :3]
        inbb = np.all((world >= bb_lo) & (world <= bb_hi), axis=1)
        if not inbb.any():
            continue
        dyw = np.zeros(len(world)); dyw[inbb] = delta_for(world[inbb])
        ch = abs(dyw) > 1e-5
        if not ch.any():
            continue
        dworld = np.zeros((len(world), 3)); dworld[:, 1] = dyw
        dloc = dworld @ np.linalg.inv(M[:3, :3])
        new = (loc + dloc).astype(np.float32)
        a2 = a.copy(); a2[:, :3] = new
        b[m['off']:m['off'] + a2.nbytes] = a2.tobytes()
        nmesh += 1; nvert += int(ch.sum()); maxd = max(maxd, float(abs(dyw).max()))
    if nmesh:
        open(outpath, 'wb').write(b)
    print(os.path.basename(path), 'meshes changed', nmesh, 'vertices', nvert, 'max dy', round(maxd, 3))
    return nmesh > 0

def process_ai(path, outpath):
    d, n, Q = read_ai(path)
    d = bytearray(d)
    dy = delta_for(Q)
    for i in np.where(abs(dy) > 1e-6)[0]:
        struct.pack_into('<f', d, 16 + i * 20 + 4, float(Q[i, 1] + dy[i]))
    open(outpath, 'wb').write(d)
    print(os.path.basename(path), 'points changed', int((abs(dy) > 1e-6).sum()), 'max', round(float(abs(dy).max()), 3))

def process_csv(path, outpath):
    rows = [l.rstrip('\r\n') for l in open(path) if l.strip()]
    arr = np.array([[float(x) for x in r.split(',')[:3]] for r in rows])
    dy = delta_for(arr)
    out = []
    for r, v in zip(rows, dy):
        f = r.split(',')
        if abs(v) > 1e-6:
            f[1] = '%.4f' % (float(f[1]) + v)
        out.append(','.join(f))
    open(outpath, 'w', newline='\n').write('\n'.join(out) + '\n')
    print(os.path.basename(path), 'points changed', int((abs(dy) > 1e-6).sum()))

if __name__ == '__main__':
    if os.path.exists(OUT): shutil.rmtree(OUT)
    os.makedirs(OUT)
    changed = {}
    for name, p in [('rt_suzuka.kn5', KN5_MAIN)] + [(f, SRC + '/' + f) for f in
                    ['suzuka_acobjects.kn5', 'suzuka_collision.kn5', 'suzuka_crowds.kn5', 'suzuka_raceday.kn5', 'suzuka_groove.kn5']]:
        newname = name.replace('.kn5', '_ene1.kn5')
        changed[name] = newname if process_kn5(p, OUT + '/' + newname) else None
    t = open(SRC + '/models_suzukagp.ini').read()
    for a, b in changed.items():
        if b:
            t = t.replace('FILE=' + a + '\n', 'FILE=' + b + '\n')
    open(OUT + '/models_suzukagp_ene1.ini', 'w', newline='').write(t)
    u = OUT + '/ui/' + LAYOUT
    shutil.copytree(SRC + '/ui/suzukagp', u)
    j = json.load(open(u + '/ui_track.json', encoding='utf-8'))
    j['name'] = j['name'] + ' (Ene-1 back straight)'
    j['description'] = ('Ene-1 KV-40 version: the back straight (about 4.2-4.8 km from the control line) follows the height chart of the '
                        '2026 Ene-1 SUZUKA Challenge rules. Everything else is the same as Japan GP.<br><br>' + j['description'])
    j['version'] = str(j.get('version', '')) + '-ene1'
    json.dump(j, open(u + '/ui_track.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=2)
    lay = OUT + '/' + LAYOUT
    shutil.copytree(SRC + '/suzukagp', lay)
    for f in ['ai/fast_lane.ai', 'data/ideal_line.ai', 'ai/pit_lane.ai', 'ai/pit_lane_with_grid.ai']:
        process_ai(SRC + '/suzukagp/' + f, lay + '/' + f)
    for f in ['data/side_l.csv', 'data/side_r.csv']:
        process_csv(SRC + '/suzukagp/' + f, lay + '/' + f)
