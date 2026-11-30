#!/usr/bin/env python3
"""チームの 3D モデル (kn5) を、物理のデータに合わせて作り直す

使い方:
  python3 tools/build_model.py --src 車体.kn5
      model/ene1_kv40.kn5 (車体) と model/collider.kn5 (当たり判定) を作る
  python3 tools/build_model.py --src 車体.kn5 --collider collider.kn5
      当たり判定の kn5 の形 (材質の名前など) を、ksEditor で作ったこのファイルに合わせる
  python3 tools/build_model.py --info 車体.kn5
      kn5 の中身 (部品の名前・点の数・位置) を表示する

入力の kn5 は、チームの Blender のモデルを FBX にして ksEditor で作ったもの
(WHEEL_LF・WHEEL_RF・WHEEL_LR・WHEEL_RR・STEER_HR の目印が付いていること)。
次のように直して書き出す。材質・絵 (テクスチャ)・点の数はそのまま。

  - 部品の大きさ・回転を点に焼き込み、目印はすべて CAR_ROOT のすぐ下に、大きさ 1・回転なしで置く
    (AC は WHEEL_xx・SUSP_xx を自分で動かすので、入れ子や大きさがあるとずれる)
  - タイヤを物理のデータの大きさ (tyres.ini の RADIUS・RIM_RADIUS・WIDTH) にする。
    タイヤは断面の形を保って外の半径と幅を合わせ、ホイールは半径の向きに拡大する
  - タイヤを物理のデータの位置 (suspensions.ini の WHEELBASE・TRACK・CG_LOCATION) に置く。
    車体は形を変えず、前輪の車軸の位置を物理のデータに合わせる (後輪は前輪から WHEELBASE 後ろ)
  - 左右の真ん中を 0、タイヤの下 (地面) を高さ 0 にする。原点は「重心の真下の地面」で、
    car.ini の GRAPHICS_OFFSET (0, -重心の高さ, 0) と合う
  - 当たり判定は、車体とタイヤを囲む箱にする。AC は当たり判定を GRAPHICS_OFFSET で動かさないので、
    重心からの座標で書く

物理のデータ (content/cars/ene1_kv40/data) を変えたら、作り直す (タイヤの位置と大きさが変わるので)。
作った kn5 はリポジトリに入れない (.gitignore 済み。チームがよいと言うまで公開しない)。
"""

import argparse
import math
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ene1model as m  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAR_ID = 'ene1_kv40'
DATA_DIR = os.path.join(ROOT, 'content', 'cars', CAR_ID, 'data')
OUT_DIR = os.path.join(ROOT, 'model')
WHEELS = ('LF', 'RF', 'LR', 'RR')
# kn5 の点の番号は 2 バイト (0〜65535)
MAX_VERTICES = 65535
# ksEditor が UV のない部品に入れる向き (タイヤやホイールは UV がないので、この値のままにする)
DEFAULT_TANGENT = (0.57735, 0.57735, 0.57735)


# ---------------------------------------------------------------------------
#  kn5 の読み書き
#   形 (バージョン 5・6): "sc6969"、バージョン、(6 なら 4 バイト)、絵、材質、部品の木。
#   部品は 1 = 目印 (4x4 の行列。行ベクトルに右から掛ける。4 行目が位置)、2 = メッシュ。
#   読んで書き戻すと 1 バイトも変わらないことを、ksEditor で作った kn5 で確かめた

class _Reader:
    def __init__(self, data):
        self.d = data
        self.p = 0

    def take(self, n):
        b = self.d[self.p:self.p + n]
        if len(b) != n:
            raise ValueError(f'kn5 が途中で切れている ({self.p} バイト目)')
        self.p += n
        return b

    def i32(self):
        return struct.unpack('<i', self.take(4))[0]

    def u32(self):
        return struct.unpack('<I', self.take(4))[0]

    def u8(self):
        return self.take(1)[0]

    def floats(self, n):
        return list(struct.unpack(f'<{n}f', self.take(4 * n)))

    def string(self):
        return self.take(self.i32()).decode('utf-8')


