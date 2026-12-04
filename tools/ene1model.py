"""Ene-1 の車のモデル（Assetto Corsa の car mod を作る・確かめるときに使う共通の部品）

中身:
  - 鈴鹿サーキットのコース（標高・シケイン）
  - モーター M1048・電池・コントローラーのモデル
  - 鈴鹿シミュの走行計算 (simulate)
  - Assetto Corsa と同じ式で、作ったデータを 1 次元で走らせる計算 (ac_simulate)
  - Assetto Corsa の ini / lut の読み取り

コース・モーター・電池・走行計算は、guri0311/ene1 リポジトリの
tools/suzuka_sim/suzuka-sim.js（2026-12-01 のブランチ ccr-f11b86e6-2r19xw。可変界磁 7 段は実験の値・電圧の計算を式で解く・
走りながら 24V と 48V を切り替える switch48）を Python に書き直したもの。
値やしくみを変えるときは、まず向こうを直し、こちらを合わせる（向こうが元）。

Assetto Corsa の式（エンジンのトルク・転がり抵抗・空気抵抗・空気の密度・燃料の減り方など）は、
AC の物理を読み解いて書き直した公開のコード（projectd-core）で確かめた。
"""

import math
import os
import sys


def safe_output():
    """Windows のコンソールなど、日本語を書けない出力先でも止まらないようにする (書けない文字は ? にする)"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors='replace')
        except (AttributeError, ValueError):
            pass

G = 9.81
LAP_M = 5807

# ---------------------------------------------------------------------------
#  コース (2026 KV-40 特別規則 付則1 の ELEVATION 図から。suzuka-sim.js と同じ値)
ELEVATION_RAW = [
    (0, 29.2), (50, 28.9), (100, 27.7), (150, 26.3), (200, 24.9), (250, 23.6), (300, 22.2), (350, 21.0),
    (400, 18.9), (450, 17.9), (500, 17.8), (550, 18.8), (600, 20.3), (650, 20.9), (700, 21.7), (750, 22.5),
    (800, 23.4), (850, 24.6), (900, 26.4), (950, 28.4), (1000, 31.3), (1050, 33.0), (1100, 35.3), (1150, 37.6),
    (1200, 39.2), (1250, 39.4), (1300, 38.9), (1350, 37.8), (1400, 38.1), (1450, 41.0), (1500, 44.3), (1550, 47.7),
    (1600, 50.7), (1650, 51.8), (1700, 51.8), (1750, 51.1), (1800, 50.8), (1850, 50.0), (1900, 49.2), (1950, 48.7),
    (2000, 48.0), (2050, 46.8), (2100, 45.4), (2150, 44.2), (2200, 43.8), (2250, 43.8), (2300, 43.8), (2350, 44.2),
    (2400, 45.6), (2450, 47.9), (2500, 50.6), (2550, 52.7), (2600, 54.8), (2650, 55.7), (2700, 56.1), (2750, 56.5),
    (2800, 56.8), (2850, 57.2), (2900, 57.5), (2950, 57.6), (3000, 56.9), (3050, 55.2), (3100, 53.1), (3150, 52.4),
    (3200, 53.3), (3250, 54.9), (3300, 56.1), (3350, 57.0), (3400, 57.6), (3450, 58.0), (3500, 58.0), (3550, 58.0),
    (3600, 58.0), (3650, 58.0), (3700, 57.8), (3750, 56.2), (3800, 53.1), (3850, 48.9), (3900, 46.1), (3950, 44.6),
    (4000, 44.5), (4050, 45.3), (4100, 46.5), (4150, 47.7), (4200, 48.8), (4250, 49.2), (4300, 49.4), (4350, 49.5),
    (4400, 49.7), (4450, 49.8), (4500, 50.0), (4550, 50.1), (4600, 50.2), (4650, 50.4), (4700, 50.6), (4750, 50.7),
    (4800, 50.9), (4850, 51.6), (4900, 52.4), (4950, 53.2), (5000, 54.0), (5050, 54.8), (5100, 55.2), (5150, 54.2),
    (5200, 53.1), (5250, 51.2), (5300, 47.5), (5350, 44.4), (5400, 42.0), (5450, 40.8), (5500, 38.8), (5550, 37.4),
    (5600, 36.0), (5650, 34.6), (5700, 33.2), (5750, 31.7), (5800, 30.6), (5807, 30.5),
]
# 読み取りのずれ (1 周で 1.3m) を距離に比例して戻し、1 周で同じ高さにする
_DRIFT = ELEVATION_RAW[-1][1] - ELEVATION_RAW[0][1]
ELEVATION = [(m, round(z - _DRIFT * m / LAP_M, 2)) for m, z in ELEVATION_RAW]

# シケイン (R9.5 から R20 まで) の範囲 [m]
CHICANE = (5095, 5167)

# カーブ: 図の Curve Radius の範囲 [m] と半径 [m] (suzuka-sim.js の CORNERS と同じ)
CORNERS = [
    (353, 454, 100, '1コーナー'), (487, 621, 60, '2コーナー'), (783, 852, 70, 'S字'), (880, 971, 70, 'S字'),
    (1044, 1139, 75, 'S字'), (1190, 1295, 85, 'S字'), (1295, 1341, 70, 'S字'), (1410, 1521, 77.5, '逆バンク'),
    (1556, 1661, 210, 'ダンロップ'), (1678, 1728, 130, 'ダンロップ'), (1748, 1842, 200, 'ダンロップ'),
    (1995, 2012, 15, 'デグナー 1 つ目'), (2147, 2184, 25, 'デグナー 2 つ目'), (2453, 2519, 110, 'ヘアピン手前'),
    (2601, 2659, 20, 'ヘアピン'), (2795, 2869, 200, '200R'), (2871, 2933, 120, '200R'), (2965, 3109, 300, '200R'),
    (3150, 3345, 250, 'スプーン手前'), (3483, 3547, 60, 'スプーン'), (3547, 3634, 200, 'スプーン'),
    (3634, 3725, 60, 'スプーン'), (3725, 3757, 100, 'スプーン'), (3757, 3814, 200, 'スプーン'),
    (3862, 4186, 1000, 'バックストレート'), (4653, 4704, 85, '130R'), (4713, 4876, 340, '130R'),
    (5033, 5095, 250, 'シケイン手前'), (5095, 5107, 9.5, 'シケイン'), (5140, 5167, 20, 'シケイン'),
    (5198, 5313, 115, '最終コーナー'), (5317, 5452, 250, '最終コーナー'),
]


def interp(table, x):
    """表 [(x, y), ...] を直線でつなぐ。範囲の外は端の値（AC の lut と同じ）"""
    if x <= table[0][0]:
        return table[0][1]
    for k in range(1, len(table)):
        if x <= table[k][0]:
            x0, y0 = table[k - 1]
            x1, y1 = table[k]
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return table[-1][1]


def wrap(d):
    return ((d % LAP_M) + LAP_M) % LAP_M


def elevation_at(d):
    return interp(ELEVATION, wrap(d))


def grade_at(d):
    return (elevation_at(d + 2) - elevation_at(d - 2)) / 4


# ---------------------------------------------------------------------------
#  モーター M1048 (24V 仕様) — メーカーの特性図から (suzuka-sim.js の MOTOR と同じ)
#   回転数: 無負荷 1780rpm、電流 1A ごとに 9.18rpm 下がる (24V)
#   効率: 1A で約 55%、2A で約 77%、4A で約 87%、13A 付近で最大 約 91.5%、25A で約 89.5%
#   可変界磁はドライバーが 0 段 (弱めない) 〜 6 段の 7 段で切り替える (チーム)。段ごとの強さは下の FIELD_TEST
class _Motor:
    v_ref = 24.0
    nl_rpm = 1780.0
    droop_rpm_per_a = 9.18
    w_ref = nl_rpm * 2 * math.pi / 60          # 無負荷の角速度 [rad/s]
    ke = v_ref / w_ref                         # 逆起電力定数 = トルク定数 [V*s/rad = N*m/A]
    r_droop = droop_rpm_per_a * 2 * math.pi / 60 * ke   # 回転数の下がり方から求めた内部の電圧降下 [ohm]
    r_copper = 0.08                            # 銅損 [ohm] (効率の曲線に合わせた値)
    p_no_load = 10.0                           # 無負荷の損失 [W] (24V・無負荷の回転数で)
    i_fric = p_no_load / (w_ref * ke)          # 摩擦の電流 [A]


MOTOR = _Motor()

# ---------------------------------------------------------------------------
#  可変界磁の実験 (チーム、2026-12-01。suzuka-sim.js の FIELD_TEST と同じ)
#   スプロケット 20T → 60T、後輪を浮かせて空転させ (無負荷)、アクセル (ポテンショメータ) 100% で、界磁の段ごとに
#   電池の電圧と速さを読んだ。段は 0 (弱めない) 〜 6 の 7 段。(電池の電圧 V, 速さ km/h)
#   走る前の電池の電圧は 24V で 28.6V、48V で 58V
FIELD_TEST = {
    'gearRatio': 60 / 20,
    'tireDiameterM': 0.348,   # 速さはこの外径 (IRC EC-R 14 インチ) で出したとする (チーム: サイコンを IRC EC-R 14 インチに合わせて測った)
    'v24': [(27.05, 47.5), (26.96, 49.9), (26.91, 51.2), (26.86, 53.2), (26.81, 54.3), (26.73, 57.7), (26.63, 63.3)],
    'v48': [(53.08, 95.4), (52.78, 96.8), (52.44, 100.1), (52.17, 103.2), (51.67, 108.8), (50.89, 116.3), (49.30, 128.4)],
}
MAX_DUTY = 0.98   # コントローラーが出せる電圧の割合 (見積もり)


def field_from_test(rows):
    """段ごとの界磁 k (特性図の界磁 = 1 に対する割合)。このモデルで無負荷・全開のとき
    (逆起電力 = 電池の電圧 x デューティ - 内部の電圧降下 x 摩擦の電流) に、実験と同じ速さになる k"""
    out = []
    for volt, kmh in rows:
        w = kmh / 3.6 / (FIELD_TEST['tireDiameterM'] / 2) * FIELD_TEST['gearRatio']   # モーターの角速度 [rad/s]
        out.append(round((MAX_DUTY * volt - MOTOR.r_droop * MOTOR.i_fric) / (MOTOR.ke * w), 4))
    return out


# 24V: 0.9033 … 0.6673 (0 段でも特性図より約 11% 速く回る。6 段で 0 段の約 1.35 倍)、48V: 0.8834 … 0.6096
FIELD = {'v24': field_from_test(FIELD_TEST['v24']), 'v48': field_from_test(FIELD_TEST['v48'])}

# ニッケル水素電池 1 本の開放電圧 [V] (放電した割合 → 電圧)。エネループの放電特性の形に合わせた近似。
# 最初の点 (満充電) は fullCellV で置き換える
OCV = [(0, 1.36), (0.05, 1.30), (0.2, 1.27), (0.5, 1.24), (0.8, 1.20), (0.9, 1.16), (0.95, 1.10),
       (1, 1.0), (1.04, 0.8), (1.08, 0.5)]

# 鈴鹿シミュの既定の値 (suzuka-sim.js の DEFAULTS のうち、ここで使うもの)
SIM_DEFAULTS = {
    'massKg': 70.0, 'crr': 0.003, 'cdA': 0.05, 'airDensity': 1.2,
    'tireDiameterM': 0.348, 'gearRatio': 60 / 20, 'chainEff': 0.97, 'ctrlEff': 0.97,
    'motorMaxA': 50.0, 'maxDuty': MAX_DUTY, 'fieldRatios': FIELD['v24'], 'fieldSteps': 7, 'fieldLoss': 0.0,
    'motorDragWhenCoasting': True,
    'series': 20, 'parallel': 2, 'fullCellV': 1.43, 'cellMah': 1900.0, 'cellOhm': 0.020, 'cutoffCellV': 0.95,
    'maxCurrentA': 10.0,
    'breakerA': 10.0, 'breakerHeatS': 26.4, 'breakerCoolS': 30.0, 'breakerResetS': 60.0,
    'switch48': None, 'switch48Down': 35.0,
    'boostA': None, 'boostGrade': 0.02, 'boostHeatMax': 0.8,
    'downhillA': None, 'downhillGrade': -0.01,
    'cruiseKmh': 120.0, 'accel': 1.0, 'brakeDecel': 2.5, 'chicaneKmh': 40.0,
    'holdOnClimb': True, 'coastBelowGrade': None,
    'attacks': 3, 'flyingStartKmh': 0.0, 'waitS': 120.0, 'dt': 0.05,
    # ここで足したもの: 電池の開放電圧をこの使った割合 (0〜1) に固定する (None なら固定しない)。
    # AC のモーターの力は 1 つの電圧でしか作れないので、それと同じ条件で比べるときに使う
    'freezeBatteryAt': None,
    # ここで足したもの: 48V に切り替えたときに使う界磁の段の番号の一覧 (None なら 0〜6 段すべて)。
    # AC で可変界磁をギアにしたとき (build_car.py の fieldGears = 1)、48V のギアは gears48Steps の段だけなので、
    # それと同じ条件で比べるときに使う
    'steps48': None,
}


class Battery:
    def __init__(self, p):
        self.cap_ah = p['cellMah'] * p['parallel'] / 1000
        self.r = p['cellOhm'] * p['series'] / p['parallel']
        self.series = p['series']
        self.freeze = p.get('freezeBatteryAt')
        self.table = [(0, p['fullCellV'])] + OCV[1:]

    def ocv(self, used_ah):
        frac = used_ah / self.cap_ah if self.freeze is None else self.freeze
        return self.series * interp(self.table, min(1.08, frac))


def field_list(p):
    """使う界磁の段 (0 段から fieldSteps 段ぶん)"""
    return list(p['fieldRatios'][:max(1, int(round(p['fieldSteps'])))])


def params_48v(p):
    """走りながら切り替えるときの 48V の組み方 (40 本直列。界磁の段は 48V の実験の値。suzuka-sim.js の packModes と同じ)。
    steps48 があれば、48V ではその段だけを使う (ここで足したもの。drive() の step は、その一覧の中の番号になる)"""
    steps = p.get('steps48')
    if steps is not None:
        ratios = [FIELD['v48'][int(s)] for s in steps]
        return dict(p, series=40, parallel=1, fieldRatios=ratios, fieldSteps=len(ratios))
    return dict(p, series=40, parallel=1, fieldRatios=FIELD['v48'])


def drive_switch(f_want, v, used_ah, modes, p0, cap_a):
    """切り替えるとき ('best') の駆動: 24V で欲しい力が出なければ 48V (力の大きい方)。
    戻り値は drive() の結果・使った組み方の番号・24V の組み方に直した電池の電流"""
    best = None
    for mi, (_name, pm, bm) in enumerate(modes):
        r = drive(f_want, v, used_ah * pm['parallel'] / p0, bm, pm, cap_a * pm['parallel'] / p0)
        if best is None or r['force'] > best[0]['force'] + 1e-6:
            best = (r, mi)
        if r['force'] >= f_want - 1e-6:
            break
    r, mi = best
    return r, mi, r['ib'] * p0 / modes[mi][1]['parallel']


def pack_modes(p):
    """電池の組み方の一覧 [(名前, 値, Battery)]。switch48 があれば 24V と 48V の 2 つ"""
    modes = [(f"{round(p['series'] * 1.2)}V", p, Battery(p))]
    if p.get('switch48') is None:
        return modes
    if p['series'] != 20 or p['parallel'] != 2:
        raise ValueError('switch48 は 24V (20 本直列 x 2 並列) の組み方から使う')
    p48 = params_48v(p)
    return modes + [('48V', p48, Battery(p48))]


def drive(f_want, v, used_ah, bat, p, cap_a):
    """欲しいタイヤの力 f_want [N]、速さ v [m/s] のときの、実際の力・電池の電流・モーター電流・界磁。
    suzuka-sim.js の drive() と同じ。界磁の段 k (特性図の界磁 = 1 に対する割合) は、いちばん大きな力が出るものを選ぶ
    (ドライバーがすぐに切り替える)。欲しい力が出るなら、いちばん強い界磁のままにする。
    モーター電流は「欲しい電流」「電池の電流の上限」「電圧の上限」のいちばん小さいもの。電池の電圧は電流で
    下がるので、上限は電池の式と合わせて式で解く"""
    rw = p['tireDiameterM'] / 2
    w = max(v / rw * p['gearRatio'], 1e-3)
    ocv = bat.ocv(used_ah)
    v_cut = p['cutoffCellV'] * p['series']
    R = bat.r
    eta = p['ctrlEff']
    to_torque = rw / (p['gearRatio'] * p['chainEff'])
    ib_cap = min(cap_a, max(0.0, (ocv - v_cut) / R))
    ks = field_list(p)
    best = {'force': 0.0, 'ib': 0.0, 'vb': ocv, 'im': 0.0, 'k': ks[0], 'step': 0}
    for s, k in enumerate(ks):
        ke = MOTOR.ke * k
        rc = MOTOR.r_copper * (1 + p['fieldLoss'] * (1 - k / ks[0]))
        # 無負荷の損失 (おもに鉄損) は界磁が弱いほど小さい: 引きずりのトルクも k 倍 (摩擦の電流は変わらない。見積もり)
        i_f = MOTOR.i_fric
        e = ke * w
        d = p['maxDuty']
        r = MOTOR.r_droop
        im_want = min(f_want * to_torque / ke + i_f, p['motorMaxA'])
        # 電池の電流の上限: rc*i^2 + e*i = ib_cap*(ocv - R*ib_cap)*eta
        c = ib_cap * (ocv - R * ib_cap) * eta
        im_cur = (-e + math.sqrt(e * e + 4 * rc * c)) / (2 * rc)
        # 電圧の上限: i = (d*V - e)/r と 電池 V*(ocv - V)/R*eta = e*i + rc*i^2 を合わせた V の 2 次式 (大きい方の解)
        qa = -eta / R - rc * d * d / (r * r)
        qb = eta * ocv / R - e * d / r + 2 * rc * d * e / (r * r)
        qc = e * e / r - rc * e * e / (r * r)
        disc = qb * qb - 4 * qa * qc
        im_volt = 0.0 if disc < 0 else (d * ((-qb - math.sqrt(disc)) / (2 * qa)) - e) / r
        im = max(0.0, min(im_want, im_cur, im_volt))
        pw = e * im + rc * im * im
        ib = (ocv - math.sqrt(max(0.0, ocv * ocv - 4 * R * pw / eta))) / (2 * R)
        vb = ocv - ib * R
        force = ke * (im - i_f) / to_torque if im > i_f else 0.0
        if force > best['force'] + 1e-6:
            best = {'force': force, 'ib': ib, 'vb': vb, 'im': im, 'k': k, 'step': s}
        if force >= f_want - 1e-6:
            break
    return best


def battery_current_for_force(force, v, used_ah, bat, p):
    """タイヤの力 force [N] を出すのに要る電池の電流 [A]（いちばん効率のよい界磁で）"""
    if force <= 0:
        return 0.0
    return drive(force, v, used_ah, bat, p, 1e9)['ib']


def speed_limit(d, p):
    """距離 d (1 周の中) で出してよい速さ [m/s]。ブレーキは最後のシケインだけ"""
    cap = p['chicaneKmh'] / 3.6
    if CHICANE[0] <= d <= CHICANE[1]:
        return cap
    if d < CHICANE[0]:
        return math.sqrt(cap * cap + 2 * p['brakeDecel'] * (CHICANE[0] - d))
    return math.inf


def simulate(params=None):
    """鈴鹿シミュ (suzuka-sim.js の simulate) と同じ計算。戻り値はアタックごとのタイムと使った量など"""
    p = dict(SIM_DEFAULTS)
    p.update(params or {})
    bat = Battery(p)
    # 走りながら 24V と 48V を切り替えるとき: 使った量は 24V の組み方に直して数え (used_ah)、組み方 m では
    # Ah・電流の上限・ブレーカーにかかる電流を 並列の数 の比で読み替える (電力計も 32V より上では 2 倍で数え、同じ値になる)
    modes = pack_modes(p)
    p0 = p['parallel']
    mode = 0
    switches = []
    time48 = 0.0
    drive_s = 0.0
    dt = p['dt']
    t = 0.0
    used_ah = 0.0
    heat = 0.0
    tripped = False
    trips = 0
    dnf = None
    attacks = []
    top_kmh = 0.0

    def breaker_step(i):
        nonlocal heat, tripped
        x = (i / p['breakerA']) ** 2 - 1
        if x > 0:
            heat = heat + x * dt
        else:
            heat = max(0.0, heat - p['breakerHeatS'] / p['breakerCoolS'] * dt * min(1, -x))
        if heat >= p['breakerHeatS']:
            tripped = True
            heat = p['breakerHeatS']

    for a in range(p['attacks']):
        if dnf:
            break
        d = 0.0
        v = p['flyingStartKmh'] / 3.6
        stuck = 0.0
        t0 = t
        q0 = used_ah
        boost_s = 0.0
        boost_j = 0.0
        while d < LAP_M:
            grade = grade_at(d)
            f_grav = p['massKg'] * G * grade
            f_roll = p['crr'] * p['massKg'] * G
            f_aero = 0.5 * p['airDensity'] * p['cdA'] * v * v
            f_res = f_grav + f_roll + f_aero
            lim = speed_limit(d, p)
            f_want = 0.0
            brake = 0.0
            if tripped:
                if v < 0.05:
                    s = 0.0
                    while s < p['breakerResetS']:
                        t += dt
                        heat = max(0.0, heat - p['breakerHeatS'] / p['breakerCoolS'] * dt)
                        s += dt
                    tripped = False
                    heat = 0.0
                    continue
                brake = 0.5 * p['massKg']
            elif v > lim + 0.05:
                brake = p['brakeDecel'] * p['massKg']
            else:
                target = min(p['cruiseKmh'] / 3.6, lim)
                if v < target - 0.05:
                    f_want = p['massKg'] * min(p['accel'], (target - v) / 1.0) + f_res
                elif v > target + 0.05:
                    f_want = 0.0
                else:
                    f_want = f_res
                if not p['holdOnClimb'] and grade > 0.005:
                    f_want = min(f_want, f_roll + f_aero)
                if p['coastBelowGrade'] is not None and grade < p['coastBelowGrade']:
                    f_want = 0.0
                f_want = max(0.0, f_want)
            boosting = p['boostA'] is not None and grade > p['boostGrade'] and heat < p['boostHeatMax'] * p['breakerHeatS']
            cap_a = max(p['boostA'], p['maxCurrentA']) if boosting else p['maxCurrentA']
            if p['downhillA'] is not None and grade < p['downhillGrade']:
                cap_a = min(cap_a, p['downhillA'])
            cands = [mode]
            if len(modes) > 1:
                if isinstance(p['switch48'], (int, float)):
                    kmh = v * 3.6
                    if mode == 0 and kmh > p['switch48']:
                        cands = [1]
                    elif mode == 1 and kmh < p['switch48Down']:
                        cands = [0]
                elif f_want > 0:
                    cands = [0, 1]
            use = cands[0]

            def pick(cap):
                best = None
                for mi in cands:
                    _name, pm, bm = modes[mi]
                    r = drive(f_want, v, used_ah * pm['parallel'] / p0, bm, pm, cap * pm['parallel'] / p0)
                    if best is None or r['force'] > best[0]['force'] + 1e-6:
                        best = (r, mi)
                    if r['force'] >= f_want - 1e-6:
                        break
                return best

            if f_want > 0:
                dr, use = pick(cap_a)
                if boosting and cap_a > p['maxCurrentA']:
                    # ここで足したもの (結果は変えない): 12A に上げたことで増えた力 x 速さ を積算する。
                    # AC の ERS (KERS のボタン) で 1 周に足せる量 (MAX_KJ_PER_LAP) を決めるのに使う
                    base = pick(p['maxCurrentA'])[0]
                    boost_s += dt
                    boost_j += max(0.0, min(dr['force'], f_want) - min(base['force'], f_want)) * v * dt
            else:
                dr = {'force': 0.0, 'ib': 0.0, 'vb': 0.0, 'im': 0.0, 'k': 1.0}
            if use != mode:
                switches.append({'t': t, 'attack': a + 1, 'd': d, 'kmh': v * 3.6, 'to': modes[use][0]})
                mode = use
            if f_want > 0:
                drive_s += dt
                if mode != 0:
                    time48 += dt
            f_motor = min(dr['force'], f_want)
            if dr['ib'] <= 0 and p['motorDragWhenCoasting'] and v > 0.05:
                f_motor = -MOTOR.ke * MOTOR.i_fric * p['gearRatio'] / (p['tireDiameterM'] / 2) / p['chainEff']
            i = dr['ib']
            i_base = i * p0 / modes[mode][1]['parallel']   # 24V の組み方に直した電流
            was_tripped = tripped
            breaker_step(i_base)
            if tripped and not was_tripped:
                trips += 1
            acc = (f_motor - f_res - brake) / p['massKg']
            v_new = max(0.0, v + acc * dt)
            ds = (v + v_new) / 2 * dt
            v = v_new
            d += ds
            t += dt
            used_ah += i_base * dt / 3600
            top_kmh = max(top_kmh, v * 3.6)
            stuck = stuck + dt if (v < 0.3 and not tripped) else 0.0
            if stuck > 20:
                dnf = {'attack': a + 1, 'd': d}
                break
        attacks.append({'attack': a + 1, 'finished': not dnf, 'lapS': t - t0, 'mAh': (used_ah - q0) * 1000,
                        'boostS': boost_s, 'boostKJ': boost_j / 1000})
        if dnf:
            break
        # ゴール後: ブレーキで止まって待つ
        while v > 0:
            v = max(0.0, v - 1.5 * dt)
            d += v * dt
            t += dt
            breaker_step(0)
        if a < p['attacks'] - 1:
            s = 0.0
            while s < p['waitS']:
                t += dt
                breaker_step(0)
                s += dt
    return {
        'params': p, 'attacks': attacks, 'dnf': dnf, 'trips': trips, 'topKmh': top_kmh,
        'usedMah': used_ah * 1000, 'capacityMah': bat.cap_ah * 1000,
        'switches': switches, 'share48': time48 / drive_s if drive_s > 0 else 0.0,
        'totalLapS': sum(x['lapS'] for x in attacks if x['finished']),
    }


def fmt_lap(s):
    m = int(s // 60)
    return f"{m}:{s - 60 * m:04.1f}"


# ---------------------------------------------------------------------------
#  Assetto Corsa の ini / lut の読み取り
#   AC と同じく、キーとセクション名は大文字小文字を区別し、';' から先はコメント。
#   値の前後の空白は取り除く (書くときは KEY=VALUE の形で、空白を入れない)

def read_ini(path):
    sections = {}
    cur = None
    with open(path, encoding='ascii') as f:
        for raw in f:
            line = raw.rstrip('\r\n')
            comm = line.find(';')
            body = line if comm < 0 else line[:comm]
            if '[' in line:
                s1 = line.find('[') + 1
                s2 = line.find(']')
                if s2 > s1 and (comm < 0 or s2 < comm):
                    cur = line[s1:s2]
                    sections.setdefault(cur, {})
                continue
            if cur is None:
                continue
            if '=' in body:
                k, v = body.split('=', 1)
                sections[cur][k] = v.strip()
    return sections


def read_lut(path):
    table = []
    with open(path, encoding='ascii') as f:
        for raw in f:
            line = raw.split(';', 1)[0].strip()
            if not line:
                continue
            x, y = line.split('|')
            table.append((float(x), float(y)))
    return table


def f3(s):
    return [float(x) for x in s.split(',')]


# ---------------------------------------------------------------------------
#  Assetto Corsa と同じ式で、作ったデータ (data フォルダ) を 1 次元で走らせる
#
#   AC の式 (projectd-core で確かめたもの):
#     空気の密度         rho = 1.2922 - 0.0041 x 気温[C]
#     エンジンのトルク   T = ((power.lut(rpm) - C) x gas + C) x rho x 0.82630974   (C = 惰性の引きずり、負の値。20C で係数 1.0)
#                        rpm が MINIMUM より下なら T = max(15, T) (アイドルを保つ力)
#     惰性の引きずり     C = -TORQUE x (rpm - MINIMUM) / (RPM - MINIMUM)   (COAST_REF、NON_LINEARITY=0 のとき)
#     駆動系             効率の項はない (power.lut が損失を引いたあとの値)。ギアは全開でタイヤの力がいちばん大きいものに
#                        すぐ切り替える (ギア = 可変界磁の段。変速のロスはない)
#     転がり抵抗         各タイヤ: 荷重 x 0.001 x (ROLLING_RESISTANCE_0 + ROLLING_RESISTANCE_1 x v^2)
#                        (空気圧が PRESSURE_IDEAL のとき。PRESSURE_RR_GAIN=0 なら空気圧によらない)
#     空気抵抗           0.5 x rho x v^2 x CD(lut) x CD_GAIN x CHORD x SPAN
#     燃料               1 秒に rpm x gas x CONSUMPTION / 1000 [L]
#     回る部品           エンジン・ギアボックス・タイヤの慣性モーメントも加速に効く

class ACCar:
    """data フォルダの ini と lut を読んで、1 次元の計算に要る値をまとめる"""

    def __init__(self, data_dir):
        self.data_dir = data_dir
        car = read_ini(os.path.join(data_dir, 'car.ini'))
        eng = read_ini(os.path.join(data_dir, 'engine.ini'))
        drv = read_ini(os.path.join(data_dir, 'drivetrain.ini'))
        tyr = read_ini(os.path.join(data_dir, 'tyres.ini'))
        aero = read_ini(os.path.join(data_dir, 'aero.ini'))
        susp = read_ini(os.path.join(data_dir, 'suspensions.ini'))
        self.ini = {'car': car, 'engine': eng, 'drivetrain': drv, 'tyres': tyr, 'aero': aero, 'suspensions': susp}

        self.total_mass = float(car['BASIC']['TOTALMASS'])
        kg_per_l = float(car.get('FUEL_EXT', {}).get('KG_PER_LITER', '0.74'))
        self.fuel_l = float(car['FUEL']['FUEL'])
        self.fuel_mass = max(0.1, kg_per_l * self.fuel_l)
        self.mass = self.total_mass + self.fuel_mass
        self.consumption = float(car['FUEL']['CONSUMPTION'])

        self.power = read_lut(os.path.join(data_dir, eng['HEADER']['POWER_CURVE']))
        thr = os.path.join(data_dir, 'throttle.lut')
        self.throttle = read_lut(thr) if os.path.exists(thr) else None
        ed = eng['ENGINE_DATA']
        self.engine_inertia = float(ed['INERTIA'])
        self.limiter = float(ed.get('LIMITER', '0'))
        self.minimum = float(ed.get('MINIMUM', '0')) or 1000.0
        cr = eng['COAST_REF']
        c_rpm, c_t, c_nl = float(cr['RPM']), float(cr['TORQUE']), float(cr['NON_LINEARITY'])
        v13 = (1 - c_nl) * c_rpm - self.minimum
        v14 = c_nl * c_rpm
        self.coast1 = 0.0 if v13 == 0 else -(c_t / v13)
        self.coast2 = 0.0 if v14 == 0 else c_t / (v14 * v14)

        gears = drv['GEARS']
        self.gears = [float(gears[f'GEAR_{n}']) for n in range(1, int(gears['COUNT']) + 1)]
        self.gear1 = self.gears[0]
        self.final = float(gears['FINAL'])
        gb_inertia = float(drv.get('GEARBOX', {}).get('INERTIA', '0') or 0)
        self.gearbox_inertia = gb_inertia if gb_inertia else 0.02

        def tyre(sec):
            t = tyr[sec]
            return {
                'radius': float(t['RADIUS']), 'inertia': float(t['ANGULAR_INERTIA']),
                'rr0': float(t['ROLLING_RESISTANCE_0']), 'rr1': float(t['ROLLING_RESISTANCE_1']),
            }
        idx = int(tyr.get('COMPOUND_DEFAULT', {}).get('INDEX', '0'))
        suffix = '' if idx == 0 else f'_{idx}'
        self.tyre_f = tyre('FRONT' + suffix)
        self.tyre_r = tyre('REAR' + suffix)

        w = aero['WING_0']
        self.aero_area = float(w['CHORD']) * float(w['SPAN'])
        cd_lut = read_lut(os.path.join(data_dir, w['LUT_AOA_CD']))
        cl_lut = read_lut(os.path.join(data_dir, w['LUT_AOA_CL']))
        ang = float(w.get('ANGLE', '0'))
        self.cd = interp(cd_lut, ang) * float(w['CD_GAIN'])
        self.cl = interp(cl_lut, ang) * float(w['CL_GAIN'])
        self.cg_location = float(susp['BASIC']['CG_LOCATION'])

    def ratio(self, final=None):
        return self.gear1 * (self.final if final is None else final)

    def ratios(self, final=None):
        """ギアごとの、モーター (エンジン) からタイヤまでの比 (ギア x FINAL)"""
        f = self.final if final is None else final
        return [g * f for g in self.gears]

    def best_gear(self, v, rho, final=None, max_gear=None):
        """速さ v [m/s] で、全開のときタイヤの力がいちばん大きいギアの比。ドライバーがすぐに切り替える運転
        (ギア = 可変界磁の段と電池の組み方。変速のロスはない)。同じなら低いギアを選ぶ。max_gear までのギアだけを使う"""
        rr = self.tyre_r['radius']
        best, best_f = None, -1e18
        for ratio in self.ratios(final)[:max_gear]:
            rpm = v / rr * ratio * 60 / (2 * math.pi)
            f = self.engine_torque(rpm, 1.0, rho)[0] * ratio
            if f > best_f + 1e-9:
                best, best_f = ratio, f
        return best

    def power_lut_max(self):
        """power.lut の最大トルク [N*m] と最大の出力 [W] (AC の表示と同じく 50rpm ごとに調べる)"""
        t_max = 0.0
        p_max = 0.0
        rpm = 0.0
        top = self.power[-1][0]
        while rpm <= top:
            tq = interp(self.power, rpm)
            t_max = max(t_max, tq)
            p_max = max(p_max, rpm * tq * 0.1047)
            rpm += 50
        return t_max, p_max

    def engine_torque(self, rpm, gas, rho):
        if self.throttle:
            gas = max(0.0, min(1.0, interp(self.throttle, gas * 100) * 0.01))
        if self.limiter and rpm > self.limiter:
            gas = 0.0
        p = interp(self.power, rpm)
        c = 0.0
        if self.coast1:
            c = (rpm - self.minimum) * self.coast1
        if self.coast2:
            dr = rpm - self.minimum
            c -= dr * dr * self.coast2
        if rpm <= self.minimum:
            c = 0.0
        t = ((p - c) * gas + c) * rho * 0.82630974
        if rpm < self.minimum:
            t = max(15.0, t)
        return t, gas

    def effective_mass(self, ratio):
        rr = self.tyre_r['radius']
        rf = self.tyre_f['radius']
        # エンジン側: エンジン + クラッチ (= ギアボックスの慣性)。駆動側: ギアボックス + 後ろのタイヤ 2 本
        eng = (self.engine_inertia + self.gearbox_inertia) * (ratio / rr) ** 2
        drive = (self.gearbox_inertia + 2 * self.tyre_r['inertia']) / rr ** 2
        front = 2 * self.tyre_f['inertia'] / rf ** 2
        return self.mass + eng + drive + front


def ac_simulate(acc, temp_c=20.0, cruise_kmh=120.0, final=None, laps=1, brake_decel=2.5, chicane_kmh=40.0,
                accel=1.0, dt=0.01, coast_below_grade=None, current_model=None, record=False, max_gear=None,
                ers=None):
    """作った AC のデータを、鈴鹿シミュと同じ運転 (全開、ブレーキは最後のシケインだけ) で走らせる。
    cruise_kmh より速くならないようにアクセルを戻す (鈴鹿シミュの「平らな所で保つ速さ」と同じ考え方)。
    current_model に鈴鹿シミュの値 (dict) を渡すと、AC が出した力をモーターのモデルで出すのに要る
    電池の電流も積算する (燃料計の目安がどれだけずれるかを見るため)。
    ers に {'lut': ers の TORQUE_CURVE の表, 'kj': MAX_KJ_PER_LAP, 'grade': 勾配} を渡すと、その勾配より急な上りで
    KERS のボタンを押し (アクセルを踏んでいる間)、ERS のトルクを足す。足した仕事 (トルク x モーターの角速度) が 1 周で
    kj に届いたら止める (AC の中の ERS の動きは確かめていないので、見積もり)。
    戻り値: 周ごとのタイム・燃料 (L)・電池の積算 (mAh)・ERS の時間と仕事、最高速など"""
    rho = 1.2922 - 0.0041 * temp_c
    ratio = acc.ratio(final)
    rr = acc.tyre_r['radius']
    m = acc.mass
    p = {'chicaneKmh': chicane_kmh, 'brakeDecel': brake_decel}
    rr_front = acc.cg_location
    if current_model is not None:
        cm = dict(SIM_DEFAULTS)
        cm.update(current_model)
        cm['gearRatio'] = ratio   # スプロケットの比 (界磁の段は drive() が選ぶ)
        cm_bat = Battery(cm)
        cm_used = (cm['freezeBatteryAt'] or 0) * cm_bat.cap_ah
        cm_modes = pack_modes(cm)
    results = []
    top = 0.0
    t_all = 0.0
    for _lap in range(laps):
        d = 0.0
        v = 0.0
        t = 0.0
        fuel = 0.0
        rpm_gas = 0.0
        mah = 0.0
        ers_s = 0.0
        ers_j = 0.0
        trace = []
        while d < LAP_M:
            grade = grade_at(d)
            cos_t = 1 / math.sqrt(1 + grade * grade)
            sin_t = grade * cos_t
            f_aero = 0.5 * rho * acc.cd * acc.aero_area * v * v
            lift = 0.5 * rho * acc.cl * acc.aero_area * v * v
            load = m * G * cos_t + lift
            f_roll = 0.001 * load * (rr_front * (acc.tyre_f['rr0'] + acc.tyre_f['rr1'] * v * v)
                                     + (1 - rr_front) * (acc.tyre_r['rr0'] + acc.tyre_r['rr1'] * v * v))
            if v < 0.05:
                f_roll = 0.0 if v == 0 else f_roll
            f_grav = m * G * sin_t
            f_res = f_aero + f_roll + f_grav
            ratio = acc.best_gear(v, rho, final, max_gear)
            m_eff = acc.effective_mass(ratio)
            rpm = v / rr * ratio * 60 / (2 * math.pi)
            lim = speed_limit(d, p)
            brake = 0.0
            target = min(cruise_kmh / 3.6, lim)
            if v > lim + 0.05:
                gas = 0.0
                brake = brake_decel * m
            elif v < target - 0.05:
                gas = 1.0
            elif v > target + 0.05:
                gas = 0.0
            else:
                # 速さを保つ: 抵抗とつり合うアクセル
                t_hold = f_res * rr / ratio
                t_full, _ = acc.engine_torque(rpm, 1.0, rho)
                t_zero, _ = acc.engine_torque(rpm, 0.0, rho)
                gas = 0.0 if t_full <= t_zero else max(0.0, min(1.0, (t_hold - t_zero) / (t_full - t_zero)))
            if coast_below_grade is not None and grade < coast_below_grade:
                gas = 0.0
            t_eng, gas_used = acc.engine_torque(rpm, gas, rho)
            if ers is not None and gas_used > 0 and grade > ers['grade'] and ers_j < ers['kj'] * 1000:
                t_ers = interp(ers['lut'], rpm) * gas_used
                if t_ers > 0:
                    t_eng += t_ers
                    ers_s += dt
                    ers_j += t_ers * rpm * 2 * math.pi / 60 * dt
            f_drive = t_eng * ratio / rr
            if gas == 1.0 and v < target - 0.05:
                # 鈴鹿シミュの運転と同じく、目標の速さまでの加速は accel [m/s^2] まで
                f_drive = min(f_drive, m * min(accel, (target - v) / 1.0) + f_res) if accel else f_drive
            acc_ms2 = (f_drive - f_res - brake) / m_eff
            v_new = max(0.0, v + acc_ms2 * dt)
            ds = (v + v_new) / 2 * dt
            fuel += rpm * gas_used * acc.consumption / 1000 * dt
            rpm_gas += rpm * gas_used * dt
            if current_model is not None and gas_used > 0 and f_drive > 0:
                # 24V の組み方に直した電流 (切り替えるときは、24V で足りなければ 48V で出す)
                mah += drive_switch(f_drive, v, cm_used, cm_modes, cm['parallel'], 1e9)[2] * dt / 3.6
            v = v_new
            d += ds
            t += dt
            top = max(top, v * 3.6)
            if record:
                trace.append((d, v))
        results.append({'lapS': t, 'fuelL': fuel, 'rpmGas': rpm_gas, 'mAh': mah, 'trace': trace,
                        'ersS': ers_s, 'ersKJ': ers_j / 1000})
        t_all += t
    return {'laps': results, 'topKmh': top, 'rho': rho, 'totalS': t_all, 'ratio': acc.ratio(final)}


def ac_top_speed_flat(acc, temp_c=20.0, final=None, max_gear=None):
    """平らな所で全開のときに釣り合う速さ [km/h]"""
    rho = 1.2922 - 0.0041 * temp_c
    rr = acc.tyre_r['radius']
    lo, hi = 1.0, 60.0
    for _ in range(60):
        v = (lo + hi) / 2
        ratio = acc.best_gear(v, rho, final, max_gear)
        rpm = v / rr * ratio * 60 / (2 * math.pi)
        t_eng, _ = acc.engine_torque(rpm, 1.0, rho)
        f_drive = t_eng * ratio / rr
        f_res = 0.5 * rho * acc.cd * acc.aero_area * v * v + 0.001 * acc.mass * G * (
            acc.cg_location * (acc.tyre_f['rr0'] + acc.tyre_f['rr1'] * v * v)
            + (1 - acc.cg_location) * (acc.tyre_r['rr0'] + acc.tyre_r['rr1'] * v * v))
        if f_drive > f_res:
            lo = v
        else:
            hi = v
    return lo * 3.6


def sim_top_speed_flat(params=None):
    """鈴鹿シミュのモデルで、平らな所で全開のときに釣り合う速さ [km/h]"""
    p = dict(SIM_DEFAULTS)
    p.update(params or {})
    bat = Battery(p)
    used = (p['freezeBatteryAt'] or 0) * bat.cap_ah
    modes = pack_modes(p)   # 切り替えるなら 48V も (速い所では 48V のほうが力が出る)
    lo, hi = 1.0, 60.0
    for _ in range(60):
        v = (lo + hi) / 2
        f_res = 0.5 * p['airDensity'] * p['cdA'] * v * v + p['crr'] * p['massKg'] * G
        f = drive_switch(1e9, v, used, modes, p['parallel'], p['maxCurrentA'])[0]['force']
        if f > f_res:
            lo = v
        else:
            hi = v
    return lo * 3.6
