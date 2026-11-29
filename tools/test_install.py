#!/usr/bin/env python3
"""tools/install_car.py を、作りものの Assetto Corsa のフォルダで確かめる (CI 用)

  python3 tools/test_install.py

本物の AC のファイルは使わない。借りる車の 3D モデル・音などは中身のない作りもののファイル。
"""

import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, 'tools', 'install_car.py')
FAILS = []


def check(cond, what):
    print(('OK ' if cond else 'NG ') + what)
    if not cond:
        FAILS.append(what)


def touch(path, text='x'):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(text)


def run(ac, *args):
    r = subprocess.run([sys.executable, SCRIPT, '--ac', ac, *args], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def snapshot(d):
    out = {}
    for dirpath, _dirs, files in os.walk(d):
        for f in files:
            p = os.path.join(dirpath, f)
            out[os.path.relpath(p, d)] = open(p, 'rb').read()
    return out


def main():
    with tempfile.TemporaryDirectory(prefix='fake_ac_') as tmp:
        ac = os.path.join(tmp, 'assettocorsa')
        cars = os.path.join(ac, 'content', 'cars')
        # Kunos の車のような作りもの (音の GUID は content/sfx/GUIDs.txt にまとめてある)
        k = os.path.join(cars, 'abarth500')
        for f in ('abarth500.kn5', 'abarth500_lod_b.kn5', 'collider.kn5', 'driver_base_pos.knh',
                  'animations/steer.ksanim', 'body_shadow.png', 'tyre_0_shadow.png', 'sfx/abarth500.bank',
                  'skins/red/body.dds', 'skins/red/ui_skin.json', 'data.acd'):
            touch(os.path.join(k, f), 'kunos ' + f)
        touch(os.path.join(ac, 'content', 'sfx', 'GUIDs.txt'),
              '{1} event:/cars/abarth500/engine_ext\n{2} event:/cars/abarth500/engine_int\n{3} bank:/abarth500\n'
              '{4} event:/cars/abarth500_s1/engine_ext\n{5} bank:/abarth500_s1\n{6} bus:/\n')
        # MOD の車のような作りもの (GUIDs.txt を自分の sfx に持つ。ドライバーなし)
        mod = os.path.join(cars, 'modcar')
        for f in ('modcar_main.kn5', 'collider.kn5', 'sfx/modcar.bank'):
            touch(os.path.join(mod, f), 'mod ' + f)
        touch(os.path.join(mod, 'sfx', 'GUIDs.txt'),
              '{a} event:/cars/modcar/engine_ext\n{b} bank:/modcar\n{c} bus:/\n{d} bank:/common\n')
        before = snapshot(k)

        code, out = run(ac, '--list-donors')
        check(code == 0 and 'abarth500' in out and 'modcar' in out, '借りられる車の一覧')

        code, out = run(ac, '--donor', 'abarth500', '--dry-run')
        check(code == 0 and not os.path.exists(os.path.join(cars, 'ene1_kv40')), '--dry-run ではファイルを変えない')

        code, out = run(ac, '--donor', 'abarth500')
        check(code == 0, '入れる (Kunos の車から借りる)')
        for cid in ('ene1_kv40', 'ene1_kv40_4w'):
            d = os.path.join(cars, cid)
            check(open(os.path.join(d, f'{cid}.kn5')).read() == 'kunos abarth500.kn5', f'{cid}: 3D モデル (LOD のいちばん近いもの) を車の名前で')
            check(os.path.exists(os.path.join(d, 'collider.kn5')), f'{cid}: 当たり判定')
            check(os.path.exists(os.path.join(d, 'driver_base_pos.knh'))
                  and os.path.exists(os.path.join(d, 'animations', 'steer.ksanim'))
                  and os.path.exists(os.path.join(d, 'data', 'driver3d.ini')), f'{cid}: ドライバー')
            check(os.path.exists(os.path.join(d, 'sfx', f'{cid}.bank')), f'{cid}: 音の bank')
            guids = open(os.path.join(d, 'sfx', 'GUIDs.txt')).read().split('\n')
            check(f'{{1}} event:/cars/{cid}/engine_ext' in guids and f'{{3}} bank:/{cid}' in guids
                  and not any('abarth500' in g for g in guids), f'{cid}: GUID の名前の書き換え (ほかの車の行は入れない)')
            check(os.path.exists(os.path.join(d, 'data', 'power.lut')) and os.path.exists(os.path.join(d, 'ui', 'ui_car.json')),
                  f'{cid}: 物理データと UI')
            check(not os.path.exists(os.path.join(d, 'data.acd')), f'{cid}: data.acd を持ってこない')
        check(snapshot(k) == before, '借りた車のファイルは変えない')

        # 自分のスキンを足してから、別の車から借り直す
        touch(os.path.join(cars, 'ene1_kv40', 'skins', 'mine', 'ui_skin.json'), '{}')
        code, out = run(ac, '--donor', 'modcar', '--car', 'ene1_kv40')
        d = os.path.join(cars, 'ene1_kv40')
        check(code == 0, '借り直す (MOD の車から、ドライバーなし)')
        check(open(os.path.join(d, 'ene1_kv40.kn5')).read() == 'mod modcar_main.kn5', '3D モデルが入れ替わる')
        check(not os.path.exists(os.path.join(d, 'driver_base_pos.knh'))
              and not os.path.exists(os.path.join(d, 'animations'))
              and not os.path.exists(os.path.join(d, 'body_shadow.png')), '前に借りたファイルが残らない')
        check(not os.path.exists(os.path.join(d, 'data', 'driver3d.ini')), 'ドライバーがない車から借りると driver3d.ini を消す')
        guids = open(os.path.join(d, 'sfx', 'GUIDs.txt')).read()
        check('event:/cars/ene1_kv40/engine_ext' in guids and 'bank:/common' in guids, 'MOD の車の GUIDs.txt から')
        check(os.path.exists(os.path.join(d, 'skins', 'mine', 'ui_skin.json')), '自分で足したスキンは残す')

        # このスクリプトで入れたものでない車は上書きしない・消さない
        other = os.path.join(cars, 'ene1_kv40_4w')
        code, out = run(ac, '--remove', '--car', 'ene1_kv40_4w')
        check(code == 0 and not os.path.exists(other), '消す')
        touch(os.path.join(other, 'data', 'car.ini'), '[HEADER]\nVERSION=1\n')
        code, out = run(ac, '--donor', 'abarth500', '--car', 'ene1_kv40_4w')
        check(code != 0 and open(os.path.join(other, 'data', 'car.ini')).read().startswith('[HEADER]'),
              'ほかの人の同じ名前の車は上書きしない')
        code, out = run(ac, '--remove', '--car', 'ene1_kv40_4w')
        check(os.path.exists(other), 'ほかの人の同じ名前の車は消さない')

        code, out = run(ac, '--donor', 'nothing')
        check(code != 0, 'ない車を指定するとエラー')

    print()
    print('ALL PASS' if not FAILS else f'{len(FAILS)} FAIL')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
