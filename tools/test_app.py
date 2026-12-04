#!/usr/bin/env python3
"""AC の Python アプリ (apps/python/ene1_kv40/ene1_kv40.py) を、作りものの ac・acsys で動かして確かめる (CI 用)

  python3 tools/test_app.py

AC は使わない。AC の中の本当の動き (acsys.CS.KersInput があるか、AC の Python 3.3 で動くか) は AC で確かめる。

確かめること:
  - AC の Python (3.3) で読める書き方か (f-string、:=、async、match などを使っていないか。ast で見る)
  - lookup(): アクセル 0 は段 -1・電流 0。電池から電流が流れているのに段 -1 にならない (アクセルが少しのとき)
  - lookup(): スプロケット (44T〜72T) を変えても、鈴鹿シミュのモーターのモデル (drive()) と同じ段・電流になる
    (AC の回転数で引くので、歯数によらない)
  - ERS (KERS のボタン): 押している間は boost の表を使い、1 周の仕事 (ersKjPerLap) を使い切ったら止まる。周が変わると戻る
  - セッションのやり直し (周回数が減る、同じ周で周の時間が 0 に戻る) で mAh・時間を 0 にして、新しいログを作る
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
    # 遅いフレーム (一時停止のあと) でも、まとめて何行も書かない
    app.close_log()
    app.open_log()
    p = app.log_path
    frame(app, fake, 5.0, Gear=2, Gas=1.0, RPM=1500, LapCount=0, LapTime=600)
    for i in range(3):
        frame(app, fake, 0.01, Gear=2, Gas=1.0, RPM=1500, LapCount=0, LapTime=610 + i * 10)
    app.close_log()
    with open(p, encoding='utf-8') as f:
        n = len(f.read().splitlines()) - 1
    check(n <= 2, '長いフレームのあとにまとめて書かない (%d 行)' % n)
    # UTF-8 で開く
    check("encoding='utf-8'" in open(APP, encoding='utf-8').read().replace('"', "'"),
          'ファイルは UTF-8 で開く (encoding を書く)')
    # ログのボタン
    app.on_log_clicked()
    check(app.log_file is None and fake.texts[app.btn_log] == 'LOG: OFF', 'ボタンでログを止める')
    app.on_log_clicked()
    check(app.log_file is not None and fake.texts[app.btn_log] == 'LOG: ON', 'ボタンでログを始める')
    check(len(os.listdir(log_dir)) >= 4, 'ログは上書きしない (%d ファイル)' % len(os.listdir(log_dir)))


if __name__ == '__main__':
    main()
