#!/usr/bin/env python3
"""Ene-1 KV-40 の Assetto Corsa car mod のデータを作る

使い方:
  python3 tools/build_car.py                          content/cars/ に車 (3 輪の ene1_kv40) を書き出す
  python3 tools/build_car.py --set cdA=0.04           値を変えて作り直す (名前は下の PARAMS)
  python3 tools/build_car.py --list                   値と出どころの一覧を出す
  python3 tools/build_car.py --check                  リポジトリの content/cars/ が、いまの値で作ったものと同じか確かめる (CI 用)

値の多くは、guri0311/ene1 リポジトリの鈴鹿シミュ (tools/suzuka_sim/suzuka-sim.js) と同じ。
鈴鹿シミュの値を変えたら、ここも合わせる。3D モデルは model/ にあるもの (チームのカウルから作った) で、ここでは作らない。
音・影・ドライバーは tools/install_car.py がほかの車から借りる (3D モデルと当たり判定は model/ のもの)。

書き出す ini と lut は ASCII だけで、コメントは行の頭の ';' にする (AC の読み取りに合わせる。
値の後ろにコメントを書くと、ファイル名に空白が付くことがある)。
"""

import argparse
import filecmp
import json
import math
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ene1model as m  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ---------------------------------------------------------------------------
#  値 (名前、値、単位、出どころ、説明)
#   出どころ: チーム = チームから聞いた値 / 資料 = 規則書・メーカーの特性図 / 写真 = 車の写真から /
#            見積もり = 仮の値 (実測で置き換える)。鈴鹿シミュと同じ値は、向こうの DEFAULTS と同じ出どころ
PARAM_TABLE = [
    # ---- 鈴鹿シミュと同じ値 (車と電池) ----
    ('massKg', 85.5, 'kg', 'チーム', '総重量 (ドライバー込み。2026-11 に 3 輪の荷重を測った: 左 31・右 31・後 23.5kg)'),
    ('crr', 0.003, '', '見積もり', '転がり抵抗係数 (上位チーム並み)'),
    ('cdA', 0.075 * 0.215, 'm2', 'チーム', '空気抵抗係数 x 前面投影面積 (2026-11 にチームから: Cd 0.075 x A 0.215m2 = 0.016125)'),
    ('tireDiameterM', 0.348, 'm', 'チーム', 'タイヤの外径 (IRC EC-R 14 インチ。14x1.75 = ETRTO 47-254 として 254 + 2 x 47 = 348mm。太さは見積もり)'),
    ('tyrePressureBar', 4.9, 'bar', 'チーム', 'タイヤの空気圧'),
    ('driveTeeth', 20, '', 'チーム', 'ドライブスプロケットの歯数 (2026-12-01 の可変界磁の実験のときの歯数。前は 25)'),
    ('drivenTeeth', 60, '', 'チーム', 'ドリブンスプロケットの歯数'),
    ('chainEff', 0.97, '', '見積もり', 'チェーンの効率'),
    ('ctrlEff', 0.97, '', '見積もり', 'コントローラーの効率'),
    ('motorMaxA', 50.0, 'A', 'チーム', 'コントローラーがモーターに流す電流の上限 (発進の力を決める。2026-12-03 にチームから: 最大 50A くらい。前は 30A の見積もり)'),
    ('maxDuty', 0.98, '', '見積もり', 'コントローラーが出せる電圧の割合'),
    ('fieldRatios', m.FIELD['v24'], '', 'チーム',
     '可変界磁の 0〜6 段の界磁 (メーカーの特性図の界磁に対する割合)。2026-12-01 のチームの実験 (20T→60T、24V、後輪を浮かせて空転、'
     'アクセル 100%) の電圧と速さから、無負荷の速さが合うように出した (ene1model.FIELD_TEST)。0 段でも特性図より約 11% 速く回り、'
     '6 段で回転数は 0 段の約 1.35 倍まで'),
    ('fieldSteps', 7, '段', 'チーム', '可変界磁の段の数 (0〜6 段)'),
    ('fieldGears', 0, '', 'チーム',
     '可変界磁を AC のギアにするか。0 = 自動 (速さごとにいちばん力の出る段を選んだトルクを power.lut に入れる。'
     '2026-12-01 にチームから: 可変界磁は最初のように自動、ギアは 1 速 = 24V・2 速 = 48V)。1 = 24V の 0〜6 段をギアにする'),
    ('fieldLoss', 0.0, '', '見積もり', '界磁を弱めたときに増える銅損の割合 (2026-11-30 に 2.0 から 0 にした。根拠がなく、AC のギアにも入れられないため)'),
    ('gears48Steps', [0], '段', 'チーム',
     '48V (40 本直列) に切り替えたときのギア (24V のギアのあと)。2026-12-01 にチームから: 1 速 = 24V、2 速 = 48V。'
     '可変界磁が自動 (fieldGears = 0) なら 48V でもいちばん力の出る段を選ぶので、数は 48V のギアの数だけを決める ([0] で 1 つ)。'
     'fieldGears = 1 なら、48V のギアにする界磁の段の番号。[] にすると 24V だけの車になる'),
    ('series', 20, '本', 'チーム', '電池の直列の数'),
    ('parallel', 2, '本', 'チーム', '電池の並列の数'),
    ('fullCellV', 1.43, 'V', 'チーム', '満充電で走る前の電池 1 本の電圧 (2026-12-01 にチームから: 24V の初期電圧 28.6V / 20 本)'),
    ('cellMah', 1900.0, 'mAh', '見積もり', '電池 1 本の容量 (エネループ スタンダードの最小容量)'),
    ('cellOhm', 0.020, 'ohm', 'チーム', '電池 1 本の内部抵抗'),
    ('maxCurrentA', 10.0, 'A', 'チーム', '電池から取る電流の上限 (ブレーカー 10A)'),
    ('airDensity', 1.2, 'kg/m3', '見積もり', '空気の密度。AC を 20C で走らせたときに、この密度と同じ空気抵抗になるように Cd を合わせる'),
    # ---- AC のためだけの値 ----
    ('ersBoostA', 12.0, 'A', 'チーム',
     'ERS (KERS のボタン) を押している間の電池の電流の上限 (鈴鹿シミュの「上りだけ 12A」。2026-11-30 にチームから)'),
    ('ersKjPerLap', None, 'kJ', '計算',
     'ERS で 1 周に足せる仕事 (ブレーカーの熱の代わり)。省略 (None) なら鈴鹿シミュの「上りだけ 12A」(boostA = ersBoostA、'
     '24V と 48V を切り替え、電池の状態は acBatteryUsed に固定、1 回目) で、12A に上げて増えた力 x 速さ を 1 周で足したもの '
     '(上りで約 48 秒、約 1.78kJ)。--set ersKjPerLap=1.5 のように決めた値も入れられる'),
    ('acBatteryUsed', 0.17, '', '見積もり',
     'AC のモーターの力を決める電池の状態 (使った割合)。0.17 で 1 周のタイムが鈴鹿シミュの 3 回の平均 (24V と 48V を切り替え、可変界磁は自動で 6:19) と同じになる'),
    ('batteryGaugeMahPerL', 100.0, 'mAh/L', '見積もり', 'AC の燃料計の 1L を電池の何 mAh とするか (燃料計を電池の残りの目安にする)'),
    ('frontalAreaM2', 0.215, 'm2', 'チーム', '前面投影面積 (2026-11 にチームから)。CdA は変えずに Cd を決めるのに使う'),
    ('wheelbaseM', 1.08, 'm', 'チーム', 'ホイールベース (規則は 1.0m 以上。2026-12-01 にチームから。前は 1.61m と聞いていた)'),
    ('frontTrackM', 0.40, 'm', 'チーム', 'トレッド (前 2 輪の間。規則は 0.38m 以上。2026-12-01 にチームから。前は 0.41m)'),
    ('bodyLengthM', 2.68, 'm', 'チーム', '全長 (規則は 3.5m 以下。2026-12-01 にチームから)。物理には使わず、規則と寸法の確かめに使う'),
    ('bodyWidthM', 0.51, 'm', 'チーム', '全幅 (規則は 1.7m 以下。2026-12-01 にチームから)。前面投影面積はこれ x 全高より小さい'),
    ('bodyHeightM', 0.48, 'm', 'チーム', '全高 (規則は 1.8m 以下。2026-12-01 にチームから)。ドライバーの目の高さはこれより低くする'),
    ('groundClearanceM', 0.031, 'm', 'チーム', '地面から車体の底まで (2026-12-01 にチームから。前は 0.06m の見積もり)。当たり判定の箱の底の高さ'),
    ('noseToFrontAxleM', 1.00, 'm', 'チーム', '車体の先端から前輪の中心まで (2026-12-01 にチームから)'),
    ('eyeFromNoseM', 1.70, 'm', 'チーム', 'ドライバーの目の位置: 車体の先端から後ろへ (2026-12-01 にチームから)'),
    ('eyeHeightM', 0.35, 'm', 'チーム', 'ドライバーの目の高さ (地面から。2026-12-01 にチームから。前は 0.40m の見積もり)'),
    ('cgHeightM', 0.17, 'm', 'チーム', '重心の高さ (地面から。ドライバーと車輪も入れた全体。2026-11 に 0.20 から 0.17 に下げた)'),
    ('frontWeight', 62.0 / 85.5, '', 'チーム', '前輪 2 本にかかる重さの割合 (測った荷重 左 31 + 右 31 = 62kg / 合計 85.5kg、前 7.25 : 後 2.75)'),
    ('frontHubKg', 2.0, 'kg', '見積もり', '前輪 1 本ぶんのばね下の重さ (ホイール・タイヤ・ハブ・ブレーキ)'),
    ('rearHubKg', 3.0, 'kg', '見積もり', '後輪 1 本ぶんのばね下の重さ (スプロケット込み)'),
    ('frontWheelInertia', 0.020, 'kg*m2', '見積もり', '前輪 1 本の回転の慣性モーメント (14 インチのホイールとタイヤ。20 インチの 0.04 を半径の 2 乗で小さくした)'),
    ('rearWheelInertia', 0.025, 'kg*m2', '見積もり', '後輪 1 本の回転の慣性モーメント (スプロケット込み)'),
    ('motorInertia', 0.003, 'kg*m2', '見積もり', 'モーターの回転子の慣性モーメント (AC で安定するように少し大きめ)'),
    ('tyreRate', 70000.0, 'N/m', '見積もり', 'タイヤ 1 本の縦のばね (4.9bar の 47mm 幅のタイヤ)'),
    ('tyreMuY', 0.90, '', '見積もり', 'タイヤの横のグリップ (摩擦係数。2026-11 に 0.85 から少し上げた)'),
    ('tyreMuX', 0.95, '', '見積もり', 'タイヤの前後のグリップ (摩擦係数。2026-11 に 0.90 から少し上げた)'),
    ('hubHz', 50.0, 'Hz', '見積もり',
     'サスペンションはない (チーム)。AC にはばねが要るので、ばね下の振動数がこの値になる硬さにする '
     '(AC が安定して計算できる範囲でいちばん硬い。上下に揺れるのはほとんどタイヤのつぶれ)'),
    ('minTurnRadiusM', 8.0, 'm', 'チーム', '最小回転半径。前輪の切れ角は asin(ホイールベース / これ) で約 7.8 度'),
    ('steerLockDeg', 90.0, 'deg', '見積もり', 'ハンドルを片側に回せる角度 (AC のハンドルの回る範囲)'),
    ('frontBrakeNm', 60.0, 'N*m', '見積もり',
     '前 2 輪のディスクブレーキ 1 つの強さ (いちばん強く握ったとき)。前 2 輪がディスクで後輪がワイヤーなのはチーム'),
    ('rearBrakeNm', 40.0, 'N*m', '見積もり', '後輪のワイヤー (ケーブル) で引くブレーキの強さ (ディスクより弱いと見積もった)'),
]
PARAMS = {k: v for k, v, *_ in PARAM_TABLE}