def read_kn5(data):
    r = _Reader(data)
    if r.take(6) != b'sc6969':
        raise ValueError('kn5 ではない (先頭が sc6969 でない)')
    k = {'version': r.i32()}
    if k['version'] > 6:
        raise ValueError(f'kn5 のバージョン {k["version"]} は読めない')
    if k['version'] == 6:
        k['extra'] = r.i32()
    k['textures'] = []
    for _ in range(r.i32()):
        active = r.i32()
        name = r.string()
        k['textures'].append({'active': active, 'name': name, 'data': r.take(r.u32())})
    k['materials'] = []
    for _ in range(r.i32()):
        mat = {'name': r.string(), 'shader': r.string(), 'blend': r.u8(), 'alpha_tested': r.u8(),
               'depth': r.i32(), 'props': [], 'maps': []}
        for _ in range(r.i32()):
            mat['props'].append({'name': r.string(), 'a': r.floats(1)[0], 'b': r.floats(2), 'c': r.floats(3),
                                 'd': r.floats(4)})
        for _ in range(r.i32()):
            mat['maps'].append({'name': r.string(), 'slot': r.i32(), 'texture': r.string()})
        k['materials'].append(mat)

    def node():
        n = {'cls': r.i32(), 'name': r.string()}
        count = r.i32()
        n['active'] = r.u8()
        if n['cls'] == 1:
            n['matrix'] = r.floats(16)
        elif n['cls'] == 2:
            n['cast_shadows'], n['visible'], n['transparent'] = r.u8(), r.u8(), r.u8()
            nv = r.u32()
            raw = r.take(44 * nv)
            n['vertices'] = [struct.unpack_from('<11f', raw, 44 * i) for i in range(nv)]
            ni = r.u32()
            n['indices'] = list(struct.unpack(f'<{ni}H', r.take(2 * ni)))
            n['material'], n['layer'] = r.u32(), r.u32()
            n['lod_in'], n['lod_out'] = r.floats(2)
            n['bs_centre'] = r.floats(3)
            n['bs_radius'] = r.floats(1)[0]
            n['renderable'] = r.u8()
        else:
            raise ValueError(f'部品 {n["name"]} の種類 {n["cls"]} (骨のあるメッシュなど) は扱えない')
        n['children'] = [node() for _ in range(count)]
        return n

    k['root'] = node()
    if r.p != len(data):
        raise ValueError(f'kn5 の最後に読めないデータがある ({len(data) - r.p} バイト)')
    return k


def write_kn5(k):
    out = [b'sc6969', struct.pack('<i', k['version'])]
    if k['version'] == 6:
        out.append(struct.pack('<i', k['extra']))

    def string(s):
        b = s.encode('utf-8')
        out.append(struct.pack('<i', len(b)))
        out.append(b)

    out.append(struct.pack('<i', len(k['textures'])))
    for t in k['textures']:
        out.append(struct.pack('<i', t['active']))
        string(t['name'])
        out.append(struct.pack('<I', len(t['data'])))
        out.append(t['data'])
    out.append(struct.pack('<i', len(k['materials'])))
    for mat in k['materials']:
        string(mat['name'])
        string(mat['shader'])
        out.append(struct.pack('<BBi', mat['blend'], mat['alpha_tested'], mat['depth']))
        out.append(struct.pack('<i', len(mat['props'])))
        for p in mat['props']:
            string(p['name'])
            out.append(struct.pack('<10f', p['a'], *p['b'], *p['c'], *p['d']))
        out.append(struct.pack('<i', len(mat['maps'])))
        for mp in mat['maps']:
            string(mp['name'])
            out.append(struct.pack('<i', mp['slot']))
            string(mp['texture'])

    def node(n):
        out.append(struct.pack('<i', n['cls']))
        string(n['name'])
        out.append(struct.pack('<iB', len(n['children']), n['active']))
        if n['cls'] == 1:
            out.append(struct.pack('<16f', *n['matrix']))
        else:
            if len(n['vertices']) > MAX_VERTICES + 1:
                raise ValueError(f'{n["name"]} の点が多すぎる ({len(n["vertices"])})')
            out.append(struct.pack('<BBB', n['cast_shadows'], n['visible'], n['transparent']))
            out.append(struct.pack('<I', len(n['vertices'])))
            out.append(b''.join(struct.pack('<11f', *v) for v in n['vertices']))
            out.append(struct.pack('<I', len(n['indices'])))
            out.append(struct.pack(f'<{len(n["indices"])}H', *n['indices']))
            out.append(struct.pack('<II2f', n['material'], n['layer'], n['lod_in'], n['lod_out']))
            out.append(struct.pack('<4f', *n['bs_centre'], n['bs_radius']))
            out.append(struct.pack('<B', n['renderable']))
        for c in n['children']:
            node(c)

    node(k['root'])
    return b''.join(out)


def walk(n, depth=0):
    yield n, depth
    for c in n['children']:
        yield from walk(c, depth + 1)


# ---------------------------------------------------------------------------
#  行列 (4x4 を 16 個の数で。行ベクトルに右から掛ける: p' = p M。4 行目が位置)

IDENTITY = [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]


def mat_mul(a, b):
    return [sum(a[r * 4 + i] * b[i * 4 + c] for i in range(4)) for r in range(4) for c in range(4)]


def translation(x, y, z):
    return [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, x, y, z, 1.0]


def point(p, mt):
    x, y, z = p
    return (x * mt[0] + y * mt[4] + z * mt[8] + mt[12],
            x * mt[1] + y * mt[5] + z * mt[9] + mt[13],
            x * mt[2] + y * mt[6] + z * mt[10] + mt[14])


def det3(mt):
    a, b, c, d, e, f, g, h, i = mt[0], mt[1], mt[2], mt[4], mt[5], mt[6], mt[8], mt[9], mt[10]
    return a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)


