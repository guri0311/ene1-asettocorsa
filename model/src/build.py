"""Ene-1 KV-40 の 3D モデルを作る: カウル (STEP) + 窓 + タイヤ → メッシュと絵 (model.npz / textures)"""
import numpy as np, json, os
from PIL import Image, ImageDraw, ImageFont
OUT = 'out'; os.makedirs(OUT, exist_ok=True)

# ---- 物理と合わせる値 (AC の座標: m、+X 左、+Y 上、+Z 前、原点 = 重心の真下の地面) ----
WB, CGF = 1.08, 0.7389                 # suspensions.ini (PR #9) の WHEELBASE・CG_LOCATION
ZF = WB * (1 - CGF); ZR = ZF - WB      # 前輪・後輪の中心の Z
TRACK_F, TRACK_R = 0.40, 0.02
R_TYRE, W_TYRE, R_BEAD = 0.174, 0.047, 0.127
CLEAR = 0.031                          # 地面から車体の底まで (チーム)
NOSE_TO_FRONT = 1.000                  # 車体の先端から前輪の中心まで (チーム)

d = np.load('cowl_mm.npz'); V0, N0, F0 = d['V'], d['N'], d['F']
zshift = ZF + NOSE_TO_FRONT - (-V0[:, 2].min() / 1000)   # 先端 (STEP の Z 最小) を前に
def to_ac(V, N):
    P = np.c_[-V[:, 0] / 1000, V[:, 1] / 1000 + CLEAR, -V[:, 2] / 1000 + zshift]
    Q = np.c_[-N[:, 0], N[:, 1], -N[:, 2]]
    return P, Q / np.linalg.norm(Q, axis=1, keepdims=True)
P0, Q0 = to_ac(V0, N0)          # 180° 回すだけなので三角形の向き (外から見て反時計回り) は変わらない

def fill_small_holes(P, Q, F, max_perim=0.08):
    """面のつなぎ目でない、小さな穴 (型を作るための 16mm の穴) をふさぐ"""
    key = np.round(P / 1e-6).astype(np.int64)
    _, wid = np.unique(key, axis=0, return_inverse=True); wid = wid.ravel()
    WF = wid[F]
    from collections import defaultdict
    cnt = defaultdict(int); orient = {}
    for t, (a, b, c) in enumerate(WF):
        for u, v in ((a, b), (b, c), (c, a)):
            k = (min(u, v), max(u, v)); cnt[k] += 1; orient[(u, v)] = t
    bnd = [(u, v) for (u, v) in orient if cnt[(min(u, v), max(u, v))] == 1]
    nxt = {u: v for u, v in bnd}
    rep = {}
    for t, tri in enumerate(F):
        for o in tri: rep[wid[o]] = o
    seen = set(); P = list(P); Q = list(Q); newF = []
    for u0 in list(nxt):
        if u0 in seen: continue
        loop = [u0]; seen.add(u0); u = nxt[u0]
        while u != u0 and u in nxt and u not in seen:
            loop.append(u); seen.add(u); u = nxt[u]
        pts = np.array([P[rep[w]] for w in loop])
        per = np.sum(np.linalg.norm(np.roll(pts, -1, 0) - pts, axis=1))
        if u == u0 and per < max_perim:
            c = pts.mean(0); n = np.mean([Q[rep[w]] for w in loop], 0); n /= np.linalg.norm(n)
            ci = len(P); P.append(c); Q.append(n)
            for a, b in zip(loop, loop[1:] + loop[:1]):
                newF.append((rep[b], rep[a], ci))      # 穴のふちは逆向きに回る
            print('filled hole: %d edges, perimeter %.1f mm at %s' % (len(loop), per * 1000, np.round(c, 3)))
    return np.array(P), np.array(Q), np.vstack([F, np.array(newF, int).reshape(-1, 3)])
P0, Q0, F0 = fill_small_holes(P0, Q0, F0)

