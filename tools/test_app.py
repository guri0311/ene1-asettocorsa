#!/usr/bin/env python3
"""AC の Python アプリ (apps/python/ene1_kv40/ene1_kv40.py) を、作りものの ac・acsys で動かして確かめる (CI 用)

  python3 tools/test_app.py

AC は使わない。AC の中の本当の動き (acsys.CS.KersInput があるか、AC の Python 3.3 で動くか) は AC で確かめる。

確かめること:
  - AC の Python (3.3) で読める書き方か (f-string、:=、async、match などを使っていないか。ast で見る)
  - lookup(): アクセル 0 は段 -1・電流 0。電池から電流が流れているのに段 -1 にならない (アクセルが少しのとき)
  - lookup(): スプロケット (44T〜72T) を変えても、鈴鹿シミュのモーターのモデル (drive()) と同じ段・電流になる
    (AC の回転数で引くので、歯数によらない)
  - ERS (KERS のボタン): 押している間は boost の表を使い、1 周の仕事 (ersKjPerLap) を使い切ったら止まる。周が変わると戻る。
    ニュートラルと、足すトルクが 0 の回転数 (約 2420rpm より上) では ERS にしない。AC の acsys.CS.ERSCurrentKJ が
    あればその値を使い、なければアプリで数える
  - セッションのやり直し (周回数が減る、同じ周で止まっているかピットのボックスで周の時間が戻る) で mAh・時間を 0 にして、
    新しいログを作る。ゴールラインの手前 (Lua アプリ ene1_start が置く所) から走り出してラインを越えたとき
    (0 周目のまま周の時間が 0 に戻る) はやり直しにしない
  - 一時停止のあとの長いフレームで、mAh・ERS・時間が跳ね上がらない
  - ゴールラインからゴールラインまでの周 (goal lap): 前に進んでゴールラインを越えるたびに数え、その周の時間と mAh を出す。
    ゴールラインは Lua アプリの goal_line.ini (レイアウトの値が先) > 決まった値 (rt_suzuka の suzukagp は 0.0525)。
    車を移した (大きく跳んだ)・止まっている・後ろに進んだときは数えない。AC の計測ラインを越えても数えない
  - ログ: 10 Hz で、フレームの時間がずれても行の数がずれない。UTF-8 で書く。ほかの車では何もしない
"""

import ast
import importlib.util
import json
import math
import os
import shutil
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, 'apps', 'python', 'ene1_kv40', 'ene1_kv40.py')
TABLE = os.path.join(ROOT, 'content', 'cars', 'ene1_kv40', 'ui', 'ene1_field_table.json')
sys.path.insert(0, os.path.join(ROOT, 'tools'))

import build_car as bc  # noqa: E402
import ene1model as m  # noqa: E402

FAILS = []


def check(cond, msg):
    print(('OK  ' if cond else 'NG  ') + msg)
    if not cond:
        FAILS.append(msg)


# ---- AC の Python 3.3 で読める書き方か ----

def py33_problems(src):
    tree = ast.parse(src)
    bad = []
    names = {'JoinedStr': 'f-string', 'NamedExpr': ':=', 'AsyncFunctionDef': 'async def', 'Await': 'await',
             'AsyncFor': 'async for', 'AsyncWith': 'async with', 'Match': 'match', 'AnnAssign': '変数の型の注釈'}
    for node in ast.walk(tree):
        kind = type(node).__name__
        if kind in names:
            bad.append('%s (行 %d)' % (names[kind], getattr(node, 'lineno', 0)))
        if isinstance(node, (ast.FunctionDef, ast.Lambda)):
            a = node.args
            if getattr(a, 'posonlyargs', []):
                bad.append('引数の / (行 %d)' % node.lineno)
            if isinstance(node, ast.FunctionDef) and (node.returns is not None or any(
                    x.annotation is not None for x in a.args + a.kwonlyargs)):
                bad.append('引数の型の注釈 (行 %d)' % node.lineno)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and node.value and \
                any(ord(c) > 127 for c in node.value):
            bad.append('ASCII でない文字列 (行 %d。AC の字にない)' % node.lineno)
    # 数の _ 区切り (1_000) は 3.6 から
    for tok_line_no, line in enumerate(src.splitlines(), 1):
        code = line.split('#', 1)[0]
        for word in code.replace('(', ' ').replace(')', ' ').replace(',', ' ').split():
            if word[:1].isdigit() and '_' in word:
                bad.append('数の _ 区切り (行 %d)' % tok_line_no)
    return bad


# ---- 作りものの ac・acsys ----