def normal_matrix(mt):
    """法線を写す 3x3 (行列の 3x3 の逆の転置)。行ベクトルに右から掛ける"""
    a, b, c, d, e, f, g, h, i = mt[0], mt[1], mt[2], mt[4], mt[5], mt[6], mt[8], mt[9], mt[10]
    det = det3(mt)
    if abs(det) < 1e-30:
        raise ValueError('大きさ 0 の部品がある')
    inv = [(e * i - f * h) / det, (c * h - b * i) / det, (b * f - c * e) / det,
           (f * g - d * i) / det, (a * i - c * g) / det, (c * d - a * f) / det,
           (d * h - e * g) / det, (b * g - a * h) / det, (a * e - b * d) / det]
    # 逆の転置: n' = n (L^-1)^T
    return [inv[0], inv[3], inv[6], inv[1], inv[4], inv[7], inv[2], inv[5], inv[8]]


def normal(n, nm):
    x, y, z = n
    v = (x * nm[0] + y * nm[3] + z * nm[6], x * nm[1] + y * nm[4] + z * nm[7], x * nm[2] + y * nm[5] + z * nm[8])
    return unit(v)


def unit(v):
    ln = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return (v[0] / ln, v[1] / ln, v[2] / ln) if ln > 0 else (0.0, 1.0, 0.0)


def rotation_only(mt):
    """行列から大きさを取り除いた回転 (各行を長さ 1 にする)"""
    rows = [unit((mt[r * 4], mt[r * 4 + 1], mt[r * 4 + 2])) for r in range(3)]
    return [rows[0][0], rows[0][1], rows[0][2], 0.0, rows[1][0], rows[1][1], rows[1][2], 0.0,
            rows[2][0], rows[2][1], rows[2][2], 0.0, 0.0, 0.0, 0.0, 1.0]


# ---------------------------------------------------------------------------
#  物理のデータ

def physics(data_dir=DATA_DIR):
    car = m.read_ini(os.path.join(data_dir, 'car.ini'))
    susp = m.read_ini(os.path.join(data_dir, 'suspensions.ini'))
    tyres = m.read_ini(os.path.join(data_dir, 'tyres.ini'))
    cols = m.read_ini(os.path.join(data_dir, 'colliders.ini'))
    wb = float(susp['BASIC']['WHEELBASE'])
    cg = float(susp['BASIC']['CG_LOCATION'])
    goff = m.f3(car['BASIC']['GRAPHICS_OFFSET'])
    track_r = float(susp['REAR']['TRACK'])
    width_r = float(tyres['REAR']['WIDTH'])
    # 3 輪: 後輪 1 本を AC の 2 本 (TRACK 2cm) に分けているので、見た目のタイヤの幅は 2 本ぶん
    single_rear = track_r < 2 * width_r
    col = cols['COLLIDER_0']
    centre_y = m.f3(col['CENTRE'])[1]
    size_y = m.f3(col['SIZE'])[1]
    return {
        'wheelbase': wb, 'cg_location': cg, 'graphics_offset': goff,
        # 前の車軸と後ろの車軸の前後の位置 (重心から。+z が前)
        'z_front': (1 - cg) * wb, 'z_rear': -cg * wb,
        'track_f': float(susp['FRONT']['TRACK']), 'track_r': track_r, 'single_rear': single_rear,
        'radius_f': float(tyres['FRONT']['RADIUS']), 'rim_f': float(tyres['FRONT']['RIM_RADIUS']),
        'width_f': float(tyres['FRONT']['WIDTH']),
        'radius_r': float(tyres['REAR']['RADIUS']), 'rim_r': float(tyres['REAR']['RIM_RADIUS']),
        'width_r': width_r * 2 if single_rear else width_r,
        # 床の当たり判定 (colliders.ini) の下の面の、地面からの高さ。モデルの原点は地面にある (GRAPHICS_OFFSET の y)
        'floor_y': centre_y - size_y / 2 - goff[1],
    }


# ---------------------------------------------------------------------------
#  モデルを作り直す

def _world_meshes(k):
    """各メッシュの (メッシュ, 親の目印の名前, 世界の行列, 祖先の名前の一覧)"""
    out = []
    dummies = {}

    def rec(n, mt, ancestors):
        if n['cls'] == 1:
            mt = mat_mul(n['matrix'], mt)
            dummies.setdefault(n['name'], mt)
        else:
            parent = ancestors[-1] if ancestors else ''
            out.append((n, parent, mt, list(ancestors)))
        for c in n['children']:
            rec(c, mt, ancestors + [n['name']])

    rec(k['root'], IDENTITY, [])
    return out, dummies


def _bbox(points):
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    zs = [p[2] for p in points]
    return (min(xs), min(ys), min(zs)), (max(xs), max(ys), max(zs))


