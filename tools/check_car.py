#!/usr/bin/env python3
"""content/cars/ の Ene-1 の車のデータを確かめる

使い方:
  python3 tools/check_car.py                 確かめて、結果を Markdown で出す (だめなものがあれば終了コード 1)
  python3 tools/check_car.py --report FILE   結果をファイルにも書く
  python3 tools/check_car.py --quick         走行の比べ方を減らして速く回す

確かめること:
  1. ファイルの形: 要るファイルがあるか、ini の書き方 (ASCII、KEY=VALUE、行の途中のコメントなし)、
     lut の形、参照しているファイルがあるか、ui_car.json が JSON として読めるか
  2. 値: tools/build_car.py の値 (重さ・タイヤ・CdA・Crr・ギア比など) と合っているか、範囲がおかしくないか
  3. 走り: AC と同じ式で作ったデータを鈴鹿で走らせ、鈴鹿シミュ (電池の状態を AC と同じに固定) と比べる
"""

import argparse
import json
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ene1model as m  # noqa: E402
import build_car as b  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CARS_DIR = os.path.join(ROOT, 'content', 'cars')

REQUIRED_DATA = [
    'car.ini', 'engine.ini', 'drivetrain.ini', 'suspensions.ini', 'tyres.ini', 'aero.ini', 'brakes.ini',
    'electronics.ini', 'setup.ini', 'ai.ini', 'lods.ini', 'cameras.ini', 'dash_cam.ini', 'driver3d.ini',
    'colliders.ini', 'sounds.ini', 'power.lut', 'throttle.lut',
]


class Report:
    def __init__(self):
        self.lines = []
        self.fails = 0
        self.checks = 0

    def ok(self, cond, what, detail=''):
        self.checks += 1
        if not cond:
            self.fails += 1
        mark = 'OK' if cond else 'NG'
        self.lines.append(f'- {mark} {what}' + (f' ({detail})' if detail else ''))
        return cond

    def text(self, s=''):
        self.lines.append(s)


def close(a, b, rel=None, abs_=None):
    if rel is not None and abs(a - b) <= rel * max(abs(a), abs(b), 1e-12):
        return True
    if abs_ is not None and abs(a - b) <= abs_:
        return True
    return False


# ---------------------------------------------------------------------------
#  1. ファイルの形

def check_ini_syntax(path, rep):
    """AC の ini の読み取りに合う書き方か"""
    problems = []
    with open(path, 'rb') as f:
        raw = f.read()
    try:
        text = raw.decode('ascii')
    except UnicodeDecodeError:
        return [f'ASCII 以外の文字がある']
    sections = []
    keys = {}
    cur = None
    for n, line in enumerate(text.split('\n'), 1):
        line = line.rstrip('\r')
        s = line.strip()
        if not s or s.startswith(';') or s.startswith('//'):
            continue
        if s.startswith('['):
            if not s.endswith(']'):
                problems.append(f'{n} 行目: セクションの行の後ろに何かある')
            cur = s[1:s.index(']')]
            if cur in sections:
                problems.append(f'{n} 行目: セクション [{cur}] が 2 回ある')
            sections.append(cur)
            keys[cur] = set()
            continue
        if cur is None:
            problems.append(f'{n} 行目: セクションの前に値がある')
            continue
        if '=' not in s:
            problems.append(f'{n} 行目: = がない')
            continue
        k, v = line.split('=', 1)
        if k != k.strip() or not k:
            problems.append(f'{n} 行目: キーの前後に空白がある')
        if v != v.strip():
            problems.append(f'{n} 行目: 値の前後に空白がある')
        if ';' in v or '[' in line:
            problems.append(f'{n} 行目: 値の後ろにコメントか [ がある')
        if k in keys[cur]:
            problems.append(f'{n} 行目: [{cur}] の {k} が 2 回ある')
        keys[cur].add(k)
    return problems


def check_lut(path):
    problems = []
    try:
        rows = m.read_lut(path)
    except Exception as e:  # noqa: BLE001
        return [f'読めない: {e}'], []
    if len(rows) < 1:
        problems.append('行がない')
    xs = [x for x, _ in rows]
    if any(x1 <= x0 for x0, x1 in zip(xs, xs[1:])):
        problems.append('左の列が増えていない')
    return problems, rows


