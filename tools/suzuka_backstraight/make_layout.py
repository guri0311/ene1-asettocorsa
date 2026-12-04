#!/usr/bin/env python3
"""rt_suzuka (Reboot Team の鈴鹿) のバックストレートを大会資料の標高図に合わせる「差分」(track_patch/) を作る。

  python3 tools/suzuka_backstraight/make_layout.py "<AC>/content/tracks/rt_suzuka"

- コースのファイルは読むだけ。書くのは track_patch/rt_suzuka_suzukagp_ene1.bin だけで、中身は「どのファイルの
  どの点の高さを何 m 動かすか」(動かす量だけ。コースの形そのものは入れない。コースは配ってはいけないので)。
  install_car.py / install_car.ps1 が、この差分と自分の PC の rt_suzuka から、レイアウト suzukagp_ene1 を作る
- 直す量 (CORR): 鈴鹿シミュ (ene1 の suzuka-sim.js) の ELEVATION_RAW (大会資料の標高図の読み取り) と、suzukagp の
  AI ラインの標高の差。距離はシミュの距離 (コントロールラインから)。4,200〜4,800m で全部、外の 40m でなめらかに 0 に
  する。AC のスプライン 0 はシミュの 5,501.5m (AI ラインの標高を図に重ねて決めた。RMS 0.25m)
- 各点を動かす量 = 直す量 (AI ラインに点を投げた位置の距離で、なめらかに引く) x 横の重み (AI ラインから 25m まで 1、
  70m で 0) x 縦の重み (AI ラインより 3m 下まで 1、6m 下で 0。立体交差の下の道は動かさない)。
  前の版は「いちばん近い AI ラインの点」(1.6m おき) の値を使ったので、路面に 1.6m おきの小さな段 (最大 8mm) ができ、
  車が跳ねた (2026-12-04 にチームが確かめた)。いまは AI ラインの線分に投げて、続いた値にする
- 要るもの: Python 3、NumPy、SciPy
"""
import hashlib
import os
import struct
import sys

import numpy as np
from scipy.spatial import cKDTree

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kn5  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(ROOT, 'track_patch', 'rt_suzuka_suzukagp_ene1.bin')
MAGIC = b'ENE1TRK1'
K = 5501.5          # AC のスプライン 0 = シミュの距離 5,501.5m
LAP = 5807.0
LAT_FULL, LAT_ZERO = 25.0, 70.0     # m: 横の重み
DY_FULL, DY_ZERO = -3.0, -6.0       # m: 縦の重み (AI ラインより下)
A, B, TAPER = 4200.0, 4800.0, 40.0  # m (シミュの距離): 全部直す区間と、外でなめらかに 0 にする長さ
SMOOTH = 15.0                       # m: 直す量をなめらかにするガウスの幅 (σ)

# 大会資料の標高図の読み取り (ene1 の tools/suzuka_sim/suzuka-sim.js の ELEVATION_RAW の 3,900〜5,100m。[距離 m, 標高 m])
CHART = [[3900, 46.1], [3950, 44.6], [4000, 44.5], [4050, 45.3], [4100, 46.5], [4150, 47.7], [4200, 48.8], [4250, 49.2],
         [4300, 49.4], [4350, 49.5], [4400, 49.7], [4450, 49.8], [4500, 50.0], [4550, 50.1], [4600, 50.2], [4650, 50.4],
         [4700, 50.6], [4750, 50.7], [4800, 50.9], [4850, 51.6], [4900, 52.4], [4950, 53.0], [5000, 53.0], [5050, 53.8],
         [5100, 54.0]]
OFFSET = 57.0815    # m: 図の標高 = AC の高さ + OFFSET (1 周で重ねたときの平均)

KN5 = ['rt_suzuka.kn5', 'suzuka_acobjects.kn5', 'suzuka_collision.kn5', 'suzuka_crowds.kn5', 'suzuka_raceday.kn5',
       'suzuka_groove.kn5']