# 作る車: 3 輪 (前 2 輪で曲がり、後ろ 1 輪をチェーンで駆動。チーム)。
# AC の車はタイヤが 4 本なので、後輪は 2 本を 2cm 離して並べて 1 本に見立てる
CARS = [
    {
        'id': 'ene1_kv40', 'screen': 'Ene-1 KV-40', 'short': 'KV-40',
        'skin': 'default', 'skin_name': 'Ene-1 KV-40',
        'note': '3 輪 (前 2 輪で曲がり、後ろ 1 輪をチェーンで駆動)。AC では後輪を 2 本 (2cm 離す) に分けて 1 本に見立てる',
    },
]

# 1 本の後輪を見立てる 2 本の間隔 [m]
REAR_TRACK_3W = 0.02

# セットアップで選べるドリブンスプロケットの歯数 (ドライブは driveTeeth)。48V に切り替えるなら 60T より大きな歯
# (低いギア) が少し速く、ダンロップで止まっても再発進できる。24V だけなら小さな歯 (高いギア) のほうが速い
FINAL_TEETH = (44, 48, 52, 56, 60, 64, 68, 72)

# power.lut とリミッターの回転数の上限 [rpm]。可変界磁を自動にすると、24V でも 0 段の約 1.35 倍まで回る
RPM_MAX = 3400

# 見積もりの寸法 [m]: ステアリングのアームの長さ
STEER_ARM = 0.07

# サスペンションのアームの長さ (横の長さ) [m] (見積もり。本物にはサスペンションがない)。前は車体の内側へ。
# 後ろは 2 本の AC のタイヤが 2cm しか離れていないので、内側へのばすと車の真ん中を越えて反対側に出る。
# そこで後ろは外側へのばす (後輪を両側からはさむフレームのつもり。長さと形は前と同じで、左右を逆にしただけ)
SUSP_ARM_M = 0.12

# 3D モデル (model/ene1_kv40.kn5。model/src/build.py がチームのカウルから作った) の形のうち、カメラの位置に使うもの [m]。
# 先端の位置は noseToFrontAxleM から決まる (kn5 の先端 Z = +1.282 と合う)
MODEL_NOSE_TIP_Y = 0.161          # 先端の地面からの高さ
MODEL_CANOPY_FROM_NOSE = 0.705    # キャノピー (前の透明な所) の真ん中の後ろの端: 先端から後ろへ (kn5 の Z = +0.577)
MODEL_CANOPY_Y = 0.448            # その 5cm 前のキャノピーの高さ (真ん中)

# colliders.ini の箱 (車体の底が地面とこするのを見る)。車体の底の形に合わせて前後に 4 つ並べる。
# (前の端の Z, 後ろの端の Z, 幅) [m]。Z は 3D モデルの Z (重心から前が +)。幅は、その区間で地面から
# 0.031〜0.111m の高さの車体の幅のいちばん狭い所 (model/src/collider.py が出す表) を cm で切り下げた。
# 車体の先端 (+0.95 より前) は底が上がっているので箱を置かない。後ろの端の 15cm は細すぎるので置かない
BOTTOM_BOXES = [
    (0.95, 0.55, 0.32),     # 前輪の前
    (0.55, -0.45, 0.34),    # 前輪のあたり〜真ん中 (前輪のタイヤハウスの穴の所で狭い)
    (-0.45, -0.85, 0.24),   # 後輪のあたり
    (-0.85, -1.25, 0.06),   # 後ろの細い所
]
BOTTOM_BOX_H = 0.08

# AC の空気の密度は気温で決まり (1.2922 - 0.0041 x 気温)、エンジン (ここではモーター) のトルクにも
# 密度 x 0.8263 が掛かる。20C でトルクの係数がちょうど 1 になるので、AC は 20C で走らせる前提にし、
# そのときの空気抵抗が鈴鹿シミュ (airDensity) と同じになるように Cd を合わせる
AC_TEMP_C = 20.0
AC_RHO = 1.2922 - 0.0041 * AC_TEMP_C

HEADER = (
    '; Ene-1 KV-40 for Assetto Corsa - generated by tools/build_car.py\n'
    '; Do not edit this file by hand: change the values in tools/build_car.py and run it again.\n'
)


def fmt(x, nd=6):
    """数字を短く書く (末尾の 0 を取る)"""
    if isinstance(x, int):
        return str(x)
    s = f'{x:.{nd}f}'
    if '.' in s:
        s = s.rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def vec(*xs, nd=5):
    return ','.join(fmt(x, nd) for x in xs)


def ini_text(sections, comment=None):
    """[(section, [(key, value) or (';', comment)])] から ini の文字列を作る"""
    out = [HEADER]
    if comment:
        for line in comment.strip('\n').split('\n'):
            out.append(f'; {line}\n' if line else ';\n')
    for name, items in sections:
        out.append(f'\n[{name}]\n')
        for k, v in items:
            if k == ';':
                out.append(f'; {v}\n')
            else:
                out.append(f'{k}={v}\n')
    text = ''.join(out)
    text.encode('ascii')  # ASCII 以外が混ざっていたらここで止める
    return text


def lut_text(rows, nd=4):
    return ''.join(f'{fmt(x, 3)}|{fmt(y, nd)}\n' for x, y in rows)


# ---------------------------------------------------------------------------
#  計算

def wheel_angle_deg(P):
    """前輪の切れ角 [deg]。外側の前輪が最小回転半径の円を回るとして asin(ホイールベース / 最小回転半径)"""
    return math.degrees(math.asin(P['wheelbaseM'] / P['minTurnRadiusM']))


def sim_params(P):
    """鈴鹿シミュのモデルに渡す値"""
    return {
        'massKg': P['massKg'], 'crr': P['crr'], 'cdA': P['cdA'], 'airDensity': P['airDensity'],
        'tireDiameterM': P['tireDiameterM'], 'gearRatio': P['drivenTeeth'] / P['driveTeeth'],
        'chainEff': P['chainEff'], 'ctrlEff': P['ctrlEff'], 'motorMaxA': P['motorMaxA'], 'maxDuty': P['maxDuty'],
        'fieldRatios': list(P['fieldRatios']), 'fieldSteps': int(P['fieldSteps']), 'fieldLoss': P['fieldLoss'],
        'series': int(P['series']), 'parallel': int(P['parallel']), 'fullCellV': P['fullCellV'],
        'cellMah': P['cellMah'], 'cellOhm': P['cellOhm'],
        'maxCurrentA': P['maxCurrentA'],
        # AC のギアには 48V の段もあり、いちばん力の出るギアを選ぶ運転なので、鈴鹿シミュでは「24V で足りないときだけ 48V」
        'switch48': 'best' if P['gears48Steps'] else None,
        # 可変界磁をギアにしたとき (fieldGears = 1)、AC の 48V のギアは gears48Steps の段だけなので、鈴鹿シミュの 48V も
        # その段だけにする。自動 (fieldGears = 0) なら、48V でもいちばん力の出る段を選ぶ (0〜6 段すべて)
        'steps48': [int(x) for x in P['gears48Steps']] if int(P['fieldGears']) and P['gears48Steps'] else None,
    }


def field_ratios(P):
    """可変界磁の段ごとの界磁を、0 段 (弱めない) を 1 とした割合で (1 速 = 0 段 = 1)。AC ではこれをギア比にする:
    界磁を 0 段の k 倍に弱めたモーターは、0 段のモーターを 1/k 倍の回転数で回し、トルクを k 倍して出すのとほぼ同じ
    (逆起電力 = k x Ke x 回転数、トルク = k x Ke x 電流)。違いは、弱めたときに増える銅損 (fieldLoss) が入らないこと"""
    if not int(P['fieldGears']):
        return [1.0]                 # 可変界磁は自動 (power.lut に入っている)
    ks = m.field_list(sim_params(P))
    return [round(k / ks[0], 4) for k in ks]


def gears_48v(P, curve):
    """48V に切り替えたときの段 (gears48Steps) を、AC のギア比に直す。AC の power.lut は 24V の 0 段のモーター
    なので、48V は「電圧が 2 倍の分だけ、界磁をさらに弱めたモーター」のギアで表す。電池の電流で力が決まる所では
    どのギアでも出力はほぼ同じなので、平らな所の全開の速さ (タイヤの力 = 抵抗) が鈴鹿シミュの 48V と同じになる
    ギア比にする。低い速さ (約 20km/h より下) では、このギアは本物の 48V より力が小さくなる"""
    steps = [int(x) for x in P['gears48Steps']]
    if not steps:
        return []
    sp = dict(m.SIM_DEFAULTS)
    sp.update(sim_params(P))
    sp['freezeBatteryAt'] = P['acBatteryUsed']
    p48 = m.params_48v(sp)
    bat48 = m.Battery(p48)
    cap48 = sp['maxCurrentA'] * p48['parallel'] / sp['parallel']
    rw = sp['tireDiameterM'] / 2
    final = sp['gearRatio']
    out = []
    for s in steps:
        # 可変界磁が自動なら、48V でもいちばん力の出る段を選ぶ (0〜6 段すべて)
        ps = dict(p48) if not int(P['fieldGears']) else dict(p48, fieldRatios=[m.FIELD['v48'][s]], fieldSteps=1)
        res = lambda v: 0.5 * sp['airDensity'] * sp['cdA'] * v * v + sp['crr'] * sp['massKg'] * m.G
        lo, hi = 1.0, 80.0          # 鈴鹿シミュの 48V (この段だけ) の平らな所の全開の速さ
        for _ in range(60):
            v = (lo + hi) / 2
            if m.drive(1e9, v, 0.0, bat48, ps, cap48)['force'] > res(v):
                lo = v
            else:
                hi = v
        v_top = lo
        f_ac = lambda g: m.interp(curve, v_top / rw * final * g * 60 / (2 * math.pi)) * g * final / rw
        # 大きいギア比から下げていき、AC の力が抵抗に届くいちばん大きいギア比 (電圧の壁のところ) を探す。
        # ドリブンの歯が小さい (52T 以下) と、平らな所の 48V の全開は電流で決まり (電圧の壁より手前)、48V のほうが
        # 銅損が小さいぶん、24V の power.lut のどこを使っても力が少しだけ届かない。そのときは、平らな所の全開の速さで
        # AC の力がいちばん大きくなるギア比にする (前は 0.05 まで下げてしまった)。power.lut の出力は 1600〜2450rpm で
        # ほぼ平ら (差 0.3% ほど) なので、いちばん大きい力から 0.2% 以内のうち、いちばん大きいギア比 (電圧の壁に近い所。
        # 遅い所の力が大きい) を選ぶ
        grid = [round(1.0 - 0.0001 * i, 4) for i in range(9500)]
        g = next((x for x in grid if f_ac(x) >= res(v_top)), None)
        if g is None:
            f_best = max(f_ac(x) for x in grid)
            g = next(x for x in grid if f_ac(x) >= f_best * (1 - 0.002))
        out.append(g)
    return out


def all_gears(P, curve):
    """AC のギア比: 24V のギア (可変界磁が自動 (fieldGears = 0) なら 1 速だけ、fieldGears = 1 なら 1〜7 速 = 界磁の 0〜6 段)、
    そのあと = 48V のギア (gears48Steps)"""
    return field_ratios(P) + gears_48v(P, curve)