def check_files(car, rep):
    cdir = os.path.join(CARS_DIR, car['id'])
    data = os.path.join(cdir, 'data')
    for fn in REQUIRED_DATA:
        rep.ok(os.path.exists(os.path.join(data, fn)), f'data/{fn} がある')
    bad = []
    for fn in sorted(os.listdir(data)):
        p = os.path.join(data, fn)
        if fn.endswith('.ini'):
            probs = check_ini_syntax(p, rep)
            bad += [f'{fn}: {x}' for x in probs]
        elif fn.endswith('.lut'):
            probs, _ = check_lut(p)
            bad += [f'{fn}: {x}' for x in probs]
        elif fn.endswith('.rto'):
            for n, line in enumerate(open(p, encoding='ascii').read().split('\n'), 1):
                if line and (line.count('|') != 1 or not line.split('|')[1].replace('.', '', 1).isdigit()):
                    bad.append(f'{fn}: {n} 行目の形がおかしい')
    rep.ok(not bad, 'ini・lut・rto の書き方が AC の読み取りに合う', '; '.join(bad[:5]))

    # 参照しているファイル
    refs = []
    eng = m.read_ini(os.path.join(data, 'engine.ini'))
    refs.append(eng['HEADER']['POWER_CURVE'])
    refs.append(eng['COAST_CURVE']['FILENAME'])
    tyr = m.read_ini(os.path.join(data, 'tyres.ini'))
    for sec, kv in tyr.items():
        for key in ('WEAR_CURVE', 'PERFORMANCE_CURVE'):
            if key in kv:
                refs.append(kv[key])
    aero = m.read_ini(os.path.join(data, 'aero.ini'))
    for sec, kv in aero.items():
        for key in ('LUT_AOA_CL', 'LUT_AOA_CD', 'LUT_GH_CL', 'LUT_GH_CD'):
            if kv.get(key):
                refs.append(kv[key])
    setup = m.read_ini(os.path.join(data, 'setup.ini'))
    for sec, kv in setup.items():
        if 'RATIOS' in kv:
            refs.append(kv['RATIOS'])
    missing = [r for r in refs if not os.path.exists(os.path.join(data, r))]
    rep.ok(not missing, 'ini が参照しているファイルがすべてある', ', '.join(missing))

    lods = m.read_ini(os.path.join(data, 'lods.ini'))
    rep.ok(lods['LOD_0']['FILE'] == f'{car["id"]}.kn5', 'lods.ini の 3D モデルの名前が車の名前.kn5',
           lods['LOD_0']['FILE'])

    try:
        ui = json.load(open(os.path.join(cdir, 'ui', 'ui_car.json'), encoding='utf-8'))
        ok = all(k in ui for k in ('name', 'brand', 'description', 'specs', 'torqueCurve', 'powerCurve'))
        rep.ok(ok, 'ui/ui_car.json が読めて、要る項目がある')
    except Exception as e:  # noqa: BLE001
        rep.ok(False, 'ui/ui_car.json が読める', str(e))
    skins = os.path.join(cdir, 'skins')
    skin_dirs = [d for d in os.listdir(skins) if os.path.isdir(os.path.join(skins, d))] if os.path.isdir(skins) else []
    rep.ok(bool(skin_dirs) and all(os.path.exists(os.path.join(skins, d, 'ui_skin.json')) for d in skin_dirs),
           'skins に 1 つ以上のスキン (ui_skin.json) がある')


# ---------------------------------------------------------------------------
#  2. 値