def _sphere(points):
    lo, hi = _bbox(points)
    c = tuple((a + b) / 2 for a, b in zip(lo, hi))
    r = max(math.sqrt((p[0] - c[0]) ** 2 + (p[1] - c[1]) ** 2 + (p[2] - c[2]) ** 2) for p in points)
    return list(c), r * 1.0001 + 1e-6


def _mesh_node(src, vertices):
    n = {k: v for k, v in src.items() if k not in ('vertices', 'children')}
    n['vertices'] = vertices
    n['children'] = []
    centre, radius = _sphere([v[:3] for v in vertices])
    n['bs_centre'], n['bs_radius'] = centre, radius
    return n


def _dummy(name, mt, children=()):
    return {'cls': 1, 'name': name, 'active': 1, 'matrix': list(mt), 'children': list(children)}


def _part_name(parent, mesh):
    """部品を包む目印の名前 (ksEditor は部品ごとに同じ名前の目印を作る)。決まった名前の目印なら部品の名前にする"""
    if not parent or parent == 'CAR_ROOT' or parent.startswith(('FBX:', 'WHEEL_', 'SUSP_', 'HUB_', 'DISC_', 'STEER_')):
        return mesh['name']
    return parent


def _is_tyre(name):
    low = name.lower()
    return 'tire' in low or 'tyre' in low