TORQUE_GRID = list(range(0, 1600, 10)) + list(range(1600, 3000, 2)) + list(range(3000, RPM_MAX + 1, 50))


def motor_torque_points(P, boost_a=None):
    """全開のときのモーター軸のトルク x チェーンの効率 [N*m] を、モーターの回転数 [rpm] ごとに (TORQUE_GRID の点。減らす前)。
    可変界磁は自動 (fieldGears = 0。回転数ごとにいちばん力の出る段)、fieldGears = 1 なら 0 段 (弱めない)。
    鈴鹿シミュの drive() で、電池を acBatteryUsed だけ使った状態の電圧で計算する。boost_a は電池の電流の上限 (省略すると maxCurrentA)"""
    sp = dict(m.SIM_DEFAULTS)
    sp.update(sim_params(P))
    sp['freezeBatteryAt'] = P['acBatteryUsed']
    if int(P['fieldGears']):
        sp['fieldSteps'] = 1         # 可変界磁はギアで表す (power.lut は 0 段)
    bat = m.Battery(sp)
    rw = sp['tireDiameterM'] / 2
    ratio = sp['gearRatio']
    cap = sp['maxCurrentA'] if boost_a is None else boost_a

    def torque(rpm):
        w = rpm * 2 * math.pi / 60
        v = w / ratio * rw
        f = m.drive(1e9, v, 0.0, bat, sp, cap)['force']
        return f * rw / ratio

    return [(float(r), torque(r)) for r in TORQUE_GRID]


def motor_torque_curve(P, boost_a=None):
    """power.lut: motor_torque_points を、直線でつないだときのずれが 0.004N*m 以下になるまで減らしたもの。
    AC の power.lut はこの値 (駆動系の損失を引いたトルク。AC の駆動系には効率の項がない)。fieldGears = 1 なら
    界磁を弱めるのは AC のギア (field_ratios) で、power.lut の回転数は「0 段に直した回転数」になる"""
    pts = motor_torque_points(P, boost_a)
    # 0 になってから先は端の点だけ残す
    last_nonzero = max(i for i, (_, t) in enumerate(pts) if t > 1e-6)
    pts = pts[:last_nonzero + 2] + [pts[-1]]
    return simplify(pts, 0.004)


def shift_rpm(k, curve):
    """自動変速 (AC のアシストと AI) のシフトアップの回転数 (0 段に直した回転数)。k はギア比の一覧。
    いまのギアのタイヤの力が、次のギアより小さくなる回転数。段の間隔がそろっていないので、ギアごとに出して
    いちばん低いものにする (早めに上げても力は少し弱いだけだが、遅れると電圧が足りなくなって力が急に落ちる)。
    電池の電流で力が決まる所ではどのギアでも力 (出力) が同じで、power.lut の折れ線の誤差で差が出るので、
    差が 0.2% より小さいときは同じとみなす"""
    if len(k) < 2:
        return 2500.0
    found = []
    for i in range(len(k) - 1):
        q = k[i + 1] / k[i]
        r = 300.0
        while r < RPM_MAX and m.interp(curve, r) >= q * m.interp(curve, r * q) * (1 - 0.002):
            r += 1
        found.append(r)
    return min(found)


def simplify(pts, tol):
    """折れ線の点を、直線でつないだときのずれが tol 以下になるまで減らす (Ramer-Douglas-Peucker)"""
    if len(pts) <= 2:
        return pts
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    worst, idx = -1.0, 0
    for i in range(1, len(pts) - 1):
        x, y = pts[i]
        yl = y0 + (y1 - y0) * (x - x0) / (x1 - x0)
        e = abs(y - yl)
        if e > worst:
            worst, idx = e, i
    if worst <= tol:
        return [pts[0], pts[-1]]
    left = simplify(pts[:idx + 1], tol)
    right = simplify(pts[idx:], tol)
    return left[:-1] + right


def geometry(P):
    """重さの配分・ばね・車高の計算 (AC のタイヤ 1 本ずつ。後輪は 1 本を 2 本に分ける)"""
    g = m.G
    hub_f = P['frontHubKg']
    hub_r = P['rearHubKg'] / 2
    rear_track = REAR_TRACK_3W
    tyre_rate_r = P['tyreRate'] / 2
    inertia_r = P['rearWheelInertia'] / 2
    width_r = 0.047 / 2
    body = P['massKg'] - 2 * hub_f - 2 * hub_r
    # AC の CG_LOCATION はばね上 (ばね下を除いた車体) の前後の配分。ばね下も入れた全体で frontWeight になるようにする
    cg_location = (P['massKg'] * P['frontWeight'] - 2 * hub_f) / body
    sprung_f = body * cg_location / 2 * g               # ばねが支える重さ (AC のタイヤ 1 本) [N]
    sprung_r = body * (1 - cg_location) / 2 * g
    load_f = sprung_f + hub_f * g                       # タイヤにかかる重さ (AC のタイヤ 1 本) [N]
    load_r = sprung_r + hub_r * g
    r = P['tireDiameterM'] / 2
    # サスペンションはないので、ばね下の振動数が hubHz になるいちばん硬いばねにする:
    #   (ばね + タイヤのばね) = ばね下の重さ x (2 pi x hubHz)^2
    w2 = (2 * math.pi * P['hubHz']) ** 2
    spring_f = round(hub_f * w2 - P['tyreRate'], -2)
    spring_r = round(hub_r * w2 - tyre_rate_r, -2)
    assert spring_f > 1.5 * P['tyreRate'] and spring_r > 1.5 * tyre_rate_r, 'hubHz が低すぎて、ばねがタイヤより十分硬くならない'

    # cgHeightM はばね下 (車輪の中心の高さにある) も入れた全体の重心。AC の車体の重心の高さはそこから出す
    r_load_f = r - load_f / P['tyreRate']
    r_load_r = r - load_r / tyre_rate_r
    h_body = (P['massKg'] * P['cgHeightM'] - 2 * hub_f * r_load_f - 2 * hub_r * r_load_r) / body

    def basey(r_load, sprung, k_spring):
        # 車体の重心の高さ = つぶれたタイヤの半径 - BASEY - ばねの縮み (ROD_LENGTH = 0)
        return r_load - sprung / k_spring - h_body

    def damp(k, mass, zeta):
        return 2 * zeta * math.sqrt(k * mass)

    # ダンパーは、ばね下の揺れ (ばね + タイヤのばね と ばね下の重さ) に効くように決める
    def damp_hub(k_spring, k_tyre, hub, zeta):
        return damp(k_spring + k_tyre, hub, zeta)

    return {
        'body': body, 'cg_location': cg_location, 'hub_f': hub_f, 'hub_r': hub_r, 'rear_track': rear_track,
        'load_f': load_f, 'load_r': load_r, 'sprung_f': sprung_f, 'sprung_r': sprung_r,
        'tyre_rate_f': P['tyreRate'], 'tyre_rate_r': tyre_rate_r, 'spring_f': spring_f, 'spring_r': spring_r,
        'inertia_f': P['frontWheelInertia'], 'inertia_r': inertia_r, 'width_f': 0.047, 'width_r': width_r,
        'h_body': h_body, 'r_load_f': r_load_f, 'r_load_r': r_load_r,
        'basey_f': basey(r_load_f, sprung_f, spring_f),
        'basey_r': basey(r_load_r, sprung_r, spring_r),
        'static_f': sprung_f / spring_f, 'static_r': sprung_r / spring_r,
        'damp_bump_f': damp_hub(spring_f, P['tyreRate'], hub_f, 0.4),
        'damp_reb_f': damp_hub(spring_f, P['tyreRate'], hub_f, 0.5),
        'damp_bump_r': damp_hub(spring_r, tyre_rate_r, hub_r, 0.4),
        'damp_reb_r': damp_hub(spring_r, tyre_rate_r, hub_r, 0.5),
        'tyre_damp_f': damp(P['tyreRate'], hub_f, 0.25), 'tyre_damp_r': damp(tyre_rate_r, hub_r, 0.25),
    }


# ---------------------------------------------------------------------------
#  ファイルごとの中身

def nose_z(P, geo):
    """車体の先端の前後の位置 (重心から前が +)。重心から前輪までは ホイールベース x (1 - CG_LOCATION)"""
    return P['wheelbaseM'] * (1 - geo['cg_location']) + P['noseToFrontAxleM']


def eye_z(P, geo):
    """ドライバーの目の前後の位置 (重心から前が +)"""
    return round(nose_z(P, geo) - P['eyeFromNoseM'], 5)


def dash_cam_pos(P, geo):
    """ダッシュボードのカメラ: 3D モデルのキャノピーの真ん中の後ろの端から 5cm 前、キャノピーの 6.5cm 下 (車の中から前が見える所)"""
    return (0, round(MODEL_CANOPY_Y - 0.065 - geo['h_body'], 4), round(nose_z(P, geo) - MODEL_CANOPY_FROM_NOSE + 0.05, 4))


def car_ini(P, car, geo, consumption):
    full_l = P['parallel'] * P['cellMah'] / P['batteryGaugeMahPerL']
    h = geo['h_body']
    steer_ratio = P['steerLockDeg'] / wheel_angle_deg(P)
    return ini_text([
        ('HEADER', [('VERSION', '1')]),
        ('INFO', [('SCREEN_NAME', car['screen']), ('SHORT_NAME', car['short'])]),
        ('BASIC', [
            (';', '3D model: model/ene1_kv40.kn5 (or one borrowed from another car), copied by tools/install_car.py; its origin is on the ground.'),
            ('GRAPHICS_OFFSET', vec(0, -h, 0)),
            ('GRAPHICS_PITCH_ROTATION', '0'),
            (';', f'Total mass with the driver, kg. Body {fmt(geo["body"], 2)} kg + unsprung masses.'),
            (';', f'CG height of the whole car {fmt(P["cgHeightM"])} m, of the body {fmt(h, 4)} m.'),
            ('TOTALMASS', fmt(P['massKg'], 3)),
            (';', 'Box size for the inertia of the body (width, height, length), m.'),
            ('INERTIA', vec(0.45, 0.30, 2.20)),
        ]),
        ('GRAPHICS', [
            (';', f'Driver eyes {fmt(P["eyeFromNoseM"])} m behind the nose and {fmt(P["eyeHeightM"])} m above the ground (team).'),
            ('DRIVEREYES', vec(0, P['eyeHeightM'] - h, eye_z(P, geo))),
            ('ONBOARD_EXPOSURE', '30'),
            ('OUTBOARD_EXPOSURE', '30'),
            ('ON_BOARD_PITCH_ANGLE', '-3'),
            (';', 'Bumper camera 5 cm in front of the nose of the 3D model (the nose is noseToFrontAxleM ahead of the front axle).'),
            ('BUMPER_CAMERA_POS', vec(0, round(MODEL_NOSE_TIP_Y - h, 3), round(nose_z(P, geo) + 0.05, 4))),
            ('BUMPER_CAMERA_PITCH', '0'),
            ('BONNET_CAMERA_POS', vec(0, 0.35, 0.40)),
            ('BONNET_CAMERA_PITCH', '-3'),
            ('CHASE_CAMERA_PITCH', '0'),
            ('MIRROR_POSITION', vec(0, 0.40, 0.30)),
            ('VIRTUAL_MIRROR_ENABLED', '1'),
            ('SHAKE_MUL', '1'),
            ('USE_ANIMATED_SUSPENSIONS', '0'),
            (';', 'The fuel gauge is used as a battery gauge (1 L = '
                  f'{fmt(P["batteryGaugeMahPerL"])} mAh).'),
            ('FUEL_LIGHT_MIN_LITERS', fmt(round(full_l * 0.1, 1))),
        ]),
        ('CONTROLS', [
            ('FFMULT', '4'),
            ('STEER_ASSIST', '1'),
            (';', f'Steering wheel lock from centre to one side, deg. The front wheels turn '
                  f'{wheel_angle_deg(P):.2f} deg at most (lock / ratio): minimum turning radius {fmt(P["minTurnRadiusM"])} m.'),
            ('STEER_LOCK', fmt(P['steerLockDeg'])),
            ('STEER_RATIO', fmt(steer_ratio, 4)),
            (';', f'Rack travel per degree of front wheel angle: steering arm {fmt(STEER_ARM)} m x pi / 180.'),
            ('LINEAR_STEER_ROD_RATIO', fmt(STEER_ARM * math.pi / 180, 6)),
        ]),
        ('FUEL', [
            (';', f'Battery gauge: 1 L = {fmt(P["batteryGaugeMahPerL"])} mAh, full = '
                  f'{fmt(P["parallel"] * P["cellMah"])} mAh.'),
            (';', 'AC burns rpm x gas x CONSUMPTION / 1000 L per second. CONSUMPTION is chosen so that one'),
            (';', 'full-throttle lap of Suzuka uses as much as the Suzuka simulation (an approximation).'),
            ('CONSUMPTION', fmt(consumption, 7)),
            ('FUEL', fmt(full_l, 2)),
            ('MAX_FUEL', fmt(full_l, 2)),
        ]),
        ('FUEL_EXT', [
            (';', 'The "fuel" is electric charge: almost no mass.'),
            ('KG_PER_LITER', '0.0001'),
        ]),
        ('FUELTANK', [('POSITION', vec(0, -0.10, -0.30))]),
        ('RIDE', [
            (';', f'Ride height is measured at the bottom of the body: {fmt(P["groundClearanceM"] * 1000)} mm above the ground (team).'),
            ('PICKUP_FRONT_HEIGHT', fmt(-(h - P['groundClearanceM']), 3)),
            ('PICKUP_REAR_HEIGHT', fmt(-(h - P['groundClearanceM']), 3)),
        ]),
        ('PIT_STOP', [
            ('TYRE_CHANGE_TIME_SEC', '10'),
            ('FUEL_LITER_TIME_SEC', '0.5'),
            ('BODY_REPAIR_TIME_SEC', '2'),
            ('ENGINE_REPAIR_TIME_SEC', '2'),
            ('SUSP_REPAIR_TIME_SEC', '2'),
        ]),
    ], comment=f'{car["note_en"]}')