def check_values(car, rep, P):
    data = os.path.join(CARS_DIR, car['id'], 'data')
    acc = m.ACCar(data)
    ini = acc.ini
    g = m.G
    susp = ini['suspensions']
    tyr = ini['tyres']
    geo = b.geometry(P)

    rep.ok(close(acc.total_mass, P['massKg'], abs_=1e-6), '総重量が build_car.py と同じ', f'{acc.total_mass} kg')
    rep.ok(acc.fuel_mass <= 0.1 + 1e-9, '燃料 (電池の目安) に重さがほとんどない', f'{acc.fuel_mass:.3f} kg')
    hubs = 2 * float(susp['FRONT']['HUB_MASS']) + 2 * float(susp['REAR']['HUB_MASS'])
    rep.ok(acc.total_mass - hubs > 30, 'ばね上の重さが残っている', f'ばね下 {hubs:.1f} kg')

    ratio = acc.ratio()
    rep.ok(close(ratio, P['drivenTeeth'] / P['driveTeeth'], abs_=1e-4), 'ギア比が スプロケットの歯数の比',
           f'{ratio:.4f}')
    rto = [line.split('|') for line in open(os.path.join(data, 'final.rto'), encoding='ascii').read().split('\n') if line]
    rep.ok(any(close(float(r), acc.final, abs_=1e-4) for _, r in rto), 'final.rto に、いまのギア比がある')

    for which in ('f', 'r'):
        t = acc.tyre_f if which == 'f' else acc.tyre_r
        rep.ok(close(t['radius'], P['tireDiameterM'] / 2, abs_=1e-6), f'タイヤの半径 ({which})', f'{t["radius"]} m')
        rep.ok(close(t['rr0'] / 1000, P['crr'], rel=1e-6) and t['rr1'] == 0,
               f'転がり抵抗 ROLLING_RESISTANCE_0 / 1000 = Crr ({which})', f'{t["rr0"]}')
    for sec in ('FRONT', 'REAR'):
        tk = tyr[sec]
        rate = float(tk['RATE'])
        rep.ok(10000 <= rate <= 500000, f'タイヤの縦のばね RATE の大きさ ({sec})', f'{rate:.0f} N/m')
        rep.ok(float(tk['PRESSURE_RR_GAIN']) == 0 and float(tk['ROLLING_RESISTANCE_SLIP']) == 0,
               f'転がり抵抗が空気圧と滑りで変わらない ({sec})')
        dref = float(tk['DY_REF'])
        rep.ok(0.5 <= dref <= 1.3, f'横のグリップ DY_REF の大きさ ({sec})', f'{dref}')

    # タイヤの荷重 (FZ0) の合計 = 重さ
    fz = 2 * float(tyr['FRONT']['FZ0']) + 2 * float(tyr['REAR']['FZ0'])
    rep.ok(close(fz, P['massKg'] * g, rel=0.002), 'タイヤ 4 本の基準の荷重 FZ0 の合計 = 総重量 x g', f'{fz:.1f} N')
    front_share = 2 * float(tyr['FRONT']['FZ0']) / fz
    rep.ok(close(front_share, P['frontWeight'], abs_=0.015), '前輪の荷重の割合', f'{front_share:.3f}')

    # 車高: AC のばねとタイヤのつり合いから、車体の重心の高さ。ばね下 (車輪の中心の高さ) も入れた全体の重心も
    heights = {}
    for sec, tk in (('FRONT', tyr['FRONT']), ('REAR', tyr['REAR'])):
        s = susp[sec]
        k = float(s['SPRING_RATE'])
        hub = float(s['HUB_MASS'])
        load = float(tk['FZ0'])
        sprung = load - hub * g
        r_load = float(tk['RADIUS']) - load / float(tk['RATE'])
        h = r_load - float(s['BASEY']) - sprung / k + float(s['ROD_LENGTH'])
        heights[sec] = (h, hub, r_load)
        rep.ok(close(h, geo['h_body'], abs_=0.002), f'止まっているときの車体の重心の高さ ({sec})', f'{h:.4f} m')
        travel = sprung / k
        rep.ok(float(s['BUMPSTOP_UP']) > travel + 0.015 and float(s['PACKER_RANGE']) > travel + 0.015,
               f'止まっているときのばねの縮みが、バンプストップまで余裕がある ({sec})',
               f'縮み {travel * 1000:.1f} mm')
        k_tyre = float(tk['RATE'])
        rep.ok(k >= 1.5 * k_tyre, f'サスペンションがないので、ばねがタイヤより十分硬い ({sec})',
               f'ばね {k:.0f} / タイヤ {k_tyre:.0f} N/m')
        f_hub = math.sqrt((k + k_tyre) / hub) / (2 * math.pi)
        rep.ok(f_hub <= 55, f'ばね下の振動数が AC の計算 (333Hz) に対して低い ({sec})', f'{f_hub:.1f} Hz')

    body = acc.total_mass - hubs
    h_body = (heights['FRONT'][0] + heights['REAR'][0]) / 2
    h_all = (body * h_body + sum(2 * hub * r for _h, hub, r in heights.values())) / acc.total_mass
    rep.ok(close(h_all, P['cgHeightM'], abs_=0.002), '車輪も入れた全体の重心の高さ', f'{h_all:.4f} m')

    track_r = float(susp['REAR']['TRACK'])
    rep.ok(track_r <= 0.05, '3 輪: 後輪 2 本の間が狭い (1 本に見立てる)', f'{track_r} m')
    diff = ini['drivetrain']['DIFFERENTIAL']
    rep.ok(float(diff['POWER']) >= 1 and float(diff['COAST']) >= 1, '3 輪: 後ろのデフが固定 (2 本が一緒に回る)')
    rep.ok(close(float(susp['FRONT']['TRACK']), P['frontTrackM'], abs_=1e-6) and float(susp['FRONT']['TRACK']) >= 0.38,
           'トレッドが build_car.py と同じで、規則 (380mm 以上) を満たす', f'{susp["FRONT"]["TRACK"]} m')
    rep.ok(close(float(susp['BASIC']['WHEELBASE']), P['wheelbaseM'], abs_=1e-6) and float(susp['BASIC']['WHEELBASE']) >= 1.0,
           'ホイールベースが build_car.py と同じで、規則 (1,000mm 以上) を満たす', f'{susp["BASIC"]["WHEELBASE"]} m')
    rep.ok(P['bodyLengthM'] <= 3.5 and P['bodyWidthM'] <= 1.7 and P['bodyHeightM'] <= 1.8,
           '車体の大きさが規則 (全長 3,500mm・全幅 1,700mm・全高 1,800mm 以下) を満たす',
           f'{P["bodyLengthM"]} x {P["bodyWidthM"]} x {P["bodyHeightM"]} m')
    rep.ok(P['frontTrackM'] + 0.047 <= P['bodyWidthM'] and P['wheelbaseM'] < P['bodyLengthM'],
           '前輪 (トレッド + タイヤの幅) とホイールベースが車体の大きさに収まる',
           f'前輪の外側 {P["frontTrackM"] + 0.047:.3f} m / 全幅 {P["bodyWidthM"]} m')
    rep.ok(P['frontalAreaM2'] <= P['bodyWidthM'] * P['bodyHeightM'],
           '前面投影面積が 全幅 x 全高 より小さい', f'{P["frontalAreaM2"]} / {P["bodyWidthM"] * P["bodyHeightM"]:.4f} m2')
    eyes_y = float(ini['car']['GRAPHICS']['DRIVEREYES'].split(',')[1])
    rep.ok(0.2 < P['eyeHeightM'] < P['bodyHeightM'], 'ドライバーの目の高さが全高より低い',
           f'{P["eyeHeightM"]} m (重心から {eyes_y:+.3f} m) / 全高 {P["bodyHeightM"]} m')
    rep.ok(P['noseToFrontAxleM'] + P['wheelbaseM'] < P['bodyLengthM'] and 0 < P['eyeFromNoseM'] < P['bodyLengthM'],
           '後輪とドライバーの目が車体の中にある',
           f'先端から 後輪 {P["noseToFrontAxleM"] + P["wheelbaseM"]:.2f} m・目 {P["eyeFromNoseM"]} m / 全長 {P["bodyLengthM"]} m')
    inboard = float(susp['FRONT']['WBCAR_TOP_FRONT'].split(',')[0])
    rep.ok(inboard < float(susp['FRONT']['TRACK']) / 2, '前のサスペンションの車体側の点が、車の真ん中を越えない')

    # ハンドル: 前輪の切れ角 = STEER_LOCK / STEER_RATIO。外側の前輪が回る半径 = ホイールベース / sin(切れ角)
    ctrl = ini['car']['CONTROLS']
    wheel_deg = float(ctrl['STEER_LOCK']) / float(ctrl['STEER_RATIO'])
    r_turn = float(susp['BASIC']['WHEELBASE']) / math.sin(math.radians(wheel_deg))
    rep.ok(close(r_turn, P['minTurnRadiusM'], abs_=0.05), '最小回転半径 (前輪をいっぱいに切ったとき)',
           f'前輪 {wheel_deg:.2f} deg、{r_turn:.2f} m')
    arm = float(susp['FRONT']['WBTYRE_STEER'].split(',')[2])
    rep.ok(close(float(ctrl['LINEAR_STEER_ROD_RATIO']), arm * math.pi / 180, rel=0.01),
           'ステアリングのロッドの比が、アームの長さ x pi / 180', ctrl['LINEAR_STEER_ROD_RATIO'])

    # ブレーキ: 前輪 1 本 = MAX_TORQUE x FRONT_SHARE、本当の後輪 1 本 = AC の後輪 2 本ぶん
    br = m.read_ini(os.path.join(data, 'brakes.ini'))['DATA']
    max_t, fs = float(br['MAX_TORQUE']), float(br['FRONT_SHARE'])
    rep.ok(close(max_t * fs, P['frontBrakeNm'], abs_=0.05) and close(2 * max_t * (1 - fs), P['rearBrakeNm'], abs_=0.05),
           '自転車のブレーキの強さ (前輪 1 本・後輪)', f'{max_t * fs:.1f} / {2 * max_t * (1 - fs):.1f} N*m')

    # 空気抵抗
    cda = acc.cd * acc.aero_area * b.AC_RHO / P['airDensity']
    rep.ok(close(cda, P['cdA'], rel=1e-4), 'AC を 20C で走らせたときの空気抵抗が CdA と空気の密度に合う',
           f'Cd x 面積 {acc.cd * acc.aero_area:.5f} m2 x {b.AC_RHO:.4f} / {P["airDensity"]} = {cda:.5f} m2')
    rep.ok(acc.cl == 0, '揚力がない')

    # モーター
    # 可変界磁の段 = ギア (1 速は 0 段で弱めない。シフトアップで界磁を弱める)。そのあとのギアは 48V に切り替えたときの段
    k = b.field_ratios(P)
    n = len(b.field_ratios(P))
    rep.ok(len(acc.gears) >= n and all(close(x, y, abs_=1e-4) for x, y in zip(acc.gears, k)),
           '1 速 = 24V (可変界磁は自動)' if n == 1 else f'ギア 1〜{n} 速 = 24V の可変界磁の 0〜{n - 1} 段 (1 速は 0 段 = 1)',
           ', '.join(f'{x:g}' for x in acc.gears[:n]))
    k48 = b.gears_48v(P, acc.power)
    rep.ok(len(acc.gears) == n + len(k48) and all(close(x, y, abs_=1e-4) for x, y in zip(acc.gears[n:], k48))
           and all(acc.gears[i + 1] < acc.gears[i] for i in range(len(acc.gears) - 1)),
           f'ギア {n + 1} 速から = 48V に切り替えたときの段 {P["gears48Steps"]} (ギア比は順に小さくなる)',
           ', '.join(f'{x:g}' for x in acc.gears[n:]) or 'なし (24V だけ)')
    # チームの実験 (2026-12-01、24V、20T→60T、後輪を浮かせて空転、アクセル 100%) の無負荷の速さを、AC のギアで出し直す
    if P['fieldRatios'] == m.FIELD['v24']:
        k0 = m.field_list(b.sim_params(P))[0]
        t = m.FIELD_TEST
        worst = 0.0
        for g, (volt, kmh) in zip(acc.gears[:n], t['v24'][:n]):
            w = (P['maxDuty'] * volt - m.MOTOR.r_droop * m.MOTOR.i_fric) / (m.MOTOR.ke * k0 * g)
            worst = max(worst, abs(w / t['gearRatio'] * t['tireDiameterM'] / 2 * 3.6 / kmh - 1))
        rep.ok(worst < 0.002, 'ギアごとの無負荷の速さが、チームの実験 (24V・20T→60T) と合う (0.2% 以内)',
               f'いちばん大きなずれ {worst * 100:.2f}%')
    gb = ini['drivetrain']['GEARBOX']
    rep.ok(float(gb['CHANGE_UP_TIME']) <= 20 and float(gb['CHANGE_DN_TIME']) <= 20 and float(gb['AUTO_CUTOFF_TIME']) == 0
           and float(ini['drivetrain']['AUTO_SHIFTER']['GAS_CUTOFF_TIME']) == 0,
           '界磁の切り替えは速く、アクセルを戻さない (変速の時間 20ms 以下、アクセルを切らない)',
           f'{gb["CHANGE_UP_TIME"]} / {gb["CHANGE_DN_TIME"]} ms')
    t_max, p_max = acc.power_lut_max()
    rep.ok(5.0 <= t_max <= 6.5, 'power.lut の最大トルク (モーター 50A x チェーンの効率)', f'{t_max:.3f} N*m')
    rep.ok(150 <= p_max <= 230, 'power.lut の最大の出力 (電池 10A から)', f'{p_max:.0f} W')
    zero_rpm = next((r for r, t in acc.power if t < 0.01 * t_max), None)
    rep.ok(zero_rpm is not None and zero_rpm < acc.limiter, 'トルクが 0 になってからリミッター', f'{zero_rpm} rpm < {acc.limiter:.0f} rpm')
    rep.ok(0 < acc.minimum <= 50, 'MINIMUM (アイドルの回転数) が低い', f'{acc.minimum:.0f} rpm')
    eng = ini['engine']
    coast = float(eng['COAST_REF']['TORQUE'])
    rep.ok(0 < coast < 0.2, '惰性のときの引きずりが小さい', f'{coast} N*m @ {eng["COAST_REF"]["RPM"]} rpm')
    car_ini = ini['car']
    full = float(car_ini['FUEL']['MAX_FUEL'])
    rep.ok(close(full * P['batteryGaugeMahPerL'], P['parallel'] * P['cellMah'], rel=1e-6) and
           float(car_ini['FUEL']['FUEL']) <= full, '燃料計の満タン = 電池の容量', f'{full} L')
    wear = m.read_lut(os.path.join(data, tyr['FRONT']['WEAR_CURVE']))
    rep.ok(all(close(y, 100, abs_=1e-6) for _, y in wear), 'タイヤの摩耗の表が 100% (減らない)')
    return acc


