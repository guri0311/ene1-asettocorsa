"""当たり判定 (collider.kn5) をチームのカウルの形から作る。

model/ene1_kv40.kn5 の車体 (BODY_L・BODY_R・GLASS_CANOPY) を前後に輪切りにし、それぞれの切り口の外まわり
(凸の輪郭) を同じ数の点でなぞって、輪をつないだ閉じたメッシュにする。面の数は AC の車の当たり判定と同じくらい
(数百) に少なくする。

作りは AC の車にもともと入っている collider.kn5 に合わせる (前に作った箱は AC が落ちた。違いは次のとおりで、
どれが原因かは分かっていないので全部合わせる):
  - 絵 (テクスチャ) を入れない。マテリアルは 1 つで、シェーダーは GL、値も絵もなし
  - 節 (ノード) は 根の空の節 → 空の節 → メッシュ の 3 段。動かしたり回したりしない
位置は AC の物理の原点 (重心) から測る (car.ini の GRAPHICS_OFFSET は当たり判定には効かない)。
車体の底から CLIP_Y までは切り落とす (地面とこすれるのは colliders.ini の箱にまかせる。AC の車の当たり判定も
地面より上にある)。

使い方: python3 collider.py [../ene1_kv40.kn5] [../collider.kn5]
最後に、colliders.ini の箱 (tools/build_car.py の BOTTOM_BOXES) に使う、底の幅も表にして出す。
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np
from kn5 import read_kn5, write_kn5

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, '..', 'ene1_kv40.kn5')
DST = sys.argv[2] if len(sys.argv) > 2 else os.path.join(HERE, '..', 'collider.kn5')

CG_H = 0.17          # 重心の高さ (car.ini の GRAPHICS_OFFSET の -0.17。物理の原点はここ)
CLIP_Y = 0.10        # 地面からこの高さより下は切り落とす (colliders.ini の箱の上は 0.111m で、すき間はない)
N_SLICE = 14         # 前後の輪切りの数 (先端と後ろの端の点を足す)
N_RING = 12          # 1 つの切り口の点の数


def hull2d(pts):
    """2 次元の凸包 (Andrew の方法)。反時計回り"""
    pts = sorted(set(map(tuple, np.round(pts, 5))))
    if len(pts) < 3:
        return np.array(pts)
    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, up = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(up) >= 2 and cross(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    return np.array(lo[:-1] + up[:-1])


def ray_ring(h, n):
    """凸の輪郭 h (x, y) を、中心から n 本の線で切った点 (左右対称になるように角度をそろえる)"""
    c = h.mean(0)
    out = []
    for k in range(n):
        a = 2 * np.pi * (k + 0.5) / n
        d = np.array([np.cos(a), np.sin(a)])
        best = None
        for i in range(len(h)):
            p, q = h[i] - c, h[(i + 1) % len(h)] - c
            e = q - p
            den = d[0] * (-e[1]) - d[1] * (-e[0])
            if abs(den) < 1e-12:
                continue
            t = (p[0] * (-e[1]) - p[1] * (-e[0])) / den
            s = (d[0] * p[1] - d[1] * p[0]) / den
            if t > 0 and -1e-9 <= s <= 1 + 1e-9:
                best = t if best is None else max(best, t)
        out.append(c + d * best)
    return np.array(out)


ver, tex, mats, root = read_kn5(SRC)
body = [n for n in root['children'] if n['name'] == 'BODY'][0]
B = np.vstack([n['P'] for n in body['children'] if n['name'] in ('BODY_L', 'BODY_R', 'GLASS_CANOPY')]).astype(float)
ZMIN, ZMAX = B[:, 2].min(), B[:, 2].max()

# 輪切り: 先端と後ろの端は丸くなっているので、端の近くを細かく切る
u = (1 - np.cos(np.linspace(0, np.pi, N_SLICE + 2)[1:-1])) / 2
zs = ZMIN + 0.01 + (ZMAX - ZMIN - 0.02) * u
half = np.diff(np.r_[ZMIN, (zs[1:] + zs[:-1]) / 2, ZMAX])
rings = []
for i, z in enumerate(zs):
    w = max(0.02, min(half[i], half[i + 1] if i + 1 < len(half) else half[i]) / 2)
    s = B[np.abs(B[:, 2] - z) <= w]
    xy = np.c_[s[:, 0], np.maximum(s[:, 1], CLIP_Y)]
    xy = np.r_[xy, xy * [-1, 1]]          # 左右対称にする
    r = ray_ring(hull2d(xy), N_RING)
    rings.append(np.c_[r, np.full(len(r), z)])
rings = np.array(rings)                    # (N_SLICE, N_RING, 3)

# 先端と後ろの端の 1 点 (切り口の中心を端まで延ばす)
tip_f = np.r_[rings[-1, :, :2].mean(0), ZMAX]
tip_r = np.r_[rings[0, :, :2].mean(0), ZMIN]
P = np.vstack([rings.reshape(-1, 3), tip_r, tip_f])
iR, iF = len(P) - 2, len(P) - 1
F = []
def vid(i, k):
    return i * N_RING + k % N_RING
for i in range(N_SLICE - 1):
    for k in range(N_RING):
        a, b, c, d = vid(i, k), vid(i, k + 1), vid(i + 1, k + 1), vid(i + 1, k)
        F += [(a, b, c), (a, c, d)]
for k in range(N_RING):
    F.append((iR, vid(0, k + 1), vid(0, k)))
    F.append((iF, vid(N_SLICE - 1, k), vid(N_SLICE - 1, k + 1)))
F = np.array(F)

# 面の向き: 輪の点は x-y で反時計回りなので、上の並べ方で全部外向き (外から見て反時計回り) になる。下で確かめる
if np.sum([np.dot(P[a], np.cross(P[b], P[c])) for a, b, c in F]) < 0:
    F = F[:, [0, 2, 1]]

# 頂点の法線 (面の法線の平均)
N = np.zeros_like(P)
for j, t in enumerate(F):
    n = np.cross(P[t[1]] - P[t[0]], P[t[2]] - P[t[0]])
    N[t] += n
N /= np.linalg.norm(N, axis=1, keepdims=True)

Pc = P - [0, CG_H, 0]                      # 重心から測る
mesh = dict(cls=2, name='COLLIDER', children=[], P=Pc, N=N, UV=np.zeros((len(P), 2)), T=np.zeros((len(P), 3)),
            F=F, mat_id=0, transparent=False, cast_shadows=True)
eye = np.eye(4)
croot = dict(cls=1, name='collider', matrix=eye, children=[dict(cls=1, name='COLLIDER', matrix=eye, children=[mesh])])
write_kn5(DST, [], [dict(name='collider', shader='GL', props={}, maps=[])], croot)

# 読み直して確かめる: 閉じている (どの辺も 2 つの面で使う)・面の向きがそろっている・車体の中にある
ver, tex, mats2, r = read_kn5(DST)
m = r['children'][0]['children'][0]
assert not tex and len(mats2) == 1 and mats2[0]['shader'] == 'GL' and not mats2[0]['maps']
from collections import Counter
edges = Counter()
for a, b, c in m['F']:
    for e in ((a, b), (b, c), (c, a)):
        edges[e] += 1
assert all(edges[(b, a)] == 1 for (a, b) in edges) and all(v == 1 for v in edges.values()), '閉じていない'
vol = sum(np.dot(m['P'][a], np.cross(m['P'][b], m['P'][c])) for a, b, c in m['F']) / 6
assert vol > 0, '面が内向き'
lo, hi = m['P'].min(0), m['P'].max(0)
print('collider.kn5: verts %d tris %d  volume %.4f m3' % (len(m['P']), len(m['F']), vol))
print('  x %.3f..%.3f  y %.3f..%.3f (地面から %.3f..%.3f)  z %.3f..%.3f' % (
    lo[0], hi[0], lo[1], hi[1], lo[1] + CG_H, hi[1] + CG_H, lo[2], hi[2]))
print('  車体: x %.3f..%.3f  y %.3f..%.3f  z %.3f..%.3f' % (
    B[:, 0].min(), B[:, 0].max(), B[:, 1].min(), B[:, 1].max(), ZMIN, ZMAX))

# colliders.ini の箱 (底の幅)。z の区間ごとに、地面から 0.031〜0.111m の高さの車体の幅のいちばん狭い所
print('底の幅 (地面から 0.111m より下、区間のいちばん狭い所):')
for z0, z1 in ((-1.25, -0.85), (-0.85, -0.45), (-0.45, 0.55), (0.55, 0.95)):
    ws = []
    for z in np.arange(z0, z1 + 1e-9, 0.02):
        s = B[(np.abs(B[:, 2] - z) <= 0.01) & (B[:, 1] < 0.111)]
        ws.append(2 * np.abs(s[:, 0]).max() if len(s) else 0)
    lowest = B[(B[:, 2] >= z0) & (B[:, 2] <= z1)][:, 1].min()
    print('  z %.2f..%.2f  幅 %.3f  底 %.3f' % (z0, z1, min(ws), lowest))