def rebuild(k, phys):
    """kn5 (dict) を作り直して、(新しい kn5, 当たり判定の箱 (重心からの座標), 報告) を返す"""
    meshes, dummies = _world_meshes(k)
    for w in ('WHEEL_LF', 'WHEEL_RF', 'STEER_HR'):
        if w not in dummies:
            raise ValueError(f'目印 {w} がない (Blender で Empty を足して、名前を {w} にする)')
    groups = {w: [] for w in WHEELS}
    steer, susp_parts, body = [], {w: [] for w in WHEELS}, []
    for n, parent, mt, anc in meshes:
        wheel = next((w for w in WHEELS if f'WHEEL_{w}' in anc), None)
        corner = next((w for w in WHEELS if f'SUSP_{w}' in anc or f'HUB_{w}' in anc or f'DISC_{w}' in anc), None)
        if wheel:
            groups[wheel].append((n, parent, mt))
        elif 'STEER_HR' in anc:
            steer.append((n, parent, mt))
        elif corner:
            susp_parts[corner].append((n, parent, mt))
        else:
            body.append((n, parent, mt))
    if not body:
        raise ValueError('車体の部品がない')
    rear = 'LR' if groups['LR'] else 'RR'
    for w in ('LF', 'RF', rear):
        if not any(_is_tyre(n['name']) for n, _p, _m in groups[w]):
            raise ValueError(f'WHEEL_{w} の下にタイヤ (名前に tire か tyre が入った部品) がない')

    def world_points(items):
        pts = []
        for n, _p, mt in items:
            pts += [point(v[:3], mt) for v in n['vertices']]
        return pts

    # 元のモデルのタイヤの中心・大きさ (世界の座標)
    src_wheel = {}
    for w in WHEELS:
        tyre = [it for it in groups[w] if _is_tyre(it[0]['name'])]
        if not tyre:
            continue
        lo, hi = _bbox(world_points(tyre))
        c = tuple((a + b) / 2 for a, b in zip(lo, hi))
        radii = []
        for n, _p, mt in tyre:
            for v in n['vertices']:
                p = point(v[:3], mt)
                radii.append(math.hypot(p[1] - c[1], p[2] - c[2]))
        src_wheel[w] = {'centre': c, 'r_in': min(radii), 'r_out': max(radii), 'width': hi[0] - lo[0], 'lo': lo, 'hi': hi}

    body_lo, body_hi = _bbox(world_points(body))
    ground = min(src_wheel[w]['lo'][1] for w in src_wheel)
    front_z = (src_wheel['LF']['centre'][2] + src_wheel['RF']['centre'][2]) / 2
    if front_z <= src_wheel[rear]['centre'][2]:
        raise ValueError('前輪が後輪より後ろにある (車の前を +Z に向けて書き出す)')
    centre_x = (body_lo[0] + body_hi[0]) / 2
    gx, _gy, gz = phys['graphics_offset']
    # 元の世界の座標 -> 新しいモデルの座標 (原点 = 重心の真下の地面。前の車軸を物理のデータに合わせる)
    shift = (-centre_x - gx, -ground, phys['z_front'] - front_z - gz)

    def moved(p):
        return (p[0] + shift[0], p[1] + shift[1], p[2] + shift[2])

    # 物理のデータのタイヤの中心 (新しいモデルの座標)
    z_f = phys['z_front'] - gz
    z_r = phys['z_rear'] - gz
    new_centre = {
        'LF': (phys['track_f'] / 2 - gx, phys['radius_f'], z_f),
        'RF': (-phys['track_f'] / 2 - gx, phys['radius_f'], z_f),
        'LR': (phys['track_r'] / 2 - gx, phys['radius_r'], z_r),
        'RR': (-phys['track_r'] / 2 - gx, phys['radius_r'], z_r),
    }
    size = {w: (phys['radius_f'], phys['rim_f'], phys['width_f']) if w in ('LF', 'RF')
            else (phys['radius_r'], phys['rim_r'], phys['width_r']) for w in WHEELS}

    report = {'shift': shift, 'src_wheel': src_wheel, 'new_centre': new_centre, 'groups': {}}
    children = []

    # 車体: 形はそのまま、点を新しい座標に焼き込む
    for n, parent, mt in body:
        nm = normal_matrix(mt)
        verts = [moved(point(v[:3], mt)) + normal(v[3:6], nm) + tuple(v[6:8]) + tuple(v[8:11]) for v in n['vertices']]
        children.append(_dummy(_part_name(parent, n), IDENTITY, [_mesh_node(n, verts)]))

    # タイヤとホイール
    for w in WHEELS:
        cx, cy, cz = new_centre[w]
        wheel_children = []
        if groups[w]:
            sw = src_wheel[w]
            r_out, r_in, width = size[w]
            c = sw['centre']
            k_rad = (r_out - r_in) / (sw['r_out'] - sw['r_in'])
            k_rim = r_in / sw['r_in']
            k_ax = width / sw['width']
            for n, parent, mt in groups[w]:
                tyre = _is_tyre(n['name'])
                nm = normal_matrix(mt)
                verts = []
                for v in n['vertices']:
                    p = point(v[:3], mt)
                    nx, ny, nz = normal(v[3:6], nm)
                    a, dy, dz = p[0] - c[0], p[1] - c[1], p[2] - c[2]
                    rho = math.hypot(dy, dz)
                    if tyre:
                        rho2 = r_in + (rho - sw['r_in']) * k_rad
                        d_rho = k_rad
                    else:
                        rho2 = rho * k_rim
                        d_rho = k_rim
                    if rho > 1e-9:
                        uy, uz = dy / rho, dz / rho
                        # 法線: 軸の向き・半径の向き・回る向きに分けて、伸ばした分の逆を掛ける
                        n_r = ny * uy + nz * uz
                        n_t = -ny * uz + nz * uy
                        n_r /= d_rho
                        n_t *= rho / rho2
                        nrm = unit((nx / k_ax, n_r * uy - n_t * uz, n_r * uz + n_t * uy))
                        q = (a * k_ax, uy * rho2, uz * rho2)
                    else:
                        nrm = unit((nx / k_ax, ny / d_rho, nz / d_rho))
                        q = (a * k_ax, 0.0, 0.0)
                    verts.append(q + nrm + tuple(v[6:8]) + tuple(v[8:11]))
                wheel_children.append(_dummy(_part_name(parent, n), IDENTITY, [_mesh_node(n, verts)]))
            report['groups'][w] = {'k_rad': k_rad, 'k_rim': k_rim, 'k_ax': k_ax}
        children.append(_dummy(f'WHEEL_{w}', translation(cx, cy, cz), wheel_children))

    # SUSP_xx (タイヤといっしょに動くが回らない)。元のモデルで SUSP・HUB・DISC の下にあった部品もここへ
    for w in WHEELS:
        cx, cy, cz = new_centre[w]
        parts = []
        if susp_parts[w]:
            old = src_wheel.get(w, src_wheel[rear])['centre']
            for n, parent, mt in susp_parts[w]:
                nm = normal_matrix(mt)
                verts = []
                for v in n['vertices']:
                    p = point(v[:3], mt)
                    verts.append((p[0] - old[0], p[1] - old[1], p[2] - old[2]) + normal(v[3:6], nm)
                                 + tuple(v[6:8]) + tuple(v[8:11]))
                parts.append(_dummy(_part_name(parent, n), IDENTITY, [_mesh_node(n, verts)]))
        children.append(_dummy(f'SUSP_{w}', translation(cx, cy, cz), parts))
    # HUB_xx・DISC_xx は、元のモデルにあれば空の目印として残す (中身は SUSP_xx へ)
    for prefix in ('HUB', 'DISC'):
        for w in WHEELS:
            if f'{prefix}_{w}' in dummies:
                children.append(_dummy(f'{prefix}_{w}', translation(*new_centre[w])))

    # ハンドル: 回る軸の向きは元のまま (STEER_HR の Z のまわりに回る)、大きさは焼き込む
    smt = dummies['STEER_HR']
    rot = rotation_only(smt)
    spos = moved((smt[12], smt[13], smt[14]))
    rot_t = [rot[0], rot[4], rot[8], 0.0, rot[1], rot[5], rot[9], 0.0, rot[2], rot[6], rot[10], 0.0, 0.0, 0.0, 0.0, 1.0]
    steer_children = []
    for n, parent, mt in steer:
        nm = normal_matrix(mt)
        verts = []
        for v in n['vertices']:
            p = moved(point(v[:3], mt))
            q = point((p[0] - spos[0], p[1] - spos[1], p[2] - spos[2]), rot_t)
            nrm = normal(normal(v[3:6], nm), [rot_t[0], rot_t[1], rot_t[2], rot_t[4], rot_t[5], rot_t[6],
                                               rot_t[8], rot_t[9], rot_t[10]])
            verts.append(q + nrm + tuple(v[6:8]) + tuple(v[8:11]))
        steer_children.append(_dummy(_part_name(parent, n), IDENTITY, [_mesh_node(n, verts)]))
    steer_mt = rot[:12] + [spos[0], spos[1], spos[2], 1.0]
    children.append(_dummy('STEER_HR', steer_mt, steer_children))
    report['steer'] = spos

    # ほかの空の目印 (COCKPIT_HR など) は、原点に大きさ 1 で残す
    used = {c['name'] for c in children}
    for name in dummies:
        if name in used or name in ('CAR_ROOT', k['root']['name']) or name.startswith(('WHEEL_', 'SUSP_', 'HUB_', 'DISC_')):
            continue
        if name == 'STEER_HR' or any(name == p for _nn, p, _m, _a in meshes):
            continue
        children.append(_dummy(name, IDENTITY))
        used.add(name)

    car_root = _dummy('CAR_ROOT', IDENTITY, children)
    root = _dummy(k['root']['name'], IDENTITY, [car_root])
    new = {'version': k['version'], 'textures': k['textures'], 'materials': k['materials'], 'root': root}
    if 'extra' in k:
        new['extra'] = k['extra']

    # 当たり判定の箱 (車体とタイヤを囲む。下の面は床の当たり判定と同じ高さ)
    lo_b, hi_b = _bbox([moved(point(v[:3], mt)) for n, _p, mt in body for v in n['vertices']])
    x_half = max(abs(lo_b[0] + gx), abs(hi_b[0] + gx))
    for w in ('LF', 'RF', rear):
        x_half = max(x_half, abs(new_centre[w][0] + gx) + size[w][2] / 2)
    top = max(hi_b[1], max(new_centre[w][1] + size[w][0] for w in ('LF', 'RF', rear)))
    z_lo = min(lo_b[2], new_centre[rear][2] - size[rear][0])
    z_hi = max(hi_b[2], z_f + phys['radius_f'])
    gy = phys['graphics_offset'][1]
    box = ((-x_half, phys['floor_y'] + gy, z_lo + gz), (x_half, top + gy, z_hi + gz))
    report['body'] = (lo_b, hi_b)
    report['box'] = box
    return new, box, report