# ---------------------------------------------------------------------------
#  3. 走り

def check_driving(car, acc, rep, P, quick):
    sp = dict(b.sim_params(P), freezeBatteryAt=P['acBatteryUsed'])
    dt = 0.02
    rows = []
    # 48V のギアがあるときは、1 周のタイムの比べを 2% までにする: AC はトルクの曲線を 1 つしか持てないので、48V を
    # 「界磁をさらに弱めたギア」で表すと、本物の 48V より力が少し小さくなる (モーターの電流が多いぶん銅損が大きく出る)。
    # 可変界磁を自動にした今の車では、60T で 0.7%、72T で 1.6% ほど。24V だけの比べは 1% のまま
    lap_tol = 0.02 if len(acc.gears) > len(b.field_ratios(P)) else 0.01

    # 平らな所の最高速
    v_ac = m.ac_top_speed_flat(acc, temp_c=20)
    v_sim = m.sim_top_speed_flat(sp)
    # 可変界磁の段を AC のギアにしたので、界磁を弱めたときに増える銅損 (fieldLoss) と摩擦の変わり方は AC に入らない。
    # 界磁をいちばん弱める最高速のあたりで AC が 1km/h ほど速く出るので、1.5km/h まで合っていればよいとする
    rep.ok(close(v_ac, v_sim, abs_=1.5), '平らな所の全開の速さが鈴鹿シミュと合う (1.5km/h 以内)', f'AC {v_ac:.2f} / シミュ {v_sim:.2f} km/h')

    # 1 周 (全開と、平らな所の速さを抑えた走り)。48V のギアがあれば、鈴鹿シミュは「24V で足りないときだけ 48V」
    cruises = [(120, '全開 (10A)'), (70, '控えめ (平らな所 70km/h)')]
    if not quick:
        cruises.append((60, 'ゆっくり (平らな所 60km/h)'))
    for cruise, name in cruises:
        r = m.ac_simulate(acc, temp_c=20, cruise_kmh=cruise, dt=dt, current_model=sp)
        s = m.simulate(dict(sp, cruiseKmh=cruise, attacks=1))
        lap = r['laps'][0]
        sl = s['attacks'][0]
        rows.append((name, lap, sl, r['topKmh'], s['topKmh']))
        rep.ok(close(lap['lapS'], sl['lapS'], rel=lap_tol), f'1 周のタイムが鈴鹿シミュと合う ({lap_tol * 100:.0f}% 以内): {name}',
               f'AC {m.fmt_lap(lap["lapS"])} / シミュ {m.fmt_lap(sl["lapS"])}')
        if cruise == 120:
            rep.ok(close(lap['fuelL'] * P['batteryGaugeMahPerL'], sl['mAh'], rel=0.01),
                   '全開の 1 周で、燃料計の減りが鈴鹿シミュの電池の使用量と合う',
                   f'{lap["fuelL"] * P["batteryGaugeMahPerL"]:.0f} / {sl["mAh"]:.0f} mAh')

    # 24V だけ (ギア 1〜7 速。48V に切り替えない)
    n24 = len(b.field_ratios(P))
    if len(acc.gears) > n24:
        sp24 = dict(sp, switch48=None)
        v_ac = m.ac_top_speed_flat(acc, temp_c=20, max_gear=n24)
        v_sim = m.sim_top_speed_flat(sp24)
        rep.ok(close(v_ac, v_sim, abs_=1.5), '24V だけ: 平らな所の全開の速さが鈴鹿シミュと合う', f'AC {v_ac:.2f} / シミュ {v_sim:.2f} km/h')
        r = m.ac_simulate(acc, temp_c=20, dt=dt, max_gear=n24, current_model=sp24)
        s = m.simulate(dict(sp24, attacks=1))
        rows.append(('24V だけ (1 速)' if n24 == 1 else f'24V だけ (ギア 1〜{n24} 速)', r['laps'][0], s['attacks'][0], r['topKmh'], s['topKmh']))
        rep.ok(close(r['laps'][0]['lapS'], s['attacks'][0]['lapS'], rel=0.01), '24V だけ: 1 周のタイムが鈴鹿シミュと合う',
               f'AC {m.fmt_lap(r["laps"][0]["lapS"])} / シミュ {m.fmt_lap(s["attacks"][0]["lapS"])}')

    # ギア (ドリブンの歯数)
    gear_rows = []
    teeth_list = b.FINAL_TEETH if not quick else (b.FINAL_TEETH[0], b.FINAL_TEETH[-1])
    for teeth in teeth_list:
        ratio = teeth / P['driveTeeth']
        r = m.ac_simulate(acc, temp_c=20, final=ratio / acc.gear1, dt=dt)
        s = m.simulate(dict(sp, gearRatio=ratio, attacks=1))
        gear_rows.append((teeth, r['laps'][0]['lapS'], s['attacks'][0]['lapS']))
        rep.ok(close(r['laps'][0]['lapS'], s['attacks'][0]['lapS'], rel=lap_tol), f'ギア {P["driveTeeth"]}T→{teeth}T の 1 周が鈴鹿シミュと合う ({lap_tol * 100:.0f}% 以内)',
               f'AC {m.fmt_lap(r["laps"][0]["lapS"])} / シミュ {m.fmt_lap(s["attacks"][0]["lapS"])}')

    # 気温 (AC は気温で空気の密度とモーターの力が変わる)
    temp_rows = []
    if not quick:
        for temp in (10, 20, 30):
            r = m.ac_simulate(acc, temp_c=temp, dt=dt)
            temp_rows.append((temp, r['rho'], r['laps'][0]['lapS']))

    # 鈴鹿シミュの 3 回 (電池が減っていく本来の計算)
    full3 = m.simulate(b.sim_params(P))
    return rows, gear_rows, temp_rows, full3