def engine_ini(P, coast_torque):
    return ini_text([
        ('HEADER', [
            ('VERSION', '1'),
            ('POWER_CURVE', 'power.lut'),
            ('COAST_CURVE', 'FROM_COAST_REF'),
        ]),
        ('ENGINE_DATA', [
            ('ALTITUDE_SENSITIVITY', '0'),
            (';', 'Motor rotor inertia, kg m2.'),
            ('INERTIA', fmt(P['motorInertia'])),
            (';', 'Motor rpm. The torque curve reaches zero before the limiter.'),
            ('LIMITER', str(RPM_MAX)),
            ('LIMITER_HZ', '30'),
            (';', 'Kept very low: below MINIMUM AC pushes the "engine" with 15 Nm to keep it idling.'),
            ('MINIMUM', '20'),
        ]),
        ('COAST_REF', [
            (';', 'Motor drag when coasting (iron loss and bearings, about 10 W at 1780 rpm).'),
            ('RPM', '1780'),
            ('TORQUE', fmt(coast_torque, 4)),
            ('NON_LINEARITY', '0'),
        ]),
        ('COAST_DATA', [
            (';', 'Obsolete section, kept like the Kunos sample car.'),
            ('COAST0', '0'),
            ('COAST1', '0'),
            ('COAST', '0'),
        ]),
        ('COAST_CURVE', [
            (';', 'Obsolete section, kept like the Kunos sample car.'),
            ('FILENAME', 'coast.lut'),
        ]),
        ('DAMAGE', [
            ('TURBO_BOOST_THRESHOLD', '10'),
            ('TURBO_DAMAGE_K', '0'),
            ('RPM_THRESHOLD', '3000'),
            ('RPM_DAMAGE_K', '0'),
        ]),
    ], comment=(
        'Electric motor Mitsuba M1048 (24 V) with automatic advance and a variable field, modelled as an engine.\n'
        'power.lut = full-throttle motor torque x chain efficiency at 24 V, at the battery state\n'
        'used by the AC model (see acBatteryUsed in tools/build_car.py). Battery current limit 10 A (breaker).\n'
        'The gears are 24 V and 48 V (drivetrain.ini): rpm here is the motor rpm at 24 V. With fieldGears = 0 the variable\n'
        'field is automatic: at each rpm the torque is that of the field step giving the most force (team test 2026-12-01).'))


def drivetrain_ini(P, k, up_rpm):
    ratio = P['drivenTeeth'] / P['driveTeeth']
    n24 = len(field_ratios(P))
    # 自動変速: シフトアップは up_rpm。シフトダウンは、シフトアップした直後の回転数より少し下 (行ったり来たりしない)
    step = min(k[i + 1] / k[i] for i in range(len(k) - 1)) if len(k) > 1 else 1.0
    down_rpm = round(up_rpm * step * 0.95, -1)
    ks = m.field_list(sim_params(P))
    w_nl = (P['maxDuty'] * 24 - m.MOTOR.r_droop * m.MOTOR.i_fric) / (m.MOTOR.ke * ks[0])
    gears = [(';', f'Gear 1 = battery 24 V (20 cells x 2) (no-load at field step 0: {w_nl / ratio * P["tireDiameterM"] / 2 * 3.6:.1f} km/h at 24 V).')]
    if not int(P['fieldGears']):
        gears.append((';', 'The variable field (steps 0-6, team test 2026-12-01) is automatic: power.lut uses the best step at each rpm.'))
    if n24 > 1:
        gears += [
            (';', f'Gears 1-{n24} are the steps 0-{n24 - 1} of the variable field of the motor at 24 V.'),
            (';', 'A field weakened to k x step 0 turns like the step-0 motor geared up by k: gear ratio = k.'),
            (';', 'The steps come from the team test of 2026-12-01 (no-load speeds with the wheel in the air).'),
        ]
    if len(k) > n24:
        steps48 = ', '.join(str(int(x)) for x in P['gears48Steps'])
        gears += [
            (';', f'Gear {n24 + 1}{"-" + str(len(k)) if len(k) > n24 + 1 else ""} = battery switched to 48 V (40 cells in series), '
                  + ('the variable field automatic as at 24 V (team).' if not int(P['fieldGears']) else f'field step {steps48} (team).')),
            (';', 'The team switches between 24 V and 48 V while driving. 48 V is shown as a lower gear ratio:'),
            (';', 'the same power, but the motor can turn twice as fast. Below about 20 km/h this gear is too weak'),
            (';', '(the real 48 V car is as strong as 24 V there), so start in gear 1 and shift up to 48 V at speed.'),
        ]
    gears += [
        ('COUNT', str(len(k))),
        (';', 'The real car has no reverse; this one is only to get unstuck in AC.'),
        ('GEAR_R', '-1'),
    ]
    for n, kk in enumerate(k, 1):
        gears.append((f'GEAR_{n}', fmt(kk, 4)))
    gears += [
        (';', f'Sprockets {P["driveTeeth"]}T -> {P["drivenTeeth"]}T. Other ratios in final.rto.'),
        ('FINAL', fmt(ratio, 4)),
    ]
    return ini_text([
        ('HEADER', [('VERSION', '3')]),
        ('TRACTION', [('TYPE', 'RWD')]),
        ('GEARS', gears),
        ('DIFFERENTIAL', [
            (';', 'Locked: the two AC rear wheels act as the one real rear wheel.'),
            ('POWER', '1'),
            ('COAST', '1'),
            ('PRELOAD', '0'),
        ]),
        ('GEARBOX', [
            (';', 'Switching the field is electric: shift as fast as AC allows, with no throttle cut.'),
            ('CHANGE_UP_TIME', '10'),
            ('CHANGE_DN_TIME', '10'),
            ('AUTO_CUTOFF_TIME', '0'),
            ('SUPPORTS_SHIFTER', '0'),
            ('VALID_SHIFT_RPM_WINDOW', '3000'),
            ('CONTROLS_WINDOW_GAIN', '0.4'),
            ('INERTIA', '0.002'),
        ]),
        ('CLUTCH', [
            (';', 'There is no clutch on the real car. Keep it closed (auto clutch off) for direct drive.'),
            ('MAX_TORQUE', '15'),
        ]),
        ('AUTOCLUTCH', [
            (';', 'AC logs an error when FORCED_ON is missing.'),
            ('FORCED_ON', '0'),
            ('UPSHIFT_PROFILE', 'NONE'),
            ('DOWNSHIFT_PROFILE', 'NONE'),
            ('USE_ON_CHANGES', '0'),
            ('MIN_RPM', '30'),
            ('MAX_RPM', '120'),
        ]),
        ('AUTOBLIP', [
            ('ELECTRONIC', '0'),
            ('POINT_0', '10'),
            ('POINT_1', '150'),
            ('POINT_2', '180'),
            ('LEVEL', '0'),
        ]),
        ('AUTO_SHIFTER', [
            (';', 'Automatic gearbox (assist): shift up when the lower gear runs out of voltage'
                  + (' (gear 1 = 24 V -> gear 2 = 48 V).' if not int(P['fieldGears']) else ' (a weaker field, then 48 V).')),
            ('UP', fmt(up_rpm, 0)),
            ('DOWN', fmt(down_rpm, 0)),
            ('SLIP_THRESHOLD', '1.1'),
            ('GAS_CUTOFF_TIME', '0'),
        ]),
        ('DAMAGE', [('RPM_WINDOW_K', '100')]),
    ])