AI = ['suzukagp/ai/fast_lane.ai', 'suzukagp/data/ideal_line.ai']
CSV = ['suzukagp/data/side_l.csv', 'suzukagp/data/side_r.csv']


def read_ai(path):
    d = open(path, 'rb').read()
    n = struct.unpack_from('<i', d, 4)[0]
    P = np.array([struct.unpack_from('<3f', d, 16 + i * 20) for i in range(n)], dtype=np.float64)
    return n, P


class Corrector(object):
    def __init__(self, track):
        n, P = read_ai(os.path.join(track, 'suzukagp', 'ai', 'fast_lane.ai'))
        self.P = P
        s = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(P, axis=0), axis=1))])
        self.s, self.L = s, s[-1]
        # 直す量: 図 - AC を 1m おきに出し、ガウスでなめらかにして、区間の外で 0 にする
        dsim = (s / self.L * LAP + K) % LAP
        o = np.argsort(dsim)
        g = np.arange(3900.0, 5101.0, 1.0)
        ch = np.array(CHART)
        diff = np.interp(g, ch[:, 0], ch[:, 1]) - (np.interp(g, dsim[o], P[o, 1]) + OFFSET)
        r = int(4 * SMOOTH)
        ker = np.exp(-0.5 * (np.arange(-r, r + 1) / SMOOTH) ** 2); ker /= ker.sum()
        sm = np.convolve(np.pad(diff, r, mode='edge'), ker, mode='valid')
        w = np.ones_like(g)
        lo, hi = g < A, g > B
        w[lo] = 0.5 * (1 + np.cos(np.pi * np.clip((A - g[lo]) / TAPER, 0, 1)))
        w[hi] = 0.5 * (1 + np.cos(np.pi * np.clip((g[hi] - B) / TAPER, 0, 1)))
        self.g, self.corr = g, sm * w
        self.tree = cKDTree(np.column_stack([P[:, 0], P[:, 2], 3 * P[:, 1]]))
        sel = np.abs(np.interp(dsim, g, self.corr, left=0, right=0)) > 1e-6
        self.lo = P[sel].min(axis=0) - LAT_ZERO - 5
        self.hi = P[sel].max(axis=0) + LAT_ZERO + 5

    def dy(self, xyz):
        """world points (N,3) -> dy (N,)"""
        out = np.zeros(len(xyz))
        inb = np.all((xyz >= self.lo) & (xyz <= self.hi), axis=1)
        if not inb.any():
            return out
        q = xyz[inb]
        _, idx = self.tree.query(np.column_stack([q[:, 0], q[:, 2], 3 * q[:, 1]]))
        P, n = self.P, len(self.P)
        best_d = np.full(len(q), np.inf); best_s = np.zeros(len(q)); best_y = np.zeros(len(q))
        for a_off in (-1, 0):                       # 線分 (i-1, i) と (i, i+1)
            i0 = (idx + a_off) % n; i1 = (i0 + 1) % n
            a = P[i0][:, [0, 2]]; b = P[i1][:, [0, 2]]
            ab = b - a; t = np.clip(((q[:, [0, 2]] - a) * ab).sum(1) / np.maximum((ab ** 2).sum(1), 1e-12), 0, 1)
            pr = a + ab * t[:, None]
            dd = np.hypot(*(q[:, [0, 2]] - pr).T)
            seg = np.where(i1 > i0, self.s[i1] - self.s[i0], self.L - self.s[i0])
            sv = self.s[i0] + t * seg
            yv = P[i0, 1] + t * (P[i1, 1] - P[i0, 1])
            m = dd < best_d
            best_d[m], best_s[m], best_y[m] = dd[m], sv[m], yv[m]
        dsim = (best_s / self.L * LAP + K) % LAP
        c = np.interp(dsim, self.g, self.corr, left=0, right=0)
        wl = np.clip((LAT_ZERO - best_d) / (LAT_ZERO - LAT_FULL), 0, 1)
        wv = np.clip((q[:, 1] - best_y - DY_ZERO) / (DY_FULL - DY_ZERO), 0, 1)
        out[inb] = c * wl * wv
        return out