class FakeAC(object):
    def __init__(self):
        self.car = 'ene1_kv40'
        self.state = {}
        self.texts = {}
        self.logs = []
        self.next_id = 0
        self.listeners = {}
        self.no_kers = False
        self.in_pit = False
        self.track = 'rt_suzuka'
        self.layout = 'suzukagp'

    def _id(self):
        self.next_id += 1
        return self.next_id

    # ac の関数
    def newApp(self, name):
        return self._id()

    def setSize(self, *a):
        pass

    def setTitle(self, *a):
        pass

    def setPosition(self, *a):
        pass

    def setFontSize(self, *a):
        pass

    def addLabel(self, app, text):
        i = self._id()
        self.texts[i] = text
        return i

    def addButton(self, app, text):
        i = self._id()
        self.texts[i] = text
        return i

    def addOnClickedListener(self, ctrl, fn):
        self.listeners[ctrl] = fn

    def setText(self, ctrl, text):
        self.texts[ctrl] = text

    def log(self, msg):
        self.logs.append(msg)

    def getCarName(self, i):
        return self.car

    def getTrackName(self, i):
        return self.track

    def getTrackConfiguration(self, i):
        return self.layout

    def isCarInPit(self, i):
        return 1 if self.in_pit else 0

    def getCarState(self, i, key):
        if key == 'KersInput' and self.no_kers:
            raise AttributeError('KersInput')
        if key == 'WorldPosition':
            return self.state.get(key, (1.0, 2.0, 3.0))
        return self.state.get(key, 0.0)


def fake_modules(fake):
    ac = types.ModuleType('ac')
    for name in dir(fake):
        if not name.startswith('_') and callable(getattr(fake, name)):
            setattr(ac, name, getattr(fake, name))
    acsys = types.ModuleType('acsys')

    class CS(object):
        pass
    for k in ('LapCount', 'LapTime', 'SpeedKMH', 'Gear', 'Gas', 'Brake', 'RPM', 'NormalizedSplinePosition',
              'WorldPosition', 'KersInput'):
        setattr(CS, k, k)
    acsys.CS = CS
    return ac, acsys