def suspension_section(P, geo, front):
    if front:
        track, basey, hub, spring = P['frontTrackM'], geo['basey_f'], geo['hub_f'], geo['spring_f']
        bump, reb, static = geo['damp_bump_f'], geo['damp_reb_f'], geo['static_f']
        steer_z = STEER_ARM
        kp_top_z, kp_bot_z = -0.0085, 0.0085   # キャスター約 6 度
    else:
        track, basey, hub, spring = geo['rear_track'], geo['basey_r'], geo['hub_r'], geo['spring_r']
        bump, reb, static = geo['damp_bump_r'], geo['damp_reb_r'], geo['static_r']
        steer_z = -STEER_ARM
        kp_top_z, kp_bot_z = 0.0, 0.0
    # x は車の内側が + (タイヤの中心から)。前は内側 (0.03 から 0.15)、後ろは外側 (0 から -0.12)
    tyre_x = 0.03 if front else 0.0
    inboard = tyre_x + SUSP_ARM_M if front else tyre_x - SUSP_ARM_M
    items = [
        ('TYPE', 'DWB'),
        (';', 'Wheel centre height relative to the CG, m.'),
        ('BASEY', fmt(basey, 4)),
        ('TRACK', fmt(track, 3)),
        ('ROD_LENGTH', '0'),
        ('HUB_MASS', fmt(hub, 3)),
        ('RIM_OFFSET', '0'),
        (';', 'Double wishbone points relative to the wheel centre (x inboard, y up, z forward), m.'),
    ] + ([] if front else [
        (';', 'The rear arms go outward (negative x): the two AC wheels are only 2 cm apart, so arms going inward'),
        (';', 'would cross the centre line. Same length and shape as the front, mirrored.'),
    ]) + [
        ('WBCAR_TOP_FRONT', vec(inboard, 0.08, 0.08)),
        ('WBCAR_TOP_REAR', vec(inboard, 0.08, -0.08)),
        ('WBCAR_BOTTOM_FRONT', vec(inboard, -0.08, 0.08)),
        ('WBCAR_BOTTOM_REAR', vec(inboard, -0.08, -0.08)),
        ('WBTYRE_TOP', vec(tyre_x, 0.08, kp_top_z)),
        ('WBTYRE_BOTTOM', vec(tyre_x, -0.08, kp_bot_z)),
        ('WBCAR_STEER', vec(inboard, 0.0, steer_z)),
        ('WBTYRE_STEER', vec(tyre_x, 0.0, steer_z)),
        ('TOE_OUT', '0'),
        ('STATIC_CAMBER', '0'),
        (';', f'No suspension on the real car: very stiff wheel rate, N/m. Static compression {fmt(static * 1000, 2)} mm.'),
        ('SPRING_RATE', fmt(spring, 1)),
        ('PROGRESSIVE_SPRING_RATE', '0'),
        ('BUMP_STOP_RATE', '50000'),
        ('BUMPSTOP_UP', fmt(round(static + 0.025, 3))),
        ('BUMPSTOP_DN', '0.03'),
        ('PACKER_RANGE', fmt(round(static + 0.03, 3))),
        ('DAMP_BUMP', fmt(round(bump), 0)),
        ('DAMP_FAST_BUMP', fmt(round(bump * 0.5), 0)),
        ('DAMP_FAST_BUMPTHRESHOLD', '0.1'),
        ('DAMP_REBOUND', fmt(round(reb), 0)),
        ('DAMP_FAST_REBOUND', fmt(round(reb * 0.5), 0)),
        ('DAMP_FAST_REBOUNDTHRESHOLD', '0.1'),
    ]
    return items


def suspensions_ini(P, geo):
    # サスペンションはないので、ばねだけで十分硬い (スタビライザーは付けない)
    arb_f = 0
    arb_r = 0
    rear_note = 'The single rear wheel is two AC wheels 2 cm apart, each with half of its mass, spring and tyre.'
    return ini_text([
        ('HEADER', [('VERSION', '2')]),
        ('BASIC', [
            ('WHEELBASE', fmt(P['wheelbaseM'], 3)),
            (';', f'Front share of the sprung mass (with the unsprung masses: {fmt(P["frontWeight"])}).'),
            ('CG_LOCATION', fmt(geo['cg_location'], 4)),
        ]),
        ('ARB', [('FRONT', fmt(arb_f)), ('REAR', fmt(arb_r))]),
        ('FRONT', suspension_section(P, geo, True)),
        ('REAR', [(';', rear_note)] + suspension_section(P, geo, False)),
        ('GRAPHICS_OFFSETS', [
            ('WHEEL_LF', '0'), ('SUSP_LF', '0'), ('WHEEL_RF', '0'), ('SUSP_RF', '0'),
            ('WHEEL_LR', '0'), ('SUSP_LR', '0'), ('WHEEL_RR', '0'), ('SUSP_RR', '0'),
        ]),
        ('DAMAGE', [
            ('MIN_VELOCITY', '30'),
            ('GAIN', '0.0002'),
            ('MAX_DAMAGE', '0.02'),
            ('DEBUG_LOG', '0'),
        ]),
    ], comment=(
        f'3W car: wheelbase {fmt(P["wheelbaseM"])} m, front track {fmt(P["frontTrackM"])} m, '
        f'CG height {fmt(P["cgHeightM"])} m, front {fmt(P["frontWeight"] * 100)} % (team). No suspension: stiff springs.\n{rear_note}'))


def tyre_section(P, geo, front):
    load = geo['load_f'] if front else geo['load_r']
    return [
        ('NAME', 'IRC EC-R 14x1.75'),
        ('SHORT_NAME', 'ECR'),
        ('WIDTH', fmt(geo['width_f'] if front else geo['width_r'], 4)),
        ('RADIUS', fmt(P['tireDiameterM'] / 2, 4)),
        (';', '254 mm bead seat (14 inch); the Kunos guide adds one inch to the rim radius.'),
        ('RIM_RADIUS', '0.1524'),
        ('ANGULAR_INERTIA', fmt(geo['inertia_f'] if front else geo['inertia_r'], 4)),
        ('DAMP', fmt(round(geo['tyre_damp_f'] if front else geo['tyre_damp_r']), 0)),
        ('RATE', fmt(geo['tyre_rate_f'] if front else geo['tyre_rate_r'], 0)),
        ('DY0', fmt(P['tyreMuY'], 3)),
        ('DY1', '0'),
        ('DX0', fmt(P['tyreMuX'], 3)),
        ('DX1', '0'),
        ('WEAR_CURVE', 'ecr_wear.lut'),
        ('SPEED_SENSITIVITY', '0.002'),
        ('RELAXATION_LENGTH', '0.04'),
        (';', 'Rolling resistance force = load x 0.001 x (RR0 + RR1 x v^2): RR0 = Crr x 1000.'),
        ('ROLLING_RESISTANCE_0', fmt(P['crr'] * 1000, 4)),
        ('ROLLING_RESISTANCE_1', '0'),
        ('ROLLING_RESISTANCE_SLIP', '0'),
        ('FLEX', '0.0005'),
        ('CAMBER_GAIN', '0.1'),
        ('DCAMBER_0', '0.1'),
        ('DCAMBER_1', '-0.8'),
        ('FRICTION_LIMIT_ANGLE', '7'),
        ('XMU', '0.25'),
        (';', f'Pressures in psi ({fmt(P["tyrePressureBar"])} bar). Pressure does not change grip or rolling resistance.'),
        ('PRESSURE_STATIC', fmt(round(P['tyrePressureBar'] * 14.5038))),
        ('PRESSURE_SPRING_GAIN', '300'),
        ('PRESSURE_FLEX_GAIN', '0'),
        ('PRESSURE_RR_GAIN', '0'),
        ('PRESSURE_D_GAIN', '0'),
        ('PRESSURE_IDEAL', fmt(round(P['tyrePressureBar'] * 14.5038))),
        (';', 'Reference load = static load of this tyre, N.'),
        ('FZ0', fmt(round(load, 1), 1)),
        ('LS_EXPY', '0.88'),
        ('LS_EXPX', '0.88'),
        ('DX_REF', fmt(P['tyreMuX'], 3)),
        ('DY_REF', fmt(P['tyreMuY'], 3)),
        ('FLEX_GAIN', '0.1'),
        ('FALLOFF_LEVEL', '0.85'),
        ('FALLOFF_SPEED', '2'),
        ('CX_MULT', '1'),
        ('RADIUS_ANGULAR_K', '0'),
        ('BRAKE_DX_MOD', '0'),
    ]


def thermal_section():
    return [
        ('SURFACE_TRANSFER', '0.015'),
        ('PATCH_TRANSFER', '0.00027'),
        ('CORE_TRANSFER', '0.003'),
        ('INTERNAL_CORE_TRANSFER', '0.005'),
        ('FRICTION_K', '0.05'),
        ('ROLLING_K', '0.1'),
        (';', 'Grip does not depend on temperature (flat curve).'),
        ('PERFORMANCE_CURVE', 'ecr_tcurve.lut'),
        ('GRAIN_GAMMA', '1'),
        ('GRAIN_GAIN', '0'),
        ('BLISTER_GAMMA', '1'),
        ('BLISTER_GAIN', '0'),
        ('COOL_FACTOR', '2'),
        ('SURFACE_ROLLING_K', '0.5'),
    ]


def tyres_ini(P, geo):
    note = 'Each of the two AC rear tyres is half of the single real rear tyre (rate, inertia, width, load).'
    return ini_text([
        ('HEADER', [('VERSION', '10')]),
        ('COMPOUND_DEFAULT', [('INDEX', '0')]),
        ('FRONT', tyre_section(P, geo, True)),
        ('REAR', tyre_section(P, geo, False)),
        ('THERMAL_FRONT', thermal_section()),
        ('THERMAL_REAR', thermal_section()),
    ], comment=f'Eco tyre IRC EC-R 14x1.75 (ETRTO 47-254, width estimated), {fmt(P["tyrePressureBar"])} bar. Grip values are estimates.\n{note}')


def body_cd(P):
    """AC の Cd。AC を 20C で走らせたときに、空気抵抗が鈴鹿シミュ (CdA と airDensity) と同じになる値"""
    return P['cdA'] * P['airDensity'] / AC_RHO / P['frontalAreaM2']


def aero_ini(P):
    span = 0.60
    chord = P['frontalAreaM2'] / span
    return ini_text([
        ('HEADER', [('VERSION', '2')]),
        ('WING_0', [
            ('NAME', 'BODY'),
            (';', f'Frontal area = CHORD x SPAN = {fmt(P["frontalAreaM2"])} m2. CdA = {fmt(P["cdA"])} m2 at air density '
                  f'{fmt(P["airDensity"])}:'),
            (';', f'Cd in body_cd.lut is scaled so that AC at {fmt(AC_TEMP_C)} C (air density {AC_RHO:.4f}) gives the same drag.'),
            ('CHORD', fmt(chord, 5)),
            ('SPAN', fmt(span, 3)),
            ('POSITION', vec(0, 0, 0)),
            ('LUT_AOA_CL', 'body_cl.lut'),
            ('LUT_GH_CL', ''),
            ('CL_GAIN', '1'),
            ('LUT_AOA_CD', 'body_cd.lut'),
            ('LUT_GH_CD', ''),
            ('CD_GAIN', '1'),
            ('ANGLE', '0'),
            ('ZONE_FRONT_CL', '0'),
            ('ZONE_FRONT_CD', '0'),
            ('ZONE_REAR_CL', '0'),
            ('ZONE_REAR_CD', '0'),
            ('ZONE_LEFT_CL', '0'),
            ('ZONE_LEFT_CD', '0'),
            ('ZONE_RIGHT_CL', '0'),
            ('ZONE_RIGHT_CD', '0'),
        ]),
    ], comment='CFRP cowl. Drag = 0.5 x air density x v^2 x Cd x area. No lift. Drive at 20 C in AC.')


def brake_values(P):
    """AC の MAX_TORQUE と FRONT_SHARE。AC は前輪 1 本に MAX_TORQUE x FRONT_SHARE、後輪 1 本 (AC では 2 本の片方) に
    MAX_TORQUE x (1 - FRONT_SHARE) をかけるので、本当の後輪 1 本のブレーキは 2 本に半分ずつ"""
    max_t = P['frontBrakeNm'] + P['rearBrakeNm'] / 2
    return max_t, (P['frontBrakeNm'] / max_t if max_t > 0 else 0.5)


def brakes_ini(P):
    max_t, front_share = brake_values(P)
    return ini_text([
        ('HEADER', [('VERSION', '1')]),
        ('DATA', [
            (';', f'Bicycle brakes: disc {fmt(P["frontBrakeNm"])} Nm on each front wheel, '
                  f'cable brake {fmt(P["rearBrakeNm"])} Nm on the rear wheel.'),
            (';', 'Each front wheel gets MAX_TORQUE x FRONT_SHARE, each of the two AC rear wheels MAX_TORQUE x (1 - FRONT_SHARE).'),
            ('MAX_TORQUE', fmt(max_t, 3)),
            ('FRONT_SHARE', fmt(front_share, 4)),
            ('HANDBRAKE_TORQUE', '0'),
            ('COCKPIT_ADJUSTABLE', '0'),
            ('ADJUST_STEP', '1'),
        ]),
    ], comment='The team brakes only at the last chicane (40 km/h).')