def kn5_entries(path, cor):
    b = open(path, 'rb').read()
    ver, meshes, end = kn5.parse(b)
    assert end == len(b), path
    offs, dys = [], []
    for m in meshes:
        M = m['M']
        loc = kn5.positions(b, m).astype(np.float64)
        world = loc @ M[:3, :3] + M[3, :3]
        dyw = cor.dy(world)
        ch = np.where(np.abs(dyw) > 1e-5)[0]
        if not len(ch):
            continue
        # 世界の上向きの dy を、メッシュの座標に直す (ほとんどのメッシュは回していないので y だけ)
        dl = np.zeros((len(ch), 3)); dl[:, 1] = dyw[ch]
        dl = dl @ np.linalg.inv(M[:3, :3])
        for k in range(3):
            nz = np.abs(dl[:, k]) > 1e-9
            offs.append(m['off'] + ch[nz] * m['stride'] + 4 * k)
            dys.append(dl[nz, k])
    if not offs:
        return None
    return np.concatenate(offs).astype(np.uint32), np.concatenate(dys).astype(np.float32)


def ai_entries(path, cor):
    n, P = read_ai(path)
    dy = cor.dy(P)
    ch = np.where(np.abs(dy) > 1e-6)[0]
    return (16 + ch * 20 + 4).astype(np.uint32), dy[ch].astype(np.float32)


def csv_entries(path, cor):
    lines = open(path, 'rb').read().split(b'\n')
    idx, pts = [], []
    for i, l in enumerate(lines):
        f = l.split(b',')
        if len(f) >= 3:
            idx.append(i); pts.append([float(f[0]), float(f[1]), float(f[2])])
    dy = cor.dy(np.array(pts))
    q = np.round(dy * 10000).astype(np.int64)
    ch = np.where(q != 0)[0]
    return np.array(idx)[ch].astype(np.uint32), q[ch].astype(np.int32)


def main():
    track = sys.argv[1] if len(sys.argv) > 1 else '.'
    cor = Corrector(track)
    print('直す量: 最小 %.3f m、最大 %.3f m' % (cor.corr.min(), cor.corr.max()))
    files = []
    for f in KN5:
        e = kn5_entries(os.path.join(track, f), cor)
        if e is not None:
            files.append((0, f, f.replace('.kn5', '_ene1.kn5'), e))
    for f in AI:
        files.append((0, f, f.replace('suzukagp/', 'suzukagp_ene1/'), ai_entries(os.path.join(track, f), cor)))
    for f in CSV:
        files.append((1, f, f.replace('suzukagp/', 'suzukagp_ene1/'), csv_entries(os.path.join(track, f), cor)))
    out = bytearray(MAGIC)
    out += struct.pack('<i', len(files))
    for kind, src, dst, (offs, vals) in files:
        sha = hashlib.sha256(open(os.path.join(track, src), 'rb').read()).digest()
        out += struct.pack('<i', kind)
        for s in (src, dst):
            bs = s.encode('utf-8'); out += struct.pack('<i', len(bs)) + bs
        out += sha + struct.pack('<i', len(offs)) + offs.astype('<u4').tobytes()
        out += vals.astype('<f4' if kind == 0 else '<i4').tobytes()
        print('%-32s -> %-36s %7d 点  最大 %.3f m' % (src, dst, len(offs),
              float(np.abs(vals).max()) / (1 if kind == 0 else 10000)))
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    open(OUT, 'wb').write(bytes(out))
    print('書いた: %s (%d バイト)' % (OUT, len(out)))


if __name__ == '__main__':
    main()