def collider_kn5(box, template=None):
    """当たり判定の kn5 (箱 1 つ)。形は ksEditor で作ったものに合わせる"""
    (x0, y0, z0), (x1, y1, z1) = box
    faces = [  # 外向きの法線と、外から見て左回りの 4 つの角
        ((1, 0, 0), [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)]),
        ((-1, 0, 0), [(x0, y0, z1), (x0, y1, z1), (x0, y1, z0), (x0, y0, z0)]),
        ((0, 1, 0), [(x0, y1, z0), (x0, y1, z1), (x1, y1, z1), (x1, y1, z0)]),
        ((0, -1, 0), [(x0, y0, z1), (x0, y0, z0), (x1, y0, z0), (x1, y0, z1)]),
        ((0, 0, 1), [(x1, y0, z1), (x1, y1, z1), (x0, y1, z1), (x0, y0, z1)]),
        ((0, 0, -1), [(x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0)]),
    ]
    verts, idx = [], []
    for nrm, corners in faces:
        base = len(verts)
        for p in corners:
            verts.append(tuple(map(float, p)) + tuple(map(float, nrm)) + (0.0, 0.0) + DEFAULT_TANGENT)
        a, b, c, d = base, base + 1, base + 2, base + 3
        # 外向きの法線と、(b - a) x (c - a) が同じ向きになる並び (ksEditor の kn5 と同じ)
        for tri in ((a, b, c), (a, c, d)):
            p0, p1, p2 = (verts[i][:3] for i in tri)
            e1 = [p1[j] - p0[j] for j in range(3)]
            e2 = [p2[j] - p0[j] for j in range(3)]
            cr = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
            if sum(cr[j] * nrm[j] for j in range(3)) < 0:
                tri = (tri[0], tri[2], tri[1])
            idx += list(tri)
    mesh_src = {'cls': 2, 'name': 'polymsh1', 'active': 1, 'cast_shadows': 1, 'visible': 1, 'transparent': 0,
                'indices': idx, 'material': 0, 'layer': 0, 'lod_in': 0.0, 'lod_out': 0.0, 'renderable': 1}
    k = {'version': 6, 'extra': 0, 'textures': [],
         'materials': [{'name': 'CAR_chassis', 'shader': 'GL', 'blend': 0, 'alpha_tested': 0, 'depth': 0,
                        'props': [], 'maps': []}]}
    root_name, mesh_dummy = 'FBX: collider.fbx', 'polymsh1'
    if template:
        meshes = [n for n, _d in walk(template['root']) if n['cls'] == 2]
        if len(meshes) == 1:
            src = meshes[0]
            mesh_src.update({key: src[key] for key in ('name', 'active', 'cast_shadows', 'visible', 'transparent',
                                                      'material', 'layer', 'lod_in', 'lod_out', 'renderable')})
            k = {key: template[key] for key in ('version', 'extra', 'textures', 'materials') if key in template}
            root_name = template['root']['name']
            mesh_dummy = next((n['name'] for n, _d in walk(template['root'])
                               if n['cls'] == 1 and src in n['children']), mesh_dummy)
    mesh = _mesh_node(mesh_src, verts)
    k['root'] = _dummy(root_name, IDENTITY, [_dummy(mesh_dummy, IDENTITY, [mesh])])
    return k