def electronics_ini():
    return ini_text([
        ('ABS', [
            ('SLIP_RATIO_LIMIT', '0.1'), ('CURVE', ''), ('PRESENT', '0'), ('ACTIVE', '0'), ('RATE_HZ', '100'),
        ]),
        ('TRACTION_CONTROL', [
            ('SLIP_RATIO_LIMIT', '0.1'), ('CURVE', ''), ('PRESENT', '0'), ('ACTIVE', '0'), ('RATE_HZ', '100'),
            ('MIN_SPEED_KMH', '10'),
        ]),
    ])


def setup_ini(P):
    full_l = P['parallel'] * P['cellMah'] / P['batteryGaugeMahPerL']
    p0 = round(P['tyrePressureBar'] * 14.5038)

    def pressure(sec, name, x, y):
        return (sec, [('SHOW_CLICKS', '0'), ('TAB', 'TYRES'), ('NAME', name), ('MIN', fmt(p0 - 30)),
                      ('MAX', fmt(p0 + 30)), ('STEP', '1'), ('POS_X', x), ('POS_Y', y), ('HELP', f'HELP_{sec[-2:]}_PRESSURE')])

    # 止まった状態から出せるタイヤの力 (モーター motorMaxA の 0 段のトルク x チェーンの効率)。ダンロップのいちばん急な所 (6.8%) で要る力と比べる
    t0 = m.MOTOR.ke * m.field_list(sim_params(P))[0] * (P['motorMaxA'] - m.MOTOR.i_fric) * P['chainEff']
    rw = P['tireDiameterM'] / 2
    f_lo, f_hi = (t0 * n / P['driveTeeth'] / rw for n in (min(FINAL_TEETH), max(FINAL_TEETH)))
    grade = 0.068
    f_need = P['massKg'] * m.G * (grade / math.sqrt(1 + grade * grade) + P['crr'] / math.sqrt(1 + grade * grade))
    return ini_text([
        ('DISPLAY_METHOD', [('SHOW_CLICKS', '1')]),
        pressure('PRESSURE_LF', 'Pressure LF', '0', '2'),
        pressure('PRESSURE_RF', 'Pressure RF', '1', '2'),
        pressure('PRESSURE_LR', 'Pressure LR', '0', '4'),
        pressure('PRESSURE_RR', 'Pressure RR', '1', '4'),
        ('FINAL_GEAR_RATIO', [
            (';', f'Driven sprocket (drive {P["driveTeeth"]}T). With 48 V in gear 2, 60T-64T give the best lap time.'),
            (';', f'Force from a stop in gear 1: {f_lo:.0f}-{f_hi:.0f} N ({min(FINAL_TEETH)}T-{max(FINAL_TEETH)}T, motor '
                  f'{fmt(P["motorMaxA"])} A); the steepest part of the Dunlop climb (6.8 %) needs {f_need:.0f} N.'),
            ('RATIOS', 'final.rto'), ('NAME', 'Final Gear Ratio'), ('POS_X', '0.5'), ('POS_Y', '0'),
            ('HELP', 'HELP_REAR_GEAR'),
        ]),
        ('FUEL', [
            (';', f'Battery charge in units of {fmt(P["batteryGaugeMahPerL"])} mAh (full = {fmt(full_l)}).'),
            ('SHOW_CLICKS', '0'), ('TAB', 'GENERIC'), ('NAME', 'Fuel'), ('MIN', '0'), ('MAX', fmt(full_l)),
            ('STEP', '1'), ('POS_X', '0.5'), ('POS_Y', '0'), ('HELP', 'HELP_FUEL'),
        ]),
        ('FRONT_BIAS', [
            ('SHOW_CLICKS', '0'), ('TAB', 'GENERIC'), ('NAME', 'Brake Bias'), ('MIN', '40'), ('MAX', '90'),
            ('STEP', '1'), ('POS_X', '0.5'), ('POS_Y', '1'), ('HELP', 'HELP_BRAKE_BIAS'),
        ]),
    ])


def final_rto(P):
    rows = []
    for teeth in FINAL_TEETH:
        rows.append(f'{P["driveTeeth"]}//{teeth}|{teeth / P["driveTeeth"]:.4f}\n')
    if P['drivenTeeth'] not in FINAL_TEETH:
        rows.insert(0, f'{P["driveTeeth"]}//{P["drivenTeeth"]}|{P["drivenTeeth"] / P["driveTeeth"]:.4f}\n')
    return ''.join(rows)


def camera(pos, forward):
    """位置と前の向きから、ini に書くカメラ (上の向きは前の向きに直交させる)"""
    fx, fy, fz = forward
    n = math.sqrt(fx * fx + fy * fy + fz * fz)
    fx, fy, fz = fx / n, fy / n, fz / n
    # 上 = (0,1,0) から前の向きの成分を引く
    ux, uy, uz = -fy * fx, 1 - fy * fy, -fy * fz
    nu = math.sqrt(ux * ux + uy * uy + uz * uz)
    ux, uy, uz = ux / nu, uy / nu, uz / nu
    return [('POSITION', vec(*pos)), ('FORWARD', vec(fx, fy, fz)), ('UP', vec(ux, uy, uz)),
            ('FOV', '60'), ('EXPOSURE', '30'), ('EXTERNAL_SOUND', '1')]


def cameras_ini(P, geo):
    # CAMERA_2 は先端の 5cm 前 (前は先端より後ろでカウルの中だった)。ほかは車体の外 (tools/check_car.py が 3D モデルと比べる)
    return ini_text([
        ('CAMERA_0', camera((0, 0.55, -1.40), (0, -0.15, 1))),
        ('CAMERA_1', camera((-0.36, 0.20, 0.75), (0.08, -0.02, -1))),
        ('CAMERA_2', camera((0, 0.12, round(nose_z(P, geo) + 0.05, 4)), (0, -0.02, 1))),
        ('CAMERA_3', camera((0.30, 0.25, -1.10), (-0.20, -0.05, 1))),
    ], comment='Onboard cameras (F6), positions relative to the CG. CAMERA_2 is 5 cm in front of the nose of the 3D model.')


def lods_ini(car):
    return ini_text([
        ('COCKPIT_HR', [('DISTANCE_SWITCH', '6')]),
        ('LOD_0', [
            (';', '3D model copied by tools/install_car.py (model/ene1_kv40.kn5 or a borrowed one).'),
            ('FILE', f'{car["id"]}.kn5'), ('IN', '0'), ('OUT', '2000'),
        ]),
    ])


def driver3d_ini(P):
    return ini_text([
        ('MODEL', [('NAME', 'driver'), ('POSITION', vec(0, 0, 0))]),
        ('STEER_ANIMATION', [
            (';', 'Uses animations/steer.ksanim and driver_base_pos.knh copied from another car by tools/install_car.py'),
            (';', '(with the team 3D model the driver is moved under the ground; removing this file made AC crash).'),
            ('NAME', 'steer.ksanim'), ('LOCK', fmt(P['steerLockDeg'])),
        ]),
        ('SHIFT_ANIMATION', [
            ('BLEND_TIME', '100'), ('POSITIVE_TIME', '150'), ('STATIC_TIME', '10'), ('NEGATIVE_TIME', '150'),
            ('PRELOAD_RPM', '2500'), ('INVERT_SHIFTING_HANDS', '0'),
        ]),
        ('HEAD_MOVEMENT', [
            ('FILTER', '0.15'), ('MAX_G', '2'), ('ROLL_MAX_DEG', '-12'), ('PITCH_MAX_DEG', '-15'), ('YAW_MAX_DEG', '20'),
        ]),
    ])


def colliders_ini(P, geo):
    centre_y = P['groundClearanceM'] + BOTTOM_BOX_H / 2 - geo['h_body']
    sections = []
    for i, (z_front, z_rear, width) in enumerate(BOTTOM_BOXES):
        items = []
        if i == 0:
            items.append((';', 'Boxes under the car along the body (from the CG, m), from model/ (the team cowl). '
                               f'Their bottom is {fmt(P["groundClearanceM"] * 100)} cm above the ground.'))
            items.append((';', 'The shape of the whole body is in collider.kn5 (model/collider.kn5).'))
        items += [
            ('CENTRE', vec(0, centre_y, (z_front + z_rear) / 2)),
            ('SIZE', vec(width, BOTTOM_BOX_H, round(z_front - z_rear, 3))),
        ]
        sections.append((f'COLLIDER_{i}', items))
    return ini_text(sections)


def ai_ini(up_rpm, down_rpm):
    return ini_text([
        ('HEADER', [('VERSION', '3')]),
        ('GEARS', [('UP', fmt(up_rpm, 0)), ('DOWN', fmt(down_rpm, 0)), ('SLIP_THRESHOLD', '1.1'), ('GAS_CUTOFF_TIME', '0')]),
        ('PEDALS', [('GASGAIN', '2'), ('BRAKE_HINT', '1'), ('TRAIL_HINT', '1')]),
        ('STEER', [('STEER_GAIN', '2')]),
        ('LOOKAHEAD', [('BASE', '15'), ('SPEED_GAIN', '0.12'), ('GAS_BRAKE_LOOKAHEAD', '0')]),
        ('ULTRA_GRIP', [('VALUE', '1')]),
        ('PHYSICS_HINTS', [('AERO_HINT', '1')]),
    ])


def sounds_ini():
    return ini_text([
        ('SKIDS', [('ENTRY_POINT', '0.45'), ('MIX_VOLUME', '0.6'), ('PITCH_BASE', '0.5'), ('PITCH_GAIN', '0.15')]),
        ('WIND', [('SPEED_GAIN_0', '0.0005'), ('SPEED_GAIN_1', '0.0002'), ('VOLUME_GAIN', '0.8'),
                  ('PITCH_REFERENCE', '40'), ('PITCH_GAIN', '0.3')]),
        ('TYRE_ROLLING', [('SPEED_GAIN_0', '0.001'), ('SPEED_GAIN_1', '0.0001'), ('VOLUME_GAIN', '0.6'),
                          ('PITCH_REFERENCE', '40'), ('PITCH_GAIN', '0.2')]),
        ('BACKFIRE', [
            (';', 'No backfire on an electric motor.'),
            ('MAXGAS', '0'), ('MINRPM', '99999'), ('MAXRPM', '99999'), ('TRIGGERGAS', '1'),
            ('VOLUME_IN', '0'), ('VOLUME_OUT', '0'), ('VOLUME_SCALE_OUT', '1'),
        ]),
        ('BODY_WORK', [('MIN', '0.2'), ('GAIN', '0.8')]),
        ('GEAR_EXT', [('DISTANCE_SCALE', '5')]),
        ('ENGINE', [('POSITION', 'rear')]),
    ])


def simple_ini(sections):
    return ini_text(sections)


