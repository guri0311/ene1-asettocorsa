#!/usr/bin/env python3
"""tools/build_model.py (チームの 3D モデルを物理のデータに合わせる) を、作りものの kn5 で確かめる (CI 用)

  python3 tools/test_model.py

チームの本物のモデルはリポジトリにないので、ksEditor が書くのと同じ形の kn5 をここで作る:
Blender から書き出したときのように、部品に大きさ (mm -> m) と回転があり、目印が入れ子になっていて
(WHEEL_RF が HUB_RF の下)、タイヤが小さく、ホイールベースも物理のデータと違うモデル。
"""

import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_model as bm  # noqa: E402

FAILS = []


def check(cond, what):
    print(('OK ' if cond else 'NG ') + what)
    if not cond:
        FAILS.append(what)


# ---- 行列 (行ベクトルに右から掛ける) ----

def rot_x(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [1, 0, 0, 0, 0, c, s, 0, 0, -s, c, 0, 0, 0, 0, 1]


def rot_y(deg):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [c, 0, -s, 0, 0, 1, 0, 0, s, 0, c, 0, 0, 0, 0, 1]


def scale(sx, sy=None, sz=None):
    sy = sx if sy is None else sy
    sz = sx if sz is None else sz
    return [sx, 0, 0, 0, 0, sy, 0, 0, 0, 0, sz, 0, 0, 0, 0, 1]


def chain(*mats):
    out = bm.IDENTITY
    for mt in mats:
        out = bm.mat_mul(out, mt)
    return out


def inverse(mt):
    """回転・大きさ・位置の行列の逆"""
    nm = bm.normal_matrix(mt)  # (L^-1)^T
    inv3 = [nm[0], nm[3], nm[6], nm[1], nm[4], nm[7], nm[2], nm[5], nm[8]]  # L^-1
    t = (mt[12], mt[13], mt[14])
    tt = [-(t[0] * inv3[c] + t[1] * inv3[3 + c] + t[2] * inv3[6 + c]) for c in range(3)]
    return [inv3[0], inv3[1], inv3[2], 0, inv3[3], inv3[4], inv3[5], 0, inv3[6], inv3[7], inv3[8], 0,
            tt[0], tt[1], tt[2], 1]


# ---- 作りもののモデル (世界の座標で形を決め、目印の行列で部品の中の座標に戻す) ----

def box(lo, hi):
    """箱の点 (位置, 法線) と三角形 (外向きの法線と (b-a)x(c-a) が同じ向き)"""
    k = bm.collider_kn5((lo, hi))
    mesh = [n for n, _d in bm.walk(k['root']) if n['cls'] == 2][0]
    return [(v[:3], v[3:6]) for v in mesh['vertices']], mesh['indices']


def tyre(centre, r_in, r_out, width, n_around=48, n_tube=12):
    """タイヤ (断面がだ円の輪)。軸は x"""
    cx, cy, cz = centre
    rm, rh, wh = (r_in + r_out) / 2, (r_out - r_in) / 2, width / 2
    pts, idx = [], []
    for i in range(n_around):
        th = 2 * math.pi * i / n_around
        for j in range(n_tube):
            ph = 2 * math.pi * j / n_tube
            rho = rm + rh * math.cos(ph)
            a = wh * math.sin(ph)
            nrm = bm.unit((math.sin(ph) / wh, math.cos(ph) / rh * math.cos(th), math.cos(ph) / rh * math.sin(th)))
            pts.append(((cx + a, cy + rho * math.cos(th), cz + rho * math.sin(th)), nrm))
    for i in range(n_around):
        for j in range(n_tube):
            a = i * n_tube + j
            b = ((i + 1) % n_around) * n_tube + j
            c = ((i + 1) % n_around) * n_tube + (j + 1) % n_tube
            d = i * n_tube + (j + 1) % n_tube
            idx += [a, b, c, a, c, d]
    # 外向きの法線と同じ向きの並びにそろえる
    p0, p1, p2 = pts[idx[0]][0], pts[idx[1]][0], pts[idx[2]][0]
    e1 = [p1[k] - p0[k] for k in range(3)]
    e2 = [p2[k] - p0[k] for k in range(3)]
    cr = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
    if sum(cr[k] * pts[idx[0]][1][k] for k in range(3)) < 0:
        idx = [x for t in range(0, len(idx), 3) for x in (idx[t], idx[t + 2], idx[t + 1])]
    return pts, idx


def rim(centre, radius, width):
    """ホイール (細い輪と、軸の近くの輪)"""
    p1, i1 = tyre(centre, radius * 0.85, radius, width * 0.6, 32, 8)
    p2, i2 = tyre(centre, 0.01, 0.03, width, 16, 8)
    return p1 + p2, i1 + [x + len(p1) for x in i2]


def mesh_node(name, world_pts, idx, world_mt, material=0):
    inv = inverse(world_mt)
    nm = bm.normal_matrix(inv)
    verts = [bm.point(p, inv) + bm.normal(n, nm) + (0.0, 0.0) + bm.DEFAULT_TANGENT for p, n in world_pts]
    node = {'cls': 2, 'name': name, 'active': 1, 'cast_shadows': 1, 'visible': 1, 'transparent': 0,
            'indices': list(idx), 'material': material, 'layer': 0, 'lod_in': 0.0, 'lod_out': 0.0, 'renderable': 1}
    return bm._mesh_node(node, verts)


def make_source():
    """ksEditor が Blender の FBX から作ったような kn5"""
    car_root_local = chain(rot_x(-90), [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0.0, -0.03, -0.3, 1])
    car_root_world = car_root_local
    nodes = []
    cx = 0.02  # 車の真ん中を少し左にずらしておく

    def part(name, pts, idx, local, parent_world, material=0):
        world = bm.mat_mul(local, parent_world)
        return bm._dummy(name, local, [mesh_node(name, pts, idx, world, material)])

    # 車体: mm で作って 0.001 倍、X のまわりに 90° 回した部品
    body_local = chain(scale(0.00094), rot_x(90), [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0.1, 0.2, 0.3, 1])
    pts, idx = box((cx - 0.30, 0.03, -1.30), (cx + 0.30, 0.45, 1.30))
    nodes.append(part('undercowl', pts, idx, body_local, car_root_world))

    # 前輪: WHEEL_LF は CAR_ROOT のすぐ下 (大きさ 0.96、Y のまわりに 180°)、WHEEL_RF は HUB_RF の下
    wheel_rot = chain(scale(0.96), rot_y(180))
    for side, x in (('L', cx + 0.19), ('R', cx - 0.17)):
        c = (x, 0.14, 0.50)
        if side == 'L':
            w_local = chain(wheel_rot, [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, *bm.point(c, inverse(car_root_world)), 1])
            w_world = bm.mat_mul(w_local, car_root_world)
            tp, ti = tyre(c, 0.10, 0.14, 0.05)
            rp, ri = rim(c, 0.11, 0.04)
            nodes.append(bm._dummy('WHEEL_LF', w_local, [
                part('LFtire', tp, ti, scale(0.0008), w_world), part('LFwheel', rp, ri, scale(0.00084), w_world, 1)]))
            nodes.append(bm._dummy('HUB_LF', w_local, [bm._dummy('SUSP_LF', bm.IDENTITY)]))
        else:
            h_local = chain(wheel_rot, [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, *bm.point(c, inverse(car_root_world)), 1])
            h_world = bm.mat_mul(h_local, car_root_world)
            tp, ti = tyre(c, 0.10, 0.14, 0.05)
            rp, ri = rim(c, 0.11, 0.04)
            nodes.append(bm._dummy('HUB_RF', h_local, [
                bm._dummy('WHEEL_RF', bm.IDENTITY, [part('RFtire', tp, ti, scale(0.0008), h_world),
                                                    part('RFwheel', rp, ri, scale(0.00084), h_world, 1)]),
                bm._dummy('SUSP_RF', bm.IDENTITY)]))
    # 後輪 (1 本): HUB_LR の下の WHEEL_LR。WHEEL_RR は空
    c = (cx, 0.19, -0.70)
    h_local = chain(wheel_rot, [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, *bm.point(c, inverse(car_root_world)), 1])
    h_world = bm.mat_mul(h_local, car_root_world)
    tp, ti = tyre(c, 0.14, 0.19, 0.036)
    rp, ri = rim(c, 0.15, 0.034)
    nodes.append(bm._dummy('HUB_LR', h_local, [
        bm._dummy('WHEEL_LR', bm.IDENTITY, [part('LRtire', tp, ti, scale(0.0006, 0.0011, 0.0011), h_world),
                                            part('LRwheel', rp, ri, scale(0.0012, 0.0012, 0.00065), h_world, 1)]),
        bm._dummy('SUSP_LR', bm.IDENTITY), bm._dummy('DISC_LR', bm.IDENTITY)]))
    nodes.append(bm._dummy('HUB_RR', h_local, [bm._dummy('WHEEL_RR', bm.IDENTITY), bm._dummy('SUSP_RR', bm.IDENTITY)]))
    # 裏返しの大きさの目印 (中身なし)
    nodes.append(bm._dummy('COCKPIT_HR', scale(-1.04, 0.96, 0.96)))
    # ハンドル (自転車のように縦の軸で回る棒): STEER_HR は大きさ 0.96、回転は CAR_ROOT のまま
    s_pos = (cx, 0.22, 0.30)
    s_local = chain(scale(0.96), [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, *bm.point(s_pos, inverse(car_root_world)), 1])
    s_world = bm.mat_mul(s_local, car_root_world)
    pts, idx = box((cx - 0.075, 0.213, 0.293), (cx + 0.075, 0.227, 0.307))
    nodes.append(bm._dummy('STEER_HR', s_local, [part('steering', pts, idx, scale(0.0007), s_world, 1)]))

    root = bm._dummy('FBX: test.fbx', bm.IDENTITY, [bm._dummy('CAR_ROOT', car_root_local, nodes)])
    mat = {'shader': 'ksPerPixel', 'blend': 0, 'alpha_tested': 0, 'depth': 0,
           'props': [{'name': 'ksDiffuse', 'a': 0.8, 'b': [0.0, 0.0], 'c': [0.0, 0.0, 0.0], 'd': [0.0, 0.0, 0.0, 0.0]}]}
    return {'version': 6, 'extra': 0,
            'textures': [{'active': 1, 'name': 'black.dds', 'data': b'DDS fake'}],
            'materials': [dict(mat, name='black', maps=[{'name': 'txDiffuse', 'slot': 0, 'texture': 'black.dds'}]),
                          dict(mat, name='wheel', maps=[{'name': 'txDiffuse', 'slot': 0, 'texture': 'black.dds'}])],
            'root': root}


def main():
    phys = bm.physics()
    src = make_source()
    src_bytes = bm.write_kn5(src)
    check(bm.write_kn5(bm.read_kn5(src_bytes)) == src_bytes, 'kn5 を読んで書き戻すと同じになる')

    new, box_cg, rep = bm.rebuild(bm.read_kn5(src_bytes), phys)
    out = bm.write_kn5(new)
    k = bm.read_kn5(out)
    problems = bm.check_model(k, phys)
    check(not problems, '作り直した kn5 に問題がない (点の数・番号・目印・タイヤの大きさ)' + (': ' + '; '.join(problems) if problems else ''))

    nodes = {n['name']: (n, d) for n, d in bm.walk(k['root'])}
    gx, gy, gz = phys['graphics_offset']
    z_f, z_r = phys['z_front'] - gz, phys['z_rear'] - gz
    want = {'LF': (phys['track_f'] / 2, phys['radius_f'], z_f), 'RF': (-phys['track_f'] / 2, phys['radius_f'], z_f),
            'LR': (phys['track_r'] / 2, phys['radius_r'], z_r), 'RR': (-phys['track_r'] / 2, phys['radius_r'], z_r)}
    ok = all(math.dist(nodes[f'WHEEL_{w}'][0]['matrix'][12:15], want[w]) < 1e-5 and
             math.dist(nodes[f'SUSP_{w}'][0]['matrix'][12:15], want[w]) < 1e-5 for w in bm.WHEELS)
    check(ok, 'WHEEL_xx・SUSP_xx を物理のデータの位置 (ホイールベース・トレッド・タイヤの半径) に置く')
    check(all(nodes[f'WHEEL_{w}'][1] == 2 and nodes[f'SUSP_{w}'][1] == 2 for w in bm.WHEELS),
          '入れ子だった WHEEL_RF・WHEEL_LR も CAR_ROOT のすぐ下')
    check(not nodes['WHEEL_RR'][0]['children'] and len(nodes['WHEEL_LR'][0]['children']) == 2,
          '後輪は WHEEL_LR の下のまま (WHEEL_RR は空)')

    def mesh_pts(name, with_parent=True):
        n = nodes[name][0]
        mesh = [c for c in n['children'] if c['cls'] == 2][0] if n['cls'] == 1 else n
        return [v[:3] for v in mesh['vertices']], [v[3:6] for v in mesh['vertices']]

    pts, nrms = mesh_pts('undercowl')
    lo, hi = bm._bbox(pts)
    shift_z = z_f - 0.50
    check(abs(lo[0] + hi[0]) < 1e-4 and abs(hi[0] - lo[0] - 0.60) < 1e-4, '車体の左右の真ん中が 0 で、幅は変わらない')
    check(abs(lo[1] - 0.03) < 1e-4 and abs(hi[1] - 0.45) < 1e-4, '車体の高さは変わらない (地面 = タイヤの下が 0)')
    check(abs(lo[2] - (-1.30 + shift_z)) < 1e-4 and abs(hi[2] - (1.30 + shift_z)) < 1e-4,
          '車体の前後は、前の車軸が物理のデータに合うようにずらすだけ (長さは変わらない)')
    check(all(abs(math.hypot(*n) - 1) < 1e-4 for n in nrms), '法線の長さが 1')
    # タイヤの法線が外を向く (タイヤの外側の点の法線は、中心から外向き)
    tp, tn = mesh_pts('LFtire')
    outward = [(p, n) for p, n in zip(tp, tn) if math.hypot(p[1], p[2]) > phys['radius_f'] - 1e-4]
    check(outward and all(n[1] * p[1] + n[2] * p[2] > 0.9 * math.hypot(p[1], p[2]) for p, n in outward),
          'タイヤのいちばん外の面の法線が外を向く')
    rp, _rn = mesh_pts('LRwheel')
    check(max(math.hypot(p[1], p[2]) for p in rp) < phys['radius_r'], '後ろのホイールがタイヤの中に収まる')

    st = nodes['STEER_HR'][0]
    smt = st['matrix']
    check(math.dist(smt[12:15], (0.0, 0.22, 0.30 + shift_z)) < 1e-4, 'ハンドルの位置を車体といっしょに動かす')
    check(abs(bm.det3(smt) - 1) < 1e-5 and abs(smt[9] - 1) < 1e-5, 'ハンドルの大きさは 1 で、回る軸の向き (上) は元のまま')
    sp, _sn = mesh_pts('steering')
    lo, hi = bm._bbox(sp)
    check(abs(hi[0] - lo[0] - 0.15) < 1e-4, 'ハンドルの棒の長さは変わらない')
    check(nodes['COCKPIT_HR'][1] == 2 and bm.det3(nodes['COCKPIT_HR'][0]['matrix']) > 0, '裏返しの目印を直す')

    # 当たり判定
    (x0, y0, z0), (x1, y1, z1) = box_cg
    check(abs(x1 - 0.30) < 1e-4 and abs(x0 + 0.30) < 1e-4, '当たり判定の箱の幅 = 車体の幅')
    check(abs(y0 - (phys['floor_y'] + gy)) < 1e-6 and abs(y1 - (max(0.45, 2 * phys['radius_f']) + gy)) < 1e-4,
          '当たり判定の箱は、床の当たり判定の高さから、車体かタイヤのいちばん上まで (重心からの座標)')
    check(abs(z0 - min(-1.30 + shift_z, z_r - phys['radius_r']) - gz) < 1e-4 and abs(z1 - (1.30 + shift_z + gz)) < 1e-4,
          '当たり判定の箱の前後 = 車体と後輪を囲む')
    col = bm.read_kn5(bm.write_kn5(bm.collider_kn5(box_cg)))
    cm = [n for n, _d in bm.walk(col['root']) if n['cls'] == 2][0]
    check(len(cm['vertices']) == 24 and len(cm['indices']) == 36 and col['materials'][0]['shader'] == 'GL',
          '当たり判定の kn5 (箱 1 つ、ksEditor と同じ形)')

    # 目印が足りないモデル・後ろ向きのモデルはエラー
    bad = bm.read_kn5(src_bytes)
    car_root = bad['root']['children'][0]
    car_root['children'] = [c for c in car_root['children'] if c['name'] != 'WHEEL_LF']
    try:
        bm.rebuild(bad, phys)
        check(False, 'WHEEL_LF がないとエラー')
    except ValueError as e:
        check('WHEEL_LF' in str(e), 'WHEEL_LF がないとエラー')
    back = bm.read_kn5(src_bytes)
    back['root']['matrix'] = rot_y(180)
    try:
        bm.rebuild(back, phys)
        check(False, '後ろ向きのモデルはエラー')
    except ValueError as e:
        check('前輪' in str(e), '後ろ向きのモデルはエラー')

    print()
    print('ALL PASS' if not FAILS else f'{len(FAILS)} FAIL')
    return 1 if FAILS else 0


if __name__ == '__main__':
    bm.m.safe_output()
    sys.exit(main())