# ---------------------------------------------------------------------------
#  確かめる

def check_model(k, phys):
    """作った kn5 を確かめる。問題の一覧を返す (空なら問題なし)"""
    problems = []
    names = {}
    for n, depth in walk(k['root']):
        names.setdefault(n['name'], []).append((n, depth))
        if n['cls'] == 2:
            nv = len(n['vertices'])
            if nv > MAX_VERTICES + 1:
                problems.append(f'{n["name"]}: 点が {nv} 個 (65,536 個まで)')
            if n['indices'] and max(n['indices']) >= nv:
                problems.append(f'{n["name"]}: 点の番号が点の数を超える')
            if len(n['indices']) % 3:
                problems.append(f'{n["name"]}: 三角形の点の数が 3 の倍数でない')
            if not all(math.isfinite(x) for v in n['vertices'] for x in v):
                problems.append(f'{n["name"]}: 数でない値がある')
            c, r = n['bs_centre'], n['bs_radius']
            far = max(math.dist(v[:3], c) for v in n['vertices'])
            if far > r * 1.001 + 1e-5:
                problems.append(f'{n["name"]}: 囲む球が点を囲んでいない')
            if n['material'] >= len(k['materials']):
                problems.append(f'{n["name"]}: 材質の番号がない')
    for w in WHEELS:
        for prefix in ('WHEEL', 'SUSP'):
            found = names.get(f'{prefix}_{w}', [])
            if len(found) != 1:
                problems.append(f'目印 {prefix}_{w} が 1 つでない ({len(found)} 個)')
                continue
            n, depth = found[0]
            mt = n['matrix']
            if depth != 2 or any(abs(mt[i] - IDENTITY[i]) > 1e-6 for i in range(12)):
                problems.append(f'{prefix}_{w} が CAR_ROOT のすぐ下で回転・大きさなしになっていない')
    for n, depth in walk(k['root']):
        if n['cls'] == 1 and n['name'] not in ('STEER_HR',):
            mt = n['matrix']
            if any(abs(mt[i] - IDENTITY[i]) > 1e-6 for i in range(12)):
                problems.append(f'目印 {n["name"]} に回転か大きさが残っている')
    st = names.get('STEER_HR', [])
    if len(st) != 1 or abs(abs(det3(st[0][0]['matrix'])) - 1) > 1e-4:
        problems.append('STEER_HR が 1 つで、大きさ 1 になっていない')
    # タイヤの大きさ
    for w, (r_out, r_in, width) in (('LF', (phys['radius_f'], phys['rim_f'], phys['width_f'])),
                                     ('RF', (phys['radius_f'], phys['rim_f'], phys['width_f'])),
                                     ('LR', (phys['radius_r'], phys['rim_r'], phys['width_r'])),
                                     ('RR', (phys['radius_r'], phys['rim_r'], phys['width_r']))):
        node = names.get(f'WHEEL_{w}', [(None, 0)])[0][0]
        if not node:
            continue
        tyres = [mm for mm, _d in walk(node) if mm['cls'] == 2 and _is_tyre(mm['name'])]
        if not tyres:
            continue
        pts = [v[:3] for t in tyres for v in t['vertices']]
        rad = [math.hypot(p[1], p[2]) for p in pts]
        xs = [p[0] for p in pts]
        if abs(max(rad) - r_out) > 0.001 or abs(min(rad) - r_in) > 0.001 or abs(max(xs) - min(xs) - width) > 0.001:
            problems.append(f'WHEEL_{w} のタイヤの大きさが物理のデータと違う '
                            f'(半径 {min(rad):.4f}〜{max(rad):.4f}m、幅 {max(xs) - min(xs):.4f}m)')
    return problems