def ui_car_json(P, car, curve, top_flat_kmh, lap_s, ers_kj):
    t_max = max(t for _, t in curve)
    p_max = max(r * t * 2 * math.pi / 60 for r, t in curve)
    hp = p_max / 745.7
    torque_curve, power_curve = [], []
    # トルクが 0 になる回転数まで (100rpm ごと。その先は 0 のまま)
    rpm_end = next((r for r, t in curve if r > 0 and t <= 0), RPM_MAX)
    for rpm in range(0, int(math.ceil(rpm_end / 100.0)) * 100 + 1, 100):
        t = m.interp(curve, rpm)
        torque_curve.append([str(rpm), f'{t:.2f}'])
        power_curve.append([str(rpm), f'{rpm * t * 2 * math.pi / 60 / 745.7:.3f}'])
    desc = (
        f'2026 Ene-1 SUZUKA Challenge KV-40 の車。{car["note"]}。<br>'
        f'モーター ミツバ M1048 (24V、自動進角・可変界磁)。'
        + (f'1 速 = 電池 24V、2 速 = 48V (可変界磁は自動。48V の 2 速は 20km/h より遅いと本物より力が小さい)。'
           if not int(P['fieldGears']) else
           f'ギア 1〜{int(P["fieldSteps"])} 速 = 24V の可変界磁の段、そのあと = 48V。')
        + f'スプロケット {P["driveTeeth"]}T→{P["drivenTeeth"]}T、'
        f'IRC EC-R 14 インチ、総重量 {fmt(P["massKg"])}kg (ドライバー込み)、CdA {fmt(P["cdA"])}、Crr {fmt(P["crr"])}。'
        f'ホイールベース {fmt(P["wheelbaseM"])}m、トレッド {fmt(P["frontTrackM"])}m、重心の高さ {fmt(P["cgHeightM"])}m、'
        f'前後の重さ {P["frontWeight"] * 10:.2f}:{(1 - P["frontWeight"]) * 10:.2f}、最小回転半径 {fmt(P["minTurnRadiusM"])}m、'
        f'サスペンションなし、ブレーキは前 2 輪がディスク・後輪がワイヤー (自転車のもの)。'
        + (f'電池は単3 40 本 (24V: {int(P["series"])}直列×{int(P["parallel"])}並列、48V: 40直列を走りながら切り替える)、'
           f'ブレーカーは 12V のモジュールごとに {fmt(P["maxCurrentA"] / P["parallel"])}A。<br>' if P['gears48Steps'] else
           f'電池は単3 {int(P["series"])}直列×{int(P["parallel"])}並列、ブレーカー {fmt(P["maxCurrentA"])}A。<br>')
        + f'値は ene1 リポジトリの鈴鹿シミュ (tools/suzuka_sim) と同じ (見積もりを含む)。燃料計は電池の目安 (1L = {fmt(P["batteryGaugeMahPerL"])}mAh)。<br>'
        f'鈴鹿フルコースを止まった状態から全開で 1 周: 約 {m.fmt_lap(lap_s)} (AC と同じ式で計算)。<br>'
        f'KERS のボタン = ERS (上りで電池の電流の上限を {fmt(P["ersBoostA"])}A に上げるつもり。1 周 {ers_kj:.3f}kJ まで)。<br>'
        '3D モデル (カウル・キャノピー・タイヤ) と当たり判定はチームのカウルから作ったもの (model/ene1_kv40.kn5・collider.kn5)。'
        'ドライバー・音・影はほかの車から借りる (tools/install_car.py)。'
    )
    return json.dumps({
        'name': car['screen'],
        'brand': 'Ene-1',
        'description': desc,
        'tags': ['ene-1', 'kv-40', 'electric', 'eco', 'rwd', 'single-seater', 'japan'],
        'class': 'race',
        'specs': {
            'bhp': f'{hp:.2f} bhp ({p_max:.0f} W)',
            'torque': f'{t_max:.2f} Nm (motor)',
            'weight': f'{fmt(P["massKg"])}kg',
            'topspeed': f'{top_flat_kmh:.0f}km/h',
            'acceleration': '--',
            'pwratio': f'{P["massKg"] / hp:.0f}kg/hp',
        },
        'torqueCurve': torque_curve,
        'powerCurve': power_curve,
        'author': 'Ene-1 team (generated by tools/build_car.py)',
        'version': '1.0',
        'url': 'https://github.com/guri0311/ene1-asettocorsa',
        'year': 2026,
        'country': 'Japan',
    }, ensure_ascii=False, indent=2) + '\n'


def ui_skin_json(car):
    return json.dumps({
        'skinname': car['skin_name'], 'drivername': '', 'team': '', 'number': 0,
    }, ensure_ascii=False, indent=2) + '\n'


# ---------------------------------------------------------------------------

def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(text)


FIELD_TABLE_RPM_STEP = 20


def field_table(P, curve, gears, coast, ers_pts, ers_kj):
    """AC のアプリ (apps/python/ene1_kv40) が読む表: ギア (24V / 48V)・AC の回転数・アクセルごとの、可変界磁の段と電流。
    AC が出しているトルク (power.lut とアクセルと惰性の引きずり。AC と同じ式) を、鈴鹿シミュのモーターのモデル (drive()) で
    出すとき、どの段を使うか (欲しい力が出るいちばん強い界磁。出なければいちばん力の出る段)。電池の電流は、その組み方
    (24V は 20 直列 x 2 並列、48V は 40 直列) で電池から流れる電流。電池の状態は acBatteryUsed に固定。
    AC の回転数 (24V に直した回転数) で引くので、セットアップでスプロケットを変えても同じ表が使える
    (本物のモーターの回転数 = AC の回転数 / ギア比、トルク = AC のトルク x ギア比 / チェーンの効率 で、歯数は消える)。
    boost は ERS (KERS のボタン) を押しているときの表 (電池の電流の上限 ersBoostA、ers_12a.lut のトルクを足す)。
    ers_pts・ers_kj は ers_values() の値"""
    sp = dict(m.SIM_DEFAULTS)
    sp.update(sim_params(P))
    sp['freezeBatteryAt'] = P['acBatteryUsed']
    if int(P['fieldGears']):
        return None                  # 可変界磁をギアにしているときは、ギアがそのまま段
    rw = sp['tireDiameterM'] / 2
    final = sp['gearRatio']
    p48 = m.params_48v(sp) if P['gears48Steps'] else None
    packs = [('24V', sp, sp['maxCurrentA'])]
    if p48:
        packs.append(('48V', p48, sp['maxCurrentA'] * p48['parallel'] / sp['parallel']))
    ers = ers_pts
    rpms = list(range(0, RPM_MAX + 1, FIELD_TABLE_RPM_STEP))
    gas = [round(0.1 * i, 1) for i in range(11)]

    def coast_t(rpm):
        # AC の惰性の引きずり (COAST_REF。MINIMUM = 20rpm より下は 0)
        return 0.0 if rpm <= 20 else -coast * (rpm - 20) / (1780 - 20)

    def table(ps, cap, g, boost):
        bat = m.Battery(ps)
        n = len(m.field_list(ps))
        steps, ib, im = [], [], []
        for rpm in rpms:
            v = max(rpm, 1.0) * 2 * math.pi / 60 / (g * final) * rw
            c = coast_t(rpm)
            rs, rb, rm = [], [], []
            for a in gas:
                t_ac = (m.interp(curve, rpm) - c) * a + c
                if boost:
                    t_ac += m.interp(ers, rpm) * a
                f = t_ac * g * final / rw
                if a <= 0 or f <= 1e-6:
                    rs.append(-1)
                    rb.append(0.0)
                    rm.append(0.0)
                    continue
                r = m.drive(f, v, 0.0, bat, ps, cap)
                rs.append(r['step'] if r['force'] > 1e-6 else n - 1)
                rb.append(round(r['ib'], 2))
                rm.append(round(r['im'], 2))
            steps.append(rs)
            ib.append(rb)
            im.append(rm)
        return {'steps': steps, 'batteryA': ib, 'motorA': im}

    out = {'note': 'generated by tools/build_car.py: field step / battery A / motor A at each AC rpm (24 V basis) and gas',
           'version': 2, 'rpms': rpms, 'gas': gas,
           'ersTorque': [round(m.interp(ers, r), 4) for r in rpms], 'ersKjPerLap': round(ers_kj, 3),
           'gears': []}
    for gi, (name, ps, cap) in enumerate(packs):
        g = gears[gi]
        boost_cap = cap * P['ersBoostA'] / P['maxCurrentA']
        row = {'gear': gi + 1, 'pack': name, 'ratio': g, 'series': int(ps['series']), 'parallel': int(ps['parallel'])}
        row.update(table(ps, cap, g, False))
        row['boost'] = table(ps, boost_cap, g, True)
        out['gears'].append(row)
    return out


def ers_kj_per_lap(P):
    """ERS で 1 周に足せる仕事 [kJ]。ersKjPerLap があればそれ、なければ鈴鹿シミュの「上りだけ 12A」から計算する"""
    if P.get('ersKjPerLap') is not None:
        return float(P['ersKjPerLap'])
    sp = dict(sim_params(P), freezeBatteryAt=P['acBatteryUsed'], attacks=1, boostA=P['ersBoostA'])
    return m.simulate(sp)['attacks'][0]['boostKJ']


def ers_torque_points(P):
    """ERS で足すトルク [N*m] (モーターの回転数ごと): 電池の電流の上限を ersBoostA にしたときと maxCurrentA のときの、
    減らす前の点どうしの差 (先に減らすと、2 つの折れ線のずれで差が波打つ)。0 より小さい所 (電圧の壁) は 0"""
    hi = motor_torque_points(P, boost_a=P['ersBoostA'])
    lo = motor_torque_points(P)
    pts = [(r, max(0.0, a - b)) for (r, a), (_r, b) in zip(hi, lo)]
    # 0 になってから先は端の点だけ残す (RPM_MAX まで 0 を書く: AC の lut は表の外で端の値になるので)
    last = max((i for i, (_r, t) in enumerate(pts) if t > 1e-6), default=0)
    pts = pts[:last + 2] + [pts[-1]]
    # 界磁の段が切り替わる所で、12A と 10A の曲線は少しずれた回転数で折れる (差に 0.003N*m ほどの段差が出る)。
    # 0.003N*m のずれまで許して減らすと、120rpm から先は回転数とともに下がっていくだけの形になる
    return simplify(pts, 0.003)


def ers_values(P):
    """ERS で足すトルクの点 (ers_torque_points) と、1 周に足せる仕事 [kJ] (ers_kj_per_lap)。どちらもモーターのモデルや
    鈴鹿シミュで計算するので時間がかかる: build_car() で 1 回だけ計算して使い回す"""
    return ers_torque_points(P), ers_kj_per_lap(P)


def ers_files(P, pts, kj):
    """ERS (KERS のボタン) で、電池の電流の上限を ersBoostA に上げたのと同じ力を足す。
    回生はない (チーム) ので、ためる力・減速の力は 0。1 周に使える量 (ersKjPerLap) でブレーカーの熱の代わりにする。
    2026-11-30 の試作 (ene1_ers_trial.zip。チームが AC で使っていた) と同じ書き方。
    コントローラーは ctrl_ers_0.ini (Kunos の車と同じ名前。試作には ctrl_ers0.ini もあったがやめた。AC の中で確かめる)。
    pts・kj は ers_values() の値"""
    head = ('Ene-1 KV-40: ERS = the KERS button raises the battery current limit from '
            f'{fmt(P["maxCurrentA"])} A to {fmt(P["ersBoostA"])} A (team: "12 A on climbs").\n'
            'No regenerative braking on the real car (team): no recovery torque and no charging.\n'
            'Key names follow examples from the AC modding forums (the team used the 2026-11-30 trial in the game).')
    ctrl = ini_text([('CONTROLLER_0', [('INPUT', 'GAS'), ('COMBINATOR', 'ADD'), ('LUT', 'ers_ctrl_off.lut'),
                                       ('FILTER', '0'), ('UP_LIMIT', '1'), ('DOWN_LIMIT', '0')])],
                    comment='ERS power controller 0: no boost by itself. Only the KERS button gives the boost.')
    return {
        'ers.ini': ini_text([
            ('HEADER', [('VERSION', '1')]),
            ('KINETIC', [
                (';', f'Extra torque (motor torque x chain efficiency, N m) against motor rpm: {fmt(P["ersBoostA"])} A minus {fmt(P["maxCurrentA"])} A.'),
                ('TORQUE_CURVE', 'ers_12a.lut'),
                (';', 'Recovery torque and charging: zero (no regenerative braking).'),
                ('COAST_CURVE', 'ers_coast.lut'),
                ('CHARGE_K', '0'),
                (';', 'Kept from the 2026-11-30 trial: zero, so no charging even if AC reads it (no effect if it does not).'),
                ('NEGATIVE_INPUT_CHARGE_K', '0'),
                (';', 'Time in ms to empty a full battery: 24 h, so the limit is the energy per lap below.'),
                ('DISCHARGE_TIME', '86400000'),
                (';', 'Energy per lap, kJ (in place of the breaker heat): the extra work of the Suzuka sim with'),
                (';', f'{fmt(P["ersBoostA"])} A on climbs until the breaker gets hot (first attack, battery at the AC state).'),
                ('MAX_KJ_PER_LAP', fmt(kj, 3)),
                ('HAS_BUTTON_OVERRIDE', '1'),
                ('DEFAULT_CONTROLLER', '0'),
                ('BRAKE_REAR_CORRECTION', '0'),
            ]),
            ('HEAT', [(';', 'No MGU-H.'), ('CHARGE_K', '0')]),
        ], comment=head),
        'ers_12a.lut': lut_text(pts),
        'ers_coast.lut': lut_text([(0, 0), (RPM_MAX, 0)], nd=1),
        'ers_ctrl_off.lut': lut_text([(0, 0), (1, 0)], nd=1),
        'ctrl_ers_0.ini': ctrl,
    }