def subdivide(P, Q, F):
    mid = {}; P = list(P); Q = list(Q); out = []
    def m(a, b):
        k = (a, b) if a < b else (b, a)
        if k not in mid:
            mid[k] = len(P); P.append((P[a] + P[b]) / 2)
            n = Q[a] + Q[b]; Q.append(n / np.linalg.norm(n))
        return mid[k]
    for a, b, c in F:
        ab, bc, ca = m(a, b), m(b, c), m(c, a)
        out += [(a, ab, ca), (ab, b, bc), (ca, bc, c), (ab, bc, ca)]
    return np.array(P), np.array(Q), np.array(out)
P1, Q1, F1 = subdivide(P0, Q0, F0)
ZMIN, ZMAX = P0[:, 2].min(), P0[:, 2].max(); L = ZMAX - ZMIN
YMIN, YMAX = P0[:, 1].min(), P0[:, 1].max()
print('body z %.3f..%.3f  y %.3f..%.3f  front axle z %.3f rear %.3f' % (ZMIN, ZMAX, YMIN, YMAX, ZF, ZR))

# ---- 写真 1 (右の横から) の位置 → 車の (z, y)。写真の車は x 62 (後ろ) 〜 1338 (先端) px、底 560・てっぺん 275 px ----
def ph(xp, yp):
    return ZMIN + (xp - 62) / 1276 * L, YMIN + (560 - yp) / 285 * (YMAX - YMIN)

from matplotlib.path import Path
def poly(pts):
    return Path(np.array([ph(*p) for p in pts]))
# キャノピー (前の透明な部分): 下の線は白い線のところ、後ろは丸い
_t = np.linspace(0, np.pi / 2, 16)   # 後ろの角: (1003, 332) から (938, 457) への 1/4 だ円
CANOPY = poly([(1003, 250)] + [(1003 - 65 * np.sin(t), 457 - 125 * np.cos(t)) for t in _t]
              + [(1345, 457), (1345, 250)])
# 横の窓 (角の丸い四角)
WIN = poly([(445, 337), (680, 337), (692, 350), (695, 410), (685, 428), (440, 430), (428, 418),
            (428, 350)])
def in_canopy(z, y): return CANOPY.contains_points(np.c_[z, y])
def in_window(z, y, nx): return WIN.contains_points(np.c_[z, y]) & (np.abs(nx) > 0.35)
def in_arch(z, y, x, nx):    # 前輪の横の切り欠き
    r2 = (z - ZF) ** 2 + (y - R_TYRE) ** 2
    return (r2 < 0.195 ** 2) & (y < 0.30) & (np.abs(nx) > 0.4)
def in_slot(z, y, x, ny):    # 底のタイヤの通る穴
    s = np.zeros(len(z), bool)
    for wx, wz in ((TRACK_F / 2, ZF), (-TRACK_F / 2, ZF), (0, ZR)):
        s |= (np.abs(x - wx) < W_TYRE / 2 + 0.02) & (np.abs(z - wz) < 0.13)
    return s & (y < CLEAR + 0.004) & (ny < -0.9)

def region(P, Q):
    z, y, x = P[:, 2], P[:, 1], P[:, 0]
    r = np.zeros(len(P), int)
    r[in_window(z, y, Q[:, 0])] = 2
    r[in_canopy(z, y)] = 1
    r[in_arch(z, y, x, Q[:, 0]) | in_slot(z, y, x, Q[:, 1])] = 3
    return r