def load_app(fake, app_dir):
    """アプリを app_dir (apps/python/ene1_kv40 の写し) から読む。表は os.getcwd() の content/cars から探す"""
    ac, acsys = fake_modules(fake)
    sys.modules['ac'] = ac
    sys.modules['acsys'] = acsys
    spec = importlib.util.spec_from_file_location('ene1_kv40_app', os.path.join(app_dir, 'ene1_kv40.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_ac_dir(tmp):
    """作りものの AC のフォルダ (アプリと表だけ)"""
    acdir = os.path.join(tmp, 'assettocorsa')
    app_dir = os.path.join(acdir, 'apps', 'python', 'ene1_kv40')
    os.makedirs(app_dir)
    shutil.copy(APP, app_dir)
    ui = os.path.join(acdir, 'content', 'cars', 'ene1_kv40', 'ui')
    os.makedirs(ui)
    shutil.copy(TABLE, ui)
    return acdir, app_dir


def frame(app, fake, dt=1 / 30.0, **st):
    fake.state.update(st)
    app.acUpdate(dt)


def main():
    with open(APP, encoding='utf-8') as f:
        src = f.read()
    bad = py33_problems(src)
    check(not bad, 'AC の Python 3.3 で読める書き方' + ('' if not bad else ': ' + ', '.join(bad)))

    with open(TABLE, encoding='utf-8') as f:
        table = json.load(f)
    check(table.get('version') == 2 and 'rpms' in table, '表は回転数で引く形 (version 2)')

    P = dict(bc.PARAMS)
    tmp = tempfile.mkdtemp(prefix='ene1_app_')
    old_cwd = os.getcwd()
    try:
        acdir, app_dir = make_ac_dir(tmp)
        os.chdir(acdir)
        fake = FakeAC()
        app = load_app(fake, app_dir)
        app.acMain('1.16')
        check(app.table is not None, '表を読めた (AC のフォルダの content/cars から)')
        check(app.log_file is not None, '自分の車ならログを始める')
        test_lookup(app, table, P)
        test_ers(app, fake, table)
        test_restart_and_log(app, fake, acdir)
        app.acShutdown()

        test_goal_line_start(app_dir)
        test_goal_lap(app_dir, acdir)

        # ほかの車では何もしない
        fake2 = FakeAC()
        fake2.car = 'abarth500'
        app2 = load_app(fake2, app_dir)
        app2.acMain('1.16')
        frame(app2, fake2, Gear=2, Gas=1.0, RPM=1500, LapCount=0, LapTime=1000)
        check(app2.log_file is None and app2.mah == 0, 'ほかの車ではログも mAh も作らない')
        texts = ' '.join(str(t) for t in fake2.texts.values())
        check('not Ene-1' in texts, 'ほかの車ではそう表示する')

        # 古い表 (速さで引く形) は読まない
        with open(os.path.join(acdir, 'content', 'cars', 'ene1_kv40', 'ui', 'ene1_field_table.json'), 'w',
                  encoding='utf-8') as f:
            json.dump({'gears': [], 'speeds': [0, 1]}, f)
        fake3 = FakeAC()
        app3 = load_app(fake3, app_dir)
        app3.acMain('1.16')
        check(app3.table is None and any('install again' in str(t) for t in fake3.texts.values()),
              '古い表なら「入れ直す」と出す')
        app3.acShutdown()
    finally:
        os.chdir(old_cwd)
        shutil.rmtree(tmp, ignore_errors=True)
        sys.modules.pop('ac', None)
        sys.modules.pop('acsys', None)

    print()
    if FAILS:
        print('NG: %d 件' % len(FAILS))
        sys.exit(1)
    print('ALL PASS')


def test_lookup(app, table, P):
    gears = table['gears']
    rpms = table['rpms']
    # アクセル 0 は段 -1・電流 0
    ok = all(app.lookup(g['gear'], r, 0.0)[1:] == (-1, 0.0, 0.0) for g in gears for r in (0, 500, 1500, 2500))
    check(ok, 'アクセル 0 は段 -1、電流 0')
    # 電池から電流が流れているのに段 -1 にならない (アクセルが少し、回転数が表の間)
    bad = []
    for g in gears:
        for r in range(0, rpms[-1] + 1, 7):
            for gas in (0.005, 0.01, 0.02, 0.03, 0.049, 0.05, 0.07, 0.15, 0.55, 1.0):
                for boost in (False, True):
                    pack, step, ib, im = app.lookup(g['gear'], r, gas, boost)
                    if ib > 1e-6 and step < 0:
                        bad.append((g['gear'], r, gas, boost))
                    if step >= 0 and ib <= 1e-6:
                        bad.append((g['gear'], r, gas, boost, 'step without current'))
    check(not bad, '電流が流れているときは段 -1 にならない (アクセル 0.005〜1)' + ('' if not bad else ': %r' % bad[:5]))

    # スプロケットを変えても、drive() と同じ (AC の回転数で引くので歯数によらない)
    sp = dict(m.SIM_DEFAULTS)
    sp.update(bc.sim_params(P))
    sp['freezeBatteryAt'] = P['acBatteryUsed']
    rw = sp['tireDiameterM'] / 2
    curve = bc.motor_torque_curve(P)                       # power.lut
    coast = m.MOTOR.ke * m.MOTOR.i_fric / P['chainEff']    # coast.lut の 1780rpm の値
    worst = 0.0
    step_diff = []
    n = 0
    for teeth in (44, 52, 60, 72):
        final = teeth / float(P['driveTeeth'])
        for g in gears:
            ps = dict(sp, gearRatio=final)
            cap = sp['maxCurrentA']
            if g['pack'] == '48V':
                ps = m.params_48v(ps)
                cap = sp['maxCurrentA'] * ps['parallel'] / sp['parallel']
            bat = m.Battery(ps)
            for r in rpms[1:-1:3]:
                for gi in (1, 2, 5, 10):
                    gas = table['gas'][gi]
                    pack, step, ib, im = app.lookup(g['gear'], r, gas)
                    if step < 0:
                        continue
                    # AC が出しているトルク (build_car.py の field_table() と同じ式) を、この歯数の
                    # タイヤの力と速さにして drive() に渡す
                    c = 0.0 if r <= 20 else -coast * (r - 20) / (1780 - 20)
                    t_ac = (m.interp(curve, r) - c) * gas + c
                    v = r * 2 * math.pi / 60 / (g['ratio'] * final) * rw
                    f = t_ac * g['ratio'] * final / rw
                    d = m.drive(f, v, 0.0, bat, ps, cap)
                    n += 1
                    worst = max(worst, abs(d['ib'] - ib), abs(d['im'] - im))
                    if d['step'] != step:
                        step_diff.append((teeth, g['gear'], r, gas, step, d['step']))
    check(n > 100 and worst < 0.02 and not step_diff,
          'スプロケット 44T〜72T でも drive() と同じ段・電流 (%d 点、いちばん違う所 %.3f A)' % (n, worst)
          + ('' if not step_diff else ': %r' % step_diff[:5]))
    # 表の間の回転数・アクセルでは、まわりの点の間の電流になる
    bad = []
    for g in gears:
        for r in (333, 1111, 1777, 2421):
            for gas in (0.25, 0.63, 0.97):
                ib = app.lookup(g['gear'], r, gas)[2]
                near = [app.lookup(g['gear'], rr, aa)[2] for rr in (r - r % 20, r - r % 20 + 20)
                        for aa in (math.floor(gas * 10) / 10.0, math.ceil(gas * 10) / 10.0)]
                if not (min(near) - 1e-6 <= ib <= max(near) + 1e-6):
                    bad.append((g['gear'], r, gas))
    check(not bad, '表の間はまわりの点の間の電流' + ('' if not bad else ': %r' % bad[:5]))


def test_ers(app, fake, table):
    kj = table['ersKjPerLap']
    check(kj > 0, 'ERS の 1 周の仕事 %.3f kJ' % kj)
    # 押していないときは boost でない
    app.ers_j = 0.0
    frame(app, fake, Gear=2, Gas=1.0, RPM=1200, LapCount=1, LapTime=10000, KersInput=0.0, SpeedKMH=20)
    check(app.ers_j == 0.0 and 'ERS' not in fake.texts[app.labels['pack']], 'KERS のボタンを押していなければ ERS なし')
    # 押すと boost の表 (電池の電流が多い)
    ib_normal = app.lookup(1, 1200, 1.0)[2]
    ib_boost = app.lookup(1, 1200, 1.0, True)[2]
    check(ib_boost > ib_normal + 0.5, 'ERS の表は電池の電流が多い (%.2f A → %.2f A)' % (ib_normal, ib_boost))
    frame(app, fake, Gear=2, Gas=1.0, RPM=1200, LapCount=1, LapTime=10100, KersInput=1.0)
    check(app.ers_j > 0 and 'ERS' in fake.texts[app.labels['pack']], 'KERS のボタンを押すと ERS (表示と仕事)')
    # 使い切るまで押し続ける
    t = 10100
    n = 0
    while app.ers_j < kj * 1000 and n < 100000:
        t += 33
        frame(app, fake, Gear=2, Gas=1.0, RPM=1200, LapCount=1, LapTime=t, KersInput=1.0)
        n += 1
    used = app.ers_j
    frame(app, fake, Gear=2, Gas=1.0, RPM=1200, LapCount=1, LapTime=t + 33, KersInput=1.0)
    check(app.ers_j == used and 'ERS' not in fake.texts[app.labels['pack']],
          '1 周の仕事を使い切ったら ERS は止まる (%.0f s で %.3f kJ)' % (n / 30.0, used / 1000))
    frame(app, fake, Gear=2, Gas=1.0, RPM=1200, LapCount=2, LapTime=50, KersInput=1.0)
    check(0 < app.ers_j < used, '次の周になると、また使える')
    # ニュートラル・足すトルクが 0 の回転数では ERS にしない (表示もログも)
    app.ers_j = 0.0
    for i in range(8):
        frame(app, fake, Gear=1, Gas=1.0, RPM=1500, LapCount=2, LapTime=200 + i * 33, KersInput=1.0)
    check(app.ers_j == 0.0 and 'ERS' not in fake.texts[app.labels['pack']], 'ニュートラルでは KERS のボタンを押しても ERS にしない')
    app.log_file.flush()
    with open(app.log_path, encoding='utf-8') as f:
        last = f.read().splitlines()[-1].split(',')
    check(last[app.COLUMNS.index('gear')] == '0' and last[app.COLUMNS.index('ers')] == '0',
          'ニュートラルではログの ers も 0')
    hi = next(r for r in range(0, 4000, 10) if app.ers_torque(r) <= 0 and r > 1000)
    for i in range(8):
        frame(app, fake, Gear=2, Gas=1.0, RPM=hi + 50, LapCount=2, LapTime=500 + i * 33, KersInput=1.0)
    check(app.ers_j == 0.0 and 'ERS' not in fake.texts[app.labels['pack']],
          '足すトルクが 0 の回転数 (%d rpm より上) では ERS にしない' % hi)
    app.log_file.flush()
    with open(app.log_path, encoding='utf-8') as f:
        last = f.read().splitlines()[-1].split(',')
    check(last[app.COLUMNS.index('ers')] == '0', 'そのときログの ers も 0')
    # AC の acsys.CS.ERSCurrentKJ があれば、AC の数えた量を使う (アプリでは数えない)
    app.acsys.CS.ERSCurrentKJ = 'ERSCurrentKJ'
    try:
        frame(app, fake, Gear=2, Gas=1.0, RPM=1200, LapCount=2, LapTime=900, KersInput=1.0, ERSCurrentKJ=0.4)
        check(abs(app.ers_j - 400.0) < 1e-9 and 'ERS' in fake.texts[app.labels['pack']],
              'ERSCurrentKJ があれば AC の量 (0.4 kJ) を使い、まだ残っていれば ERS')
        frame(app, fake, Gear=2, Gas=1.0, RPM=1200, LapCount=2, LapTime=933, KersInput=1.0, ERSCurrentKJ=0.4)
        check(abs(app.ers_j - 400.0) < 1e-9, 'ERSCurrentKJ があるときは、アプリで足さない')
        frame(app, fake, Gear=2, Gas=1.0, RPM=1200, LapCount=2, LapTime=966, KersInput=1.0, ERSCurrentKJ=kj)
        check('ERS' not in fake.texts[app.labels['pack']], 'AC の量が 1 周の仕事に届いたら ERS は止まる')
    finally:
        del app.acsys.CS.ERSCurrentKJ
        fake.state.pop('ERSCurrentKJ', None)
    app.ers_j = 0.0
    frame(app, fake, Gear=2, Gas=1.0, RPM=1200, LapCount=2, LapTime=1000, KersInput=1.0)
    check(app.ers_j > 0, 'ERSCurrentKJ がない AC では、アプリで数える')
    # KersInput がない AC でも止まらない
    fake.no_kers = True
    try:
        frame(app, fake, Gear=2, Gas=1.0, RPM=1200, LapCount=2, LapTime=100, KersInput=1.0)
        check(True, 'acsys.CS.KersInput がなくても止まらない')
    except Exception as e:
        check(False, 'acsys.CS.KersInput がなくても止まらない: %r' % e)
    fake.no_kers = False


def test_restart_and_log(app, fake, acdir):
    log_dir = app.LOG_DIR
    first = app.log_path
    # しばらく走る (30 fps、ずれる時間)
    fake.state.update(KersInput=0.0)
    lap_ms = 1000
    for i in range(300):
        dt = 0.033 if i % 2 else 0.034
        lap_ms += int(dt * 1000)
        frame(app, fake, dt, Gear=2, Gas=1.0, RPM=1500, LapCount=3, LapTime=lap_ms, SpeedKMH=30)
    check(app.mah > 0, 'mAh が増える (%.1f mAh)' % app.mah)
    t_before = app.t_total
    # 同じ周で周の時間が 0 に戻る = やり直し
    frame(app, fake, 0.033, Gear=2, Gas=0.0, RPM=0, LapCount=3, LapTime=0, SpeedKMH=0)
    check(app.mah == 0 and app.t_total < 0.05, 'やり直す (同じ周で周の時間が 0 に戻る) と mAh と時間が 0 に戻る')
    check(app.log_path != first and os.path.exists(app.log_path), 'やり直すと新しいログのファイルを作る')
    with open(first, encoding='utf-8') as f:
        rows = f.read().splitlines()
    # 300 フレーム x 約 0.0335 s = 約 10.05 s → 10 Hz で約 100 行 (見出しの 1 行を足す)
    expect = int(t_before * app.LOG_HZ)
    check(abs((len(rows) - 1) - expect) <= 1,
          'ログの行の数がずれない (%.2f s で %d 行。10 Hz なら %d 行)' % (t_before, len(rows) - 1, expect))
    check(rows[0].split(',') == app.COLUMNS, 'ログの見出し')
    check(all(len(r.split(',')) == len(app.COLUMNS) for r in rows[1:]), 'ログの行の列の数がそろう')
    # 周回数が減る = やり直し
    for i in range(30):
        frame(app, fake, 0.033, Gear=2, Gas=1.0, RPM=1500, LapCount=1, LapTime=1000 + i * 33)
    second = app.log_path
    check(app.mah > 0, 'やり直したあとも mAh を数える')
    frame(app, fake, 0.033, Gear=2, Gas=0.0, RPM=0, LapCount=0, LapTime=500)
    check(app.mah == 0 and app.log_path != second, '周回数が減ってもやり直し (mAh 0、新しいログ)')
    # 遅いフレーム (一時停止のあと) でも、まとめて何行も書かない。mAh・ERS・時間も跳ね上がらない
    app.close_log()
    app.open_log()
    p = app.log_path
    mah0, t0 = app.mah, app.t_total
    app.ers_j = 0.0
    frame(app, fake, 5.0, Gear=2, Gas=1.0, RPM=1500, LapCount=0, LapTime=600, KersInput=1.0)
    check(app.mah == mah0 and app.t_total == t0 and app.ers_j == 0.0,
          '一時停止のあとの長いフレーム (5 s) は mAh・ERS・時間に足さない')
    for dt in (0.0, -0.1, float('nan')):
        frame(app, fake, dt, Gear=2, Gas=1.0, RPM=1500, LapCount=0, LapTime=600, KersInput=1.0)
    check(app.mah == mah0 and app.t_total == t0, '時間が 0・負・NaN のフレームも足さない')
    frame(app, fake, 0.4, Gear=2, Gas=1.0, RPM=1500, LapCount=0, LapTime=1000, KersInput=0.0)
    ib = app.lookup(1, 1500, 1.0)[2]
    check(abs(app.mah - mah0 - ib * 0.4 / 3.6) < 1e-6 and abs(app.t_total - t0 - 0.4) < 1e-9,
          '少し長いだけのフレーム (0.4 s。止まらずに走っている) は足す')
    for i in range(3):
        frame(app, fake, 0.01, Gear=2, Gas=1.0, RPM=1500, LapCount=0, LapTime=1010 + i * 10)
    app.close_log()
    with open(p, encoding='utf-8') as f:
        n = len(f.read().splitlines()) - 1
    check(n <= 5, '長いフレームのあとにまとめて書かない (%d 行)' % n)
    # UTF-8 で開く
    check("encoding='utf-8'" in open(APP, encoding='utf-8').read().replace('"', "'"),
          'ファイルは UTF-8 で開く (encoding を書く)')
    # ログのボタン
    app.on_log_clicked()
    check(app.log_file is None and fake.texts[app.btn_log] == 'LOG: OFF', 'ボタンでログを止める')
    app.on_log_clicked()
    check(app.log_file is not None and fake.texts[app.btn_log] == 'LOG: ON', 'ボタンでログを始める')
    check(len(os.listdir(log_dir)) >= 4, 'ログは上書きしない (%d ファイル)' % len(os.listdir(log_dir)))


def test_goal_line_start(app_dir):
    """Lua アプリ (ene1_start) がゴールラインの 1.54m 手前に置いた車で走り出し、0 周目のまま
    周の時間が 0 に戻っても (計測の始まり) やり直しにしない。本当のやり直しはやり直しにする"""
    fake = FakeAC()
    app = load_app(fake, app_dir)
    log_dir = app.LOG_DIR
    files0 = set(os.listdir(log_dir))
    app.acMain('1.16')
    first = app.log_path
    st = dict(Gear=2, LapCount=0, KersInput=0.0, Brake=0.0)
    lap_ms = 0
    # セッションの始まり: 止まっている。Lua アプリが 0.5 s 後に車を移す (周の時間が戻ることがあるとして、まだ何も
    # 使っていないので、やり直しにしない)
    for i in range(15):
        lap_ms += 33
        frame(app, fake, 0.033, Gas=0.0, RPM=0, SpeedKMH=0.0, LapTime=lap_ms, **st)
    frame(app, fake, 0.033, Gas=0.0, RPM=0, SpeedKMH=0.0, LapTime=0, **st)
    lap_ms = 0
    check(app.log_path == first, 'まだ何も使っていないときに周の時間が戻っても、新しいログにしない')
    # 走り出す (約 1.75 s で 6 km/h、1.54m 先のゴールラインを越える)
    for i in range(53):
        lap_ms += 33
        kmh = 6.0 * i / 52.0
        frame(app, fake, 0.033, Gas=1.0, RPM=kmh / 3.6 / 0.174 * 3 * 60 / (2 * math.pi), SpeedKMH=kmh,
              LapTime=lap_ms, **st)
    mah_before = app.mah
    t_before = app.t_total
    check(mah_before > 0, '走り出すと mAh が増える (%.2f mAh)' % mah_before)
    # ゴールラインを越える: 0 周目のまま、周の時間が 0 に戻る (計測の始まり)
    lap_ms = 0
    for i in range(30):
        frame(app, fake, 0.033, Gas=1.0, RPM=150 + i, SpeedKMH=6.0 + i * 0.1, LapTime=lap_ms, **st)
        lap_ms += 33
    check(app.mah > mah_before and app.t_total > t_before, 'ゴールラインを越えても mAh と時間を 0 にしない')
    new_files = set(os.listdir(log_dir)) - files0
    check(app.log_path == first and new_files == {os.path.basename(first)},
          'ゴールラインを越えてもログのファイルは 1 つのまま (%r)' % sorted(new_files))
    app.log_file.flush()
    with open(first, encoding='utf-8') as f:
        rows = [r.split(',') for r in f.read().splitlines()[1:]]
    ts = [float(r[0]) for r in rows]
    laps = [float(r[2]) for r in rows]
    check(all(b > a for a, b in zip(ts, ts[1:])) and any(b < a for a, b in zip(laps, laps[1:])),
          'ログの時刻は続き、周の時間だけが 0 に戻る')
    # 0 周目で止まって周の時間が戻る (やり直し) は、やり直しにする
    frame(app, fake, 0.033, Gas=0.0, RPM=0, SpeedKMH=0.0, LapTime=0, **st)
    check(app.mah == 0 and app.log_path != first, '0 周目でも、止まった状態で周の時間が戻ればやり直し')
    second = app.log_path
    # ピットのボックスに戻った (落ちて揺れて少し速さが出ている) ときもやり直し
    lap_ms = 0
    for i in range(30):
        lap_ms += 33
        frame(app, fake, 0.033, Gas=1.0, RPM=600, SpeedKMH=20.0, LapTime=lap_ms, **dict(st, LapCount=1))
    fake.in_pit = True
    frame(app, fake, 0.033, Gas=0.0, RPM=0, SpeedKMH=3.0, LapTime=0, **dict(st, LapCount=1))
    fake.in_pit = False
    check(app.mah == 0 and app.log_path != second, 'ピットのボックスに戻って周の時間が戻ればやり直し')
    third = app.log_path
    # 周回数が 1 つ増えるのが 1 フレーム遅れても (周の時間だけ先に 0 に戻る)、走っていればやり直しにしない
    lap_ms = 0
    for i in range(30):
        lap_ms += 33
        frame(app, fake, 0.033, Gas=1.0, RPM=1500, SpeedKMH=50.0, LapTime=lap_ms, **dict(st, LapCount=1))
    frame(app, fake, 0.033, Gas=1.0, RPM=1500, SpeedKMH=50.0, LapTime=0, **dict(st, LapCount=1))
    frame(app, fake, 0.033, Gas=1.0, RPM=1500, SpeedKMH=50.0, LapTime=33, **dict(st, LapCount=2))
    check(app.mah > 0 and app.log_path == third, '走っているときに周の時間が戻っても (ゴールライン) やり直しにしない')
    # ac.isCarInPit がない AC でも止まらない (速さだけで決める)
    for i in range(30):
        frame(app, fake, 0.033, Gas=1.0, RPM=1500, SpeedKMH=50.0, LapTime=66 + i * 33, **dict(st, LapCount=2))
    del app.ac.isCarInPit
    try:
        frame(app, fake, 0.033, Gas=0.0, RPM=0, SpeedKMH=0.0, LapTime=0, **dict(st, LapCount=2))
        check(app.mah == 0 and app.log_path != third, 'ac.isCarInPit がない AC でも、止まって周の時間が戻ればやり直し')
    except Exception as e:
        check(False, 'ac.isCarInPit がない AC でも止まらない: %r' % e)
    app.acShutdown()


def test_goal_lap(app_dir, acdir):
    fake = FakeAC()
    app = load_app(fake, app_dir)
    app.acMain('1.16')
    check(app.goal == 0.0525 and app.goal_src == 'built-in', 'rt_suzuka の suzukagp のゴールラインは決まった値 0.0525')
    st = dict(Gear=2, Gas=1.0, RPM=1500, KersInput=0.0, Brake=0.0, LapCount=0)
    # ピットから Lua アプリがゴールラインの手前に移す (大きく跳ぶ・止まっている): 数えない
    frame(app, fake, 0.033, SpeedKMH=0.0, NormalizedSplinePosition=0.95, LapTime=100, **st)
    frame(app, fake, 0.033, SpeedKMH=0.0, NormalizedSplinePosition=0.0522, LapTime=133, **st)
    check(app.goal_lap == 0, '車を移しても (大きく跳ぶ) 数えない')
    # 止まったまま少し揺れてラインを越えても数えない
    frame(app, fake, 0.033, SpeedKMH=0.2, NormalizedSplinePosition=0.05252, LapTime=166, **st)
    frame(app, fake, 0.033, SpeedKMH=0.2, NormalizedSplinePosition=0.05248, LapTime=200, **st)
    check(app.goal_lap == 0, '止まっている (1 km/h より遅い) ときは数えない')
    # 走り出してラインを越える: 1 周目が始まる
    pos, lap_ms, after = 0.05248, 200, 0
    while pos < 0.0530:
        pos += 0.00002
        lap_ms += 33
        frame(app, fake, 0.033, SpeedKMH=12.0, NormalizedSplinePosition=pos % 1.0, LapTime=lap_ms, **st)
        if app.goal_lap == 1:
            after += 1                   # このループで、ラインを越えたあとのフレーム
    check(app.goal_lap == 1 and app.last_goal_lap_s is None, '前に進んでラインを越えると goal lap 1 が始まる')
    t_start, mah_start = app.goal_t0, app.goal_mah0
    # 1 周走る (0.0002 ずつ = 約 1.15 m/フレーム)。AC の計測ライン (0.00065) で周の時間が 0 に戻っても数えない
    frames = 0
    while True:
        pos += 0.0002
        frames += 1
        lap_ms += 33
        p = pos % 1.0
        if frames == int((1.00065 - 0.0530) / 0.0002):
            lap_ms = 0
            st['LapCount'] = 1
        frame(app, fake, 0.033, SpeedKMH=120.0, NormalizedSplinePosition=p, LapTime=lap_ms, **st)
        if app.goal_lap == 1 and frames == int((1.00065 - 0.0530) / 0.0002) + 5:
            check(True, 'AC の計測ラインを越えても (周の時間が 0 に戻っても) goal lap は 1 のまま')
        if app.goal_lap >= 2 or frames > 6000:
            break
    check(app.goal_lap == 2, 'もう一度ラインを越えると goal lap 2 (%d フレーム)' % frames)
    check(app.last_goal_lap_s is not None and abs(app.last_goal_lap_s - (app.goal_t0 - t_start)) < 1e-9
          and abs(app.last_goal_lap_s - (after - 1 + frames) * 0.033) < 0.05,
          '前の周の時間 = ラインからラインまで (%.2f s)' % (app.last_goal_lap_s or 0))
    check(app.last_goal_lap_mah is not None and app.last_goal_lap_mah > 0
          and abs(app.last_goal_lap_mah - (app.goal_mah0 - mah_start)) < 1e-9, '前の周の mAh も出す')
    texts = ' '.join(str(x) for x in fake.texts.values())
    check('goal lap 2' in texts and 'last ' in texts, '画面に goal lap と前の周を出す')
    # 後ろに進んで越えても数えない
    frame(app, fake, 0.033, SpeedKMH=5.0, NormalizedSplinePosition=0.0524, LapTime=lap_ms, **st)
    check(app.goal_lap == 2, '後ろに進んでラインを越えても数えない')
    # ログの列
    app.log_file.flush()
    with open(app.log_path, encoding='utf-8') as f:
        rows = [r.split(',') for r in f.read().splitlines()]
    i = rows[0].index('goal_lap')
    check(rows[0][-3:] == ['goal_lap', 'goal_lap_time_s', 'goal_lap_mah'], 'ログの最後に goal lap の列')
    laps = [int(r[i]) for r in rows[1:]]
    check(1 in laps and all(b >= a for a, b in zip(laps, laps[1:])), 'ログの goal_lap は 0 から増えていく')
    # やり直しで 0 に戻す
    frame(app, fake, 0.033, Gear=2, Gas=0.0, RPM=0, SpeedKMH=0.0, NormalizedSplinePosition=0.0522, LapTime=0,
          LapCount=1, KersInput=0.0)
    check(app.goal_lap == 0 and app.last_goal_lap_s is None, 'やり直すと goal lap も 0 に戻す')
    app.acShutdown()

    # goal_line.ini (入れるスクリプトの -GoalLine) があればそれを使う。レイアウトの値が先
    lua_dir = os.path.join(acdir, 'apps', 'lua', 'ene1_start')
    os.makedirs(lua_dir)
    with open(os.path.join(lua_dir, 'goal_line.ini'), 'w', encoding='ascii') as f:
        f.write('; x\r\n[rt_suzuka]\r\nLINE_PROGRESS=0.2\r\n[rt_suzuka/suzukagp]\r\nLINE_PROGRESS = 0.3\r\n'
                '[other]\r\nLINE_PROGRESS=1.5\r\n')
    fake = FakeAC()
    app = load_app(fake, app_dir)
    app.acMain('1.16')
    check(app.goal == 0.3 and app.goal_src == 'installer', 'goal_line.ini のレイアウトの値を使う')
    app.acShutdown()
    fake = FakeAC()
    fake.layout = ''
    app = load_app(fake, app_dir)
    app.acMain('1.16')
    check(app.goal == 0.2, 'レイアウトが空なら goal_line.ini のコースの値')
    app.acShutdown()
    fake = FakeAC()
    fake.track, fake.layout = 'other', ''
    app = load_app(fake, app_dir)
    app.acMain('1.16')
    check(app.goal is None, '0〜1 の外の値は使わない')
    frame(app, fake, 0.033, Gear=2, Gas=1.0, RPM=1500, SpeedKMH=50.0, NormalizedSplinePosition=0.5, LapTime=0)
    frame(app, fake, 0.033, Gear=2, Gas=1.0, RPM=1500, SpeedKMH=50.0, NormalizedSplinePosition=0.5002, LapTime=33)
    check(app.goal_lap == 0 and any('not set' in str(x) for x in fake.texts.values()),
          'ゴールラインのないコースでは数えず、そう出す')
    app.acShutdown()
    os.remove(os.path.join(lua_dir, 'goal_line.ini'))
    check(app.builtin_goal('RT_Suzuka', 'SuzukaGP') == 0.0525 and app.builtin_goal('rt_suzuka', 'east') is None,
          '決まった値: 大文字と小文字は区別しない、ほかのレイアウトにはない')
    # Lua アプリと同じ決まった値か
    lua = open(os.path.join(ROOT, 'apps', 'lua', 'ene1_start', 'ene1_start.lua'), encoding='utf-8').read()
    check("['rt_suzuka/suzukagp'] = 0.0525, ['rt_suzuka/suzukagp_ene1'] = 0.0525, ['rt_suzuka'] = 0.0525" in lua,
          'Lua アプリ (ene1_start) と同じ決まった値')
    check(app.builtin_goal('rt_suzuka', 'suzukagp_ene1') == 0.0525, '決まった値: バックストレートを直したレイアウト (suzukagp_ene1) も 0.0525')


if __name__ == '__main__':
    main()