def build_car(P, car, out_root, consumption=None, ers=None):
    """1 台分を書き出す。consumption が None なら、全開の 1 周で合わせて決める (2 回書く)。
    ers は ers_values() の値 (None なら計算する。2 回目に書くときは 1 回目の値を使う)"""
    car = dict(car)
    car['note_en'] = ('3W car: two front wheels steer, one rear wheel driven by chain '
                      '(two AC wheels 2 cm apart act as one).')
    geo = geometry(P)
    curve = motor_torque_curve(P)
    k = all_gears(P, curve)
    up_rpm = shift_rpm(k, curve)
    down_rpm = round(up_rpm * (min(k[i + 1] / k[i] for i in range(len(k) - 1)) if len(k) > 1 else 1) * 0.95, -1)
    coast = m.MOTOR.ke * m.MOTOR.i_fric / P['chainEff']
    car_dir = os.path.join(out_root, car['id'])
    data = os.path.join(car_dir, 'data')

    files = {
        'engine.ini': engine_ini(P, coast),
        'power.lut': lut_text(curve),
        'coast.lut': lut_text([(0, 0), (20, 0), (1780, -coast), (RPM_MAX, -coast * (RPM_MAX - 20) / (1780 - 20))]),
        'throttle.lut': lut_text([(x, x) for x in range(0, 101, 10)], nd=1),
        'drivetrain.ini': drivetrain_ini(P, k, up_rpm),
        'final.rto': final_rto(P),
        'suspensions.ini': suspensions_ini(P, geo),
        'tyres.ini': tyres_ini(P, geo),
        'ecr_wear.lut': lut_text([(0, 100), (10000, 100)], nd=1),
        'ecr_tcurve.lut': lut_text([(-20, 1), (0, 1), (100, 1), (200, 1)], nd=2),
        'aero.ini': aero_ini(P),
        'body_cd.lut': lut_text([(-30, body_cd(P)), (0, body_cd(P)), (30, body_cd(P))], nd=6),
        'body_cl.lut': lut_text([(-30, 0), (0, 0), (30, 0)], nd=1),
        'brakes.ini': brakes_ini(P),
        'electronics.ini': electronics_ini(),
        'setup.ini': setup_ini(P),
        'cameras.ini': cameras_ini(P, geo),
        'dash_cam.ini': simple_ini([('DASH_CAM', [
            (';', 'Under the canopy of the 3D model, 5 cm in front of its rear edge (relative to the CG, m).'),
            ('POS', vec(*dash_cam_pos(P, geo))), ('EXP', '30')])]),
        'escmode.ini': simple_ini([('SETTINGS', [('POSITION', vec(0, 1.0, 2.5)), ('FOV', '45')])]),
        'ambient_shadows.ini': simple_ini([('SETTINGS', [
            (';', f'Half width and half length of the shadow under the car, m: the body ({fmt(P["bodyWidthM"])} x '
                  f'{fmt(P["bodyLengthM"])} m) + 5 cm.'),
            ('WIDTH', fmt(round(P['bodyWidthM'] / 2 + 0.05, 3))), ('LENGTH', fmt(round(P['bodyLengthM'] / 2 + 0.05, 3)))])]),
        'lods.ini': lods_ini(car),
        'driver3d.ini': driver3d_ini(P),
        'colliders.ini': colliders_ini(P, geo),
        'ai.ini': ai_ini(up_rpm, down_rpm),
        'sounds.ini': sounds_ini(),
        # 3D モデルの部品 (ライト・ミラー・計器) の名前は借りる車ごとに違うので、空にしておく
        'lights.ini': '',
        'mirrors.ini': '',
        'digital_instruments.ini': '',
    }
    if ers is None:
        ers = ers_values(P)
    ers_pts, ers_kj = ers
    files.update(ers_files(P, ers_pts, ers_kj))
    if consumption is None:
        consumption = 0.01
        calibrate = True
    else:
        calibrate = False
    files['car.ini'] = car_ini(P, car, geo, consumption)
    for name, text in files.items():
        write(os.path.join(data, name), text)

    acc = m.ACCar(data)
    run = m.ac_simulate(acc, temp_c=AC_TEMP_C)
    lap = run['laps'][0]
    if calibrate:
        # 全開の 1 周で、鈴鹿シミュ (電池の状態を acBatteryUsed に固定) と同じ量を使うようにする
        sp = dict(sim_params(P), freezeBatteryAt=P['acBatteryUsed'], attacks=1)
        target_mah = m.simulate(sp)['attacks'][0]['mAh']
        consumption = target_mah / P['batteryGaugeMahPerL'] / (lap['rpmGas'] / 1000)
        return build_car(P, car, out_root, consumption, ers)

    # 前に作っていて、いまは作らないファイル (例: ctrl_ers0.ini) を消す (data は全部このスクリプトが作る)
    for fn in os.listdir(data):
        if fn not in files and fn != 'fuel_cons.ini':
            os.remove(os.path.join(data, fn))
    top_flat = m.ac_top_speed_flat(acc, temp_c=AC_TEMP_C)
    fuel_per_lap = lap['fuelL']
    write(os.path.join(data, 'fuel_cons.ini'), simple_ini([
        ('FUEL_EVAL', [(';', 'For the AI and fuel apps: km per "litre" (100 mAh) at full throttle on Suzuka.'),
                       ('KM_PER_LITER', fmt(m.LAP_M / 1000 / fuel_per_lap, 4))]),
    ]))
    write(os.path.join(car_dir, 'ui', 'ui_car.json'), ui_car_json(P, car, curve, top_flat, lap['lapS'], ers_kj))
    write(os.path.join(car_dir, 'skins', car['skin'], 'ui_skin.json'), ui_skin_json(car))
    table = field_table(P, curve, k, coast, ers_pts, ers_kj)
    table_path = os.path.join(car_dir, 'ui', 'ene1_field_table.json')
    if table:
        write(table_path, json.dumps(table, separators=(',', ':')) + '\n')
    elif os.path.exists(table_path):
        os.remove(table_path)        # fieldGears = 1 (ギアがそのまま段) では表を使わないので、前に作ったものを消す
    return {'id': car['id'], 'consumption': consumption, 'lapS': lap['lapS'], 'topFlat': top_flat,
            'fuelPerLap': fuel_per_lap, 'geo': geo}


def parse_set(items):
    P = dict(PARAMS)
    for item in items or []:
        if '=' not in item:
            raise SystemExit(f'--set は 名前=値 の形で: {item}')
        k, v = item.split('=', 1)
        if k not in P:
            raise SystemExit(f'知らない名前です: {k} (python3 tools/build_car.py --list で一覧)')
        if isinstance(P[k], list):
            P[k] = [float(x) for x in json.loads(v)]
        elif P[k] is None or v.lower() == 'none':
            # 省略 (None) のときは計算する値 (ersKjPerLap)。None に戻すときは --set 名前=None
            P[k] = None if v.lower() == 'none' else float(v)
        else:
            P[k] = type(P[k])(float(v)) if isinstance(P[k], (int, float)) else v
    return P


def main():
    ap = argparse.ArgumentParser(description='Ene-1 KV-40 の Assetto Corsa car mod のデータを作る')
    ap.add_argument('--set', action='append', metavar='名前=値', help='値を変える (例 --set cdA=0.04)')
    ap.add_argument('--out', default=os.path.join(ROOT, 'content', 'cars'), help='書き出す先 (cars フォルダ)')
    ap.add_argument('--list', action='store_true', help='値と出どころの一覧を出す')
    ap.add_argument('--check', action='store_true', help='content/cars/ がいまの値で作ったものと同じか確かめる')
    args = ap.parse_args()

    P = parse_set(args.set)
    if args.list:
        print('| 名前 | 値 | 単位 | 出どころ | 説明 |')
        print('|---|---|---|---|---|')
        for k, _v, unit, src, desc in PARAM_TABLE:
            if P[k] is None:
                val = '(計算する)'
            elif isinstance(P[k], str):
                val = P[k]
            elif isinstance(P[k], list):
                val = ' / '.join(fmt(x, 4) for x in P[k])
            else:
                val = fmt(P[k])
            print(f'| `{k}` | {val} | {unit} | {src} | {desc} |')
        return 0

    if args.check:
        tmp = tempfile.mkdtemp(prefix='ene1car_')
        try:
            for car in CARS:
                build_car(P, car, tmp)
            diffs = compare_trees(tmp, args.out, [c['id'] for c in CARS])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        if diffs:
            print('content/cars/ が tools/build_car.py の値と合っていません。python3 tools/build_car.py で作り直してください:')
            for d in diffs:
                print('  ' + d)
            return 1
        print('content/cars/ は tools/build_car.py の値で作ったものと同じです')
        return 0

    for car in CARS:
        r = build_car(P, car, args.out)
        print(f'{r["id"]}: 全開の 1 周 {m.fmt_lap(r["lapS"])}、平らな所の最高速 {r["topFlat"]:.1f} km/h、'
              f'燃料計 {r["fuelPerLap"]:.2f} L/周 (CONSUMPTION {r["consumption"]:.7f})')
    return 0


def compare_trees(new_root, old_root, ids):
    """作ったもの (new_root) と、リポジトリのもの (old_root) を、作るファイルについて比べる"""
    diffs = []
    for cid in ids:
        a = os.path.join(new_root, cid)
        b = os.path.join(old_root, cid)
        for dirpath, _dirs, fnames in os.walk(a):
            for fn in fnames:
                pa = os.path.join(dirpath, fn)
                rel = os.path.relpath(pa, new_root)
                pb = os.path.join(old_root, rel)
                if not os.path.exists(pb):
                    diffs.append(f'ない: {rel}')
                elif not filecmp.cmp(pa, pb, shallow=False):
                    diffs.append(f'ちがう: {rel}')
        # リポジトリにだけある data のファイル (作らなくなったもの)
        data_b = os.path.join(b, 'data')
        if os.path.isdir(data_b):
            for fn in os.listdir(data_b):
                if not os.path.exists(os.path.join(a, 'data', fn)):
                    diffs.append(f'余分: {cid}/data/{fn}')
    return diffs


if __name__ == '__main__':
    m.safe_output()
    sys.exit(main())