def info(k):
    meshes, _ = _world_meshes(k)
    print(f'kn5 のバージョン {k["version"]}、絵 {len(k["textures"])} 枚、材質 {len(k["materials"])} 個')
    for t in k['textures']:
        print(f'  絵 {t["name"]} ({len(t["data"])} バイト)')
    for mat in k['materials']:
        maps = ', '.join(f'{mp["name"]}={mp["texture"]}' for mp in mat['maps'])
        print(f'  材質 {mat["name"]}: {mat["shader"]} {maps}')
    for n, depth in walk(k['root']):
        ind = '  ' * depth
        if n['cls'] == 1:
            mt = n['matrix']
            sc = math.copysign(abs(det3(mt)) ** (1 / 3), det3(mt))
            print(f'{ind}{n["name"]}  位置 ({mt[12]:.3f}, {mt[13]:.3f}, {mt[14]:.3f})  大きさ {sc:.4g}')
        else:
            print(f'{ind}{n["name"]}  [メッシュ] 点 {len(n["vertices"])}、三角形 {len(n["indices"]) // 3}、'
                  f'材質 {k["materials"][n["material"]]["name"]}')
    print('部品の世界の位置 (m):')
    for n, parent, mt, _anc in meshes:
        lo, hi = _bbox([point(v[:3], mt) for v in n['vertices']])
        print(f'  {n["name"]:14s} x {lo[0]:.3f}..{hi[0]:.3f}  y {lo[1]:.3f}..{hi[1]:.3f}  z {lo[2]:.3f}..{hi[2]:.3f}')


def main():
    ap = argparse.ArgumentParser(description='チームの 3D モデル (kn5) を、物理のデータに合わせて作り直す')
    ap.add_argument('--src', help='ksEditor で作った車体の kn5')
    ap.add_argument('--collider', help='ksEditor で作った当たり判定の kn5 (形を合わせるだけ。中の箱は作り直す)')
    ap.add_argument('--out', default=OUT_DIR, help='書き出すフォルダ (省略すると リポジトリの model/)')
    ap.add_argument('--data', default=DATA_DIR, help='物理のデータのフォルダ (省略すると content/cars/ene1_kv40/data)')
    ap.add_argument('--info', metavar='KN5', help='kn5 の中身を表示するだけ')
    args = ap.parse_args()

    if args.info:
        info(read_kn5(open(args.info, 'rb').read()))
        return 0
    if not args.src:
        ap.error('--src で車体の kn5 を指定してください')
    phys = physics(args.data)
    src = read_kn5(open(args.src, 'rb').read())
    new, box, rep = rebuild(src, phys)
    template = read_kn5(open(args.collider, 'rb').read()) if args.collider else None
    col = collider_kn5(box, template)

    car_bytes = write_kn5(new)
    col_bytes = write_kn5(col)
    # 書いたものを読み直して確かめる
    problems = check_model(read_kn5(car_bytes), phys)
    read_kn5(col_bytes)
    if problems:
        for p in problems:
            print('NG ' + p)
        raise SystemExit('作った kn5 に問題があるので、書き出しませんでした')

    os.makedirs(args.out, exist_ok=True)
    car_path = os.path.join(args.out, f'{CAR_ID}.kn5')
    col_path = os.path.join(args.out, 'collider.kn5')
    with open(car_path, 'wb') as f:
        f.write(car_bytes)
    with open(col_path, 'wb') as f:
        f.write(col_bytes)

    sx, sy, sz = rep['shift']
    print(f'物理のデータ: ホイールベース {phys["wheelbase"]}m、トレッド {phys["track_f"]}m、'
          f'タイヤの直径 {phys["radius_f"] * 2:.2f}m (幅 {phys["width_f"] * 1000:.0f}mm)')
    print(f'車体を動かした量: 左右 {sx * 100:+.1f}cm、上下 {sy * 100:+.1f}cm、前後 {sz * 100:+.1f}cm '
          '(前の車軸を物理のデータに合わせた)')
    for w in WHEELS:
        if w not in rep['src_wheel']:
            continue
        s = rep['src_wheel'][w]
        c = rep['new_centre'][w]
        old = (s['centre'][0] + sx, s['centre'][2] + sz)
        print(f'  {w}: タイヤの直径 {s["r_out"] * 2:.3f}m -> {phys["radius_f" if w[1] == "F" else "radius_r"] * 2:.3f}m、'
              f'中心 (左右 {old[0]:+.3f}, 前後 {old[1]:+.3f}) -> ({c[0]:+.3f}, {c[2]:+.3f})')
    (lx, ly, lz), (hx, hy, hz) = rep['body']
    print(f'車体: 長さ {hz - lz:.3f}m (前後 {lz:+.3f}〜{hz:+.3f})、幅 {hx - lx:.3f}m、高さ {ly:.3f}〜{hy:.3f}m')
    (bx0, by0, bz0), (bx1, by1, bz1) = rep['box']
    print(f'当たり判定の箱 (重心から): 左右 {bx0:+.3f}〜{bx1:+.3f}、上下 {by0:+.3f}〜{by1:+.3f}、前後 {bz0:+.3f}〜{bz1:+.3f}')
    print(f'書きました: {car_path} ({len(car_bytes)} バイト)、{col_path} ({len(col_bytes)} バイト)')
    return 0


if __name__ == '__main__':
    m.safe_output()
    sys.exit(main())