def main():
    ap = argparse.ArgumentParser(description='content/cars/ の Ene-1 の車のデータを確かめる')
    ap.add_argument('--report', help='結果を書くファイル (Markdown)')
    ap.add_argument('--quick', action='store_true', help='走行の比べ方を減らす')
    ap.add_argument('--set', action='append', metavar='名前=値',
                    help='build_car.py --set で作ったときは、同じ値を渡す (例 --set cdA=0.04)')
    ap.add_argument('--cars', default=None, help='確かめる cars フォルダ (build_car.py --out と同じ。省略すると content/cars)')
    args = ap.parse_args()

    global CARS_DIR
    if args.cars:
        CARS_DIR = args.cars
    P = b.parse_set(args.set)
    rep = Report()
    rep.text('# Ene-1 KV-40 car mod の確認')
    rep.text()
    summaries = []
    for car in b.CARS:
        rep.text(f'## {car["id"]} ({car["screen"]})')
        rep.text()
        rep.text('### ファイルの形')
        check_files(car, rep)
        rep.text()
        rep.text('### 値')
        acc = check_values(car, rep, P)
        rep.text()
        rep.text('### 走り (AC と同じ式で、鈴鹿フルコースを止まった状態から 1 周)')
        rows, gear_rows, temp_rows, full3 = check_driving(car, acc, rep, P, args.quick)
        summaries.append((car, rows, gear_rows, temp_rows, full3))
        rep.text()

    # 表 (最初の車で)
    car, rows, gear_rows, temp_rows, full3 = summaries[0]
    rep.text('## 3 輪の転びやすさと小回り (参考)')
    rep.text()
    tip = P['frontTrackM'] / 2 * P['frontWeight'] / P['cgHeightM']
    rep.text(f'- 内側の前輪が浮き始める横の加速度 (止まった状態の計算): {tip:.2f}g '
             f'(= トレッドの半分 {P["frontTrackM"] / 2:g}m x 前輪の重さの割合 {P["frontWeight"]:.3f} / 重心の高さ {P["cgHeightM"]}m)。'
             f'タイヤのグリップ ({P["tyreMuY"]}g) より小さいので、滑るより先に転ぶ')
    rep.text(f'- 最小回転半径: {P["minTurnRadiusM"]}m (前輪の切れ角 約 {b.wheel_angle_deg(P):.1f}°)')
    for kmh in (30, 40, 50, 60):
        v = kmh / 3.6
        rep.text(f'  - {kmh}km/h で転ばずに回れる半径: {v * v / (tip * m.G):.0f}m 以上')
    rep.text()
    # 全開で走ったときのカーブの速さで、転ばずに曲がるのに要る半径。図の半径 (Curve Radius) で足りないカーブ
    acc = m.ACCar(os.path.join(CARS_DIR, car['id'], 'data'))
    trace = m.ac_simulate(acc, temp_c=20, dt=0.02, record=True)['laps'][0]['trace']
    tight = []
    for a, z, radius, name in m.CORNERS:
        vs = [v for d, v in trace if a <= d <= z]
        if vs:
            v = min(vs)
            need = v * v / (tip * m.G)
            if need > radius:
                tight.append((name, radius, v * 3.6, need))
    rep.text('全開 (10A) で走ったときの速さのままで、図の半径 (特別規則の ELEVATION 図の Curve Radius) では転ぶカーブ:')
    rep.text()
    rep.text('| カーブ | 図の半径 | AC の速さ | 転ばずに曲がるのに要る半径 |')
    rep.text('|---|---|---|---|')
    for name, radius, kmh, need in tight:
        rep.text(f'| {name} | {radius:g}m | {kmh:.0f}km/h | {need:.0f}m 以上 |')
    rep.text()
    rep.text(f'ほかのカーブは図の半径で転ばない。重さの配分 (前 {P["frontWeight"] * 10:.2f} : 後 {(1 - P["frontWeight"]) * 10:.2f})・'
             f'重心の高さ ({P["cgHeightM"]}m)・トレッド ({P["frontTrackM"]}m) が変わると、要る半径も変わる。')
    rep.text()
    rep.text('## 鈴鹿シミュとの比べ (気温 20C)')
    rep.text()
    rep.text(f'AC のモーターの力は、電池を {P["acBatteryUsed"] * 100:.0f}% 使った状態の電圧で作っている。'
             'シミュの列は、鈴鹿シミュで電池の状態を同じに固定して 1 周走った値。')
    rep.text()
    rep.text('| 走り方 | AC の 1 周 | シミュの 1 周 | AC の最高速 | シミュの最高速 | 燃料計 (100mAh/L) | AC の力をモーターで出す電流の積算 | シミュの使用量 |')
    rep.text('|---|---|---|---|---|---|---|---|')
    for name, lap, sl, top_ac, top_sim in rows:
        rep.text(f'| {name} | {m.fmt_lap(lap["lapS"])} | {m.fmt_lap(sl["lapS"])} | {top_ac:.1f} km/h | {top_sim:.1f} km/h | '
                 f'{lap["fuelL"] * P["batteryGaugeMahPerL"]:.0f} mAh | {lap["mAh"]:.0f} mAh | {sl["mAh"]:.0f} mAh |')
    rep.text()
    rep.text('| ドリブンの歯数 | AC の 1 周 | シミュの 1 周 |')
    rep.text('|---|---|---|')
    for teeth, lac, lsim in gear_rows:
        rep.text(f'| {teeth}T | {m.fmt_lap(lac)} | {m.fmt_lap(lsim)} |')
    if temp_rows:
        rep.text()
        rep.text('| AC の気温 | 空気の密度 | AC の 1 周 (全開) |')
        rep.text('|---|---|---|')
        for temp, rho, lap in temp_rows:
            rep.text(f'| {temp}C | {rho:.3f} kg/m3 | {m.fmt_lap(lap)} |')
    rep.text()
    laps3 = ' / '.join(m.fmt_lap(a['lapS']) for a in full3['attacks'])
    rep.text(f'鈴鹿シミュの本来の計算 (電池が減っていく、10A 全開、3 回): {laps3}、合計 {m.fmt_lap(full3["totalLapS"])}、'
             f'{full3["usedMah"]:.0f} mAh。AC は電池が減っても力が変わらないので、3 回とも同じくらいのタイムになる。')
    rep.text()
    rep.text(f'**{rep.checks} 項目のうち、だめなもの {rep.fails}**')

    out = '\n'.join(rep.lines) + '\n'
    print(out)
    if args.report:
        with open(args.report, 'w', encoding='utf-8') as f:
            f.write(out)
    return 1 if rep.fails else 0


if __name__ == '__main__':
    m.safe_output()
    sys.exit(main())