def refine(P, Q, F, levels=3):
    """境目をまたぐ三角形だけを 4 つに分ける (ふちのギザギザを小さくする)"""
    P = list(P); Q = list(Q); mid = {}
    def m(a, b):
        k = (a, b) if a < b else (b, a)
        if k not in mid:
            mid[k] = len(P); P.append((P[a] + P[b]) / 2)
            n = Q[a] + Q[b]; Q.append(n / np.linalg.norm(n))
        return mid[k]
    for _ in range(levels):
        Pa, Qa = np.array(P), np.array(Q)
        rv = region(Pa, Qa)
        c = Pa[F].mean(1); cn = Qa[F].mean(1); cn /= np.linalg.norm(cn, axis=1, keepdims=True)
        rc = region(c, cn)
        mark = (rv[F[:, 0]] != rv[F[:, 1]]) | (rv[F[:, 0]] != rv[F[:, 2]]) | (rv[F[:, 0]] != rc)
        out = [F[~mark]]
        new = []
        for a, b, cc in F[mark]:
            ab, bc, ca = m(a, b), m(b, cc), m(cc, a)
            new += [(a, ab, ca), (ab, b, bc), (ca, bc, cc), (ab, bc, ca)]
        F = np.vstack(out + [np.array(new, int).reshape(-1, 3)])
        print('refine: split', mark.sum())
    return np.array(P), np.array(Q), F
P1, Q1, F1 = refine(P1, Q1, F1)
C = P1[F1].mean(1); Cn = Q1[F1].mean(1)
glass_c = in_canopy(C[:, 2], C[:, 1])
glass_w = in_window(C[:, 2], C[:, 1], Cn[:, 0]) & ~glass_c
hole = in_arch(C[:, 2], C[:, 1], C[:, 0], Cn[:, 0]) | in_slot(C[:, 2], C[:, 1], C[:, 0], Cn[:, 1])
glass_c &= ~hole; glass_w &= ~hole
body = ~(glass_c | glass_w | hole)
print('tris body %d canopy %d window %d hole %d' % (body.sum(), glass_c.sum(), glass_w.sum(), hole.sum()))

# 内側の殻 (窓や穴から見える中): 細かくする前のメッシュを 4mm 内に寄せ、裏返す
Pb, Qb, Fb = refine(P0, Q0, F0, levels=4)
C0 = Pb[Fb].mean(1); C0n = Qb[Fb].mean(1)
keep0 = region(C0, C0n) == 0
P_in = Pb - Qb * 0.004; Q_in = -Qb; F_in = Fb[keep0][:, [0, 2, 1]]

# ---- 絵 (車体): 上半分 = 右側 (x<0、左→右が後ろ→前)、下半分 = 左側 (左→右が前→後ろ) ----
TW, TH = 4096, 2048
SS = 2   # 2 倍で描いて縮める (ふちをなめらかに)
BLUE = (22, 84, 205); BLACK = (32, 32, 35); WHITE = (240, 240, 238); RED = (205, 28, 38)
DARKGLASS = (28, 33, 42); SILVER = (175, 180, 186)
def paint_half(mirror):
    H = TH // 2 * SS; TWs = TW * SS
    col = np.arange(TWs) + 0.5; row = np.arange(H) + 0.5
    z = (ZMIN + col / TWs * L) if not mirror else (ZMAX - col / TWs * L)
    y = YMAX - row / H * (YMAX - YMIN)
    Z, Y = np.meshgrid(z, y)
    img = np.zeros((H, TWs, 3), np.uint8); img[:] = BLUE
    img[Y < 0.170] = BLACK                                   # 下は黒 (カーボン)
    zf = lambda xp: ZMIN + (xp - 62) / 1276 * L
    yf = lambda yp: YMIN + (560 - yp) / 285 * (YMAX - YMIN)
    # 白い帯: 前 (キャノピーの後ろの上) から後ろへ、だんだん太く下がる
    t = np.clip((Z - zf(62)) / (zf(1010) - zf(62)), 0, 1)
    yc = yf(402 + (305 - 402) * t); hw = (0.030 + (0.006 - 0.030) * t)
    img[(np.abs(Y - yc) < hw) & (Z < zf(1010))] = WHITE
    # 赤い線: 白い帯の下
    t2 = np.clip((Z - zf(430)) / (zf(1000) - zf(430)), 0, 1)
    ycr = yf(355 + (364 - 355) * t2)
    img[(np.abs(Y - ycr) < 0.008) & (Z > zf(430)) & (Z < zf(1000) - 0.04 * (1 - np.clip((Y - yf(365)) / 0.05, 0, 1)))] = RED
    # キャノピーと窓: 中は暗いガラス色・銀色、まわりに白い縁
    pts = np.c_[Z.ravel(), Y.ravel()]
    for path, inner in ((CANOPY, DARKGLASS), (WIN, SILVER)):
        ins = path.contains_points(pts).reshape(Z.shape)
        rim = path.contains_points(pts, radius=0.024).reshape(Z.shape) | path.contains_points(pts, radius=-0.024).reshape(Z.shape)
        img[rim & ~ins] = WHITE
        img[ins] = inner
    im = Image.fromarray(img)
    # ゼッケン 16 (後ろの横)
    dr = ImageDraw.Draw(im)
    def to_px(zz, yy):
        c = (zz - ZMIN) / L * TWs if not mirror else (ZMAX - zz) / L * TWs
        return c, (YMAX - yy) / (YMAX - YMIN) * H
    za, zb = zf(105), zf(190); ya, yb = yf(520), yf(425)
    (c1, r1), (c2, r2) = to_px(za, yb), to_px(zb, ya)
    box = [min(c1, c2), min(r1, r2), max(c1, c2), max(r1, r2)]
    dr.rounded_rectangle(box, radius=12 * SS, fill=WHITE, outline=(60, 60, 60), width=3 * SS)
    # 絵の 1px は横と縦で長さがちがう (横のほうが長い) ので、字は別の絵に書いてから横を縮める
    bw, bh = int(box[2] - box[0]), int(box[3] - box[1])
    sx = (L / TWs) / ((YMAX - YMIN) / H)
    tw = int(bw * sx); timg = Image.new('RGBA', (tw, bh), (0, 0, 0, 0)); td = ImageDraw.Draw(timg)
    try:
        font = ImageFont.truetype('DejaVuSans-Bold.ttf', int(bh * 0.55))
    except OSError:
        font = ImageFont.load_default(int(bh * 0.55))
    td.text((tw / 2, bh / 2), '16', fill=(15, 15, 15, 255), font=font, anchor='mm')
    timg = timg.resize((bw, bh), Image.LANCZOS)
    im.paste(timg, (int(box[0]), int(box[1])), timg)
    return np.array(im.resize((TW, TH // 2), Image.LANCZOS))
tex = np.vstack([paint_half(False), paint_half(True)])
Image.fromarray(tex).save(f'{OUT}/ene1_body.png')

def uv_body(P, left):
    u = (P[:, 2] - ZMIN) / L if not left else (ZMAX - P[:, 2]) / L
    v = (YMAX - P[:, 1]) / (YMAX - YMIN) * 0.5 + (0.5 if left else 0)
    return np.c_[u, v]

# ---- メッシュをまとめる ----
meshes = []   # dict(name, parent, P, N, UV, F, mat)
def add(name, parent, P, N, F, mat, UV=None):
    used, inv = np.unique(F.ravel(), return_inverse=True)
    F2 = inv.reshape(-1, 3)
    UVa = UV[used] if UV is not None else np.full((len(used), 2), 0.5)
    meshes.append(dict(name=name, parent=parent, P=P[used], N=N[used], UV=UVa, F=F2, mat=mat))
for side, sel in (('R', C[:, 0] < 0), ('L', C[:, 0] >= 0)):
    left = side == 'L'
    add(f'BODY_{side}', 'BODY', P1, Q1, F1[body & sel], 'ene1_paint', uv_body(P1, left))
    add(f'INTERIOR_{side}', 'BODY', P_in, Q_in, F_in[(P_in[F_in].mean(1)[:, 0] >= 0) == left], 'ene1_interior')
add('GLASS_CANOPY', 'BODY', P1, Q1, F1[glass_c], 'ene1_glass_canopy')
add('GLASS_WINDOW', 'BODY', P1, Q1, F1[glass_w], 'ene1_glass_window')

# ---- タイヤハウス (前輪のまわりの内張り。切り欠きから見える) ----
def wheel_house(side):
    R, x_in, seg = 0.205, 0.150, 48
    x_out = 0.262
    a = np.linspace(-np.pi * 0.62, np.pi * 0.62, seg)          # 下は底より下に出ないように
    P = []; N = []; F = []
    for xs in (x_in, x_out):
        for t in a:
            y = R_TYRE + R * np.cos(t); z = ZF + R * np.sin(t)
            P.append((side * xs, max(y, CLEAR + 0.001), z)); N.append((0, -np.cos(t), -np.sin(t)))   # 内向き
    for j in range(seg - 1):
        a0, a1, b0, b1 = j, j + 1, seg + j, seg + j + 1
        F += [(a0, a1, b0), (a1, b1, b0)]
    # 内側の壁 (x = x_in)
    c = len(P); P.append((side * x_in, R_TYRE, ZF)); N.append((side, 0, 0))
    base = len(P)
    for t in a:
        P.append((side * x_in, max(R_TYRE + R * np.cos(t), CLEAR + 0.001), ZF + R * np.sin(t))); N.append((side, 0, 0))
    for j in range(seg - 1):
        F.append((c, base + j, base + j + 1))
    P = np.array(P); N = np.array(N); F = np.array(F)
    fn = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    flip = np.sum(fn * N[F].mean(1), 1) < 0
    F[flip] = F[flip][:, [0, 2, 1]]
    return P, N, F
for side, nm in ((1, 'L'), (-1, 'R')):
    P, N, F = wheel_house(side)
    add(f'WHEELHOUSE_{nm}', 'BODY', P, N, F, 'ene1_interior')

# ---- タイヤ (回転体、車軸 = X) ----
def revolve(prof, seg=72):
    """prof: [(x, r, nx, nr)] 断面 → 回転体 (頂点, 法線, 三角形)。外から見て反時計回り"""
    a = np.linspace(0, 2 * np.pi, seg, endpoint=False)
    P = []; N = []
    for (x, r, nx, nr) in prof:
        for t in a:
            P.append((x, r * np.sin(t), r * np.cos(t))); N.append((nx, nr * np.sin(t), nr * np.cos(t)))
    F = []
    n = len(prof)
    for i in range(n - 1):
        for j in range(seg):
            a0 = i * seg + j; a1 = i * seg + (j + 1) % seg; b0 = a0 + seg; b1 = a1 + seg
            F += [(a0, b0, a1), (a1, b0, b1)]
    P = np.array(P); N = np.array(N); F = np.array(F)
    # 向きを法線に合わせる
    fn = np.cross(P[F[:, 1]] - P[F[:, 0]], P[F[:, 2]] - P[F[:, 0]])
    flip = np.sum(fn * N[F].mean(1), 1) < 0
    F[flip] = F[flip][:, [0, 2, 1]]
    N = N / np.linalg.norm(N, axis=1, keepdims=True)
    return P, N, F
# タイヤ: 楕円の断面 (幅 47mm、ビード 127mm 〜 外 174mm)
th = np.linspace(-np.pi / 2, np.pi / 2 + np.pi, 40)
rc, ar, ax_ = (R_TYRE + R_BEAD) / 2, (R_TYRE - R_BEAD) / 2, W_TYRE / 2
tyre_prof = [(ax_ * np.sin(t), rc + ar * np.cos(t), np.sin(t) / ax_, np.cos(t) / ar) for t in np.linspace(-np.pi * 0.95, np.pi * 0.95, 40)]
tyre_prof = [(x, r, nx / np.hypot(nx, nr), nr / np.hypot(nx, nr)) for x, r, nx, nr in tyre_prof]
rim_w = 0.030
rim_prof = [(-rim_w / 2, 0.112, -1, 0), (-rim_w / 2, R_BEAD + 0.004, -1, 0), (-rim_w / 2, R_BEAD + 0.004, 0, 1),
            (rim_w / 2, R_BEAD + 0.004, 0, 1), (rim_w / 2, R_BEAD + 0.004, 1, 0), (rim_w / 2, 0.112, 1, 0)]
disc_prof = [(-0.006, 0.001, -1, 0), (-0.006, 0.113, -1, 0), (0.006, 0.113, 1, 0), (0.006, 0.001, 1, 0)]
hub_prof = [(-0.035, 0.001, -1, 0), (-0.035, 0.022, -1, 0), (-0.035, 0.022, 0, 1), (0.035, 0.022, 0, 1),
            (0.035, 0.022, 1, 0), (0.035, 0.001, 1, 0)]
wheel_parts = [('TYRE', revolve(tyre_prof), 'ene1_tyre'), ('RIM', revolve(rim_prof), 'ene1_rim'),
               ('DISC', revolve(disc_prof, 48), 'ene1_disc'), ('HUB', revolve(hub_prof, 24), 'ene1_hub')]
wheels = {'WHEEL_LF': (TRACK_F / 2, R_TYRE, ZF), 'WHEEL_RF': (-TRACK_F / 2, R_TYRE, ZF),
          'WHEEL_LR': (TRACK_R / 2, R_TYRE, ZR), 'WHEEL_RR': (-TRACK_R / 2, R_TYRE, ZR)}
for wn, pos in wheels.items():
    if wn == 'WHEEL_RR':
        continue              # 後ろは 1 輪: WHEEL_LR にだけ付ける (真ん中に来るように 1cm ずらす)
    dx = -TRACK_R / 2 if wn == 'WHEEL_LR' else 0
    for pn, (P, N, F), mat in wheel_parts:
        add(f'{pn}_{wn[-2:]}', wn, P + [dx, 0, 0], N, F, mat)

# 当たり判定の箱 (collider.kn5)。GRAPHICS_OFFSET は効かないので、重心 (地面から 0.17m) からの位置にする
CG_H = 0.17
lo = np.array([P0[:, 0].min(), YMIN - CG_H, ZMIN]); hi = np.array([P0[:, 0].max(), YMAX - CG_H, ZMAX])
bx = np.array([[lo[0] if i & 1 else hi[0], lo[1] if i & 2 else hi[1], lo[2] if i & 4 else hi[2]] for i in range(8)])
quads = [(0, 2, 6, 4), (1, 5, 7, 3), (0, 4, 5, 1), (2, 3, 7, 6), (0, 1, 3, 2), (4, 6, 7, 5)]
bF = []
for q in quads:
    bF += [(q[0], q[1], q[2]), (q[0], q[2], q[3])]
bF = np.array(bF)
cen = (lo + hi) / 2
fn = np.cross(bx[bF[:, 1]] - bx[bF[:, 0]], bx[bF[:, 2]] - bx[bF[:, 0]])
flip = np.sum(fn * (bx[bF].mean(1) - cen), 1) < 0
bF[flip] = bF[flip][:, [0, 2, 1]]
collider = dict(name='collider', parent='', P=bx, N=(bx - cen) / np.linalg.norm(bx - cen, axis=1, keepdims=True),
                UV=np.zeros((8, 2)), F=bF, mat='collider')

np.save(f'{OUT}/meshes.npy', np.array(meshes + [collider], dtype=object), allow_pickle=True)
json.dump(dict(wheels=wheels, ZF=ZF, ZR=ZR, zmin=ZMIN, zmax=ZMAX, ymin=YMIN, ymax=YMAX,
               xmax=float(P0[:, 0].max())), open(f'{OUT}/layout.json', 'w'), indent=1)
for m in meshes:
    print('%-16s %-10s verts %6d tris %6d %s' % (m['name'], m['parent'], len(m['P']), len(m['F']), m['mat']))
