# Ene-1 KV-40: variable field step display and data logger (Assetto Corsa Python app)
#
# Installed by tools/install_car.py / install_car.ps1 into assettocorsa\apps\python\ene1_kv40.
# Turn it on in Content Manager (Settings -> Assetto Corsa -> Apps -> Python apps: "ene1_kv40"),
# then open it from the app bar on the right side of the screen while driving.
#
# AC has no "field step" of its own: power.lut already holds the torque of the best step.
# The table content/cars/ene1_kv40/ui/ene1_field_table.json (made by tools/build_car.py with the
# same motor model as the Suzuka sim) says which step the real motor would use to give the force
# AC is giving now (gear, speed, gas). Gear 1 = 24 V, gear 2 = 48 V.
# Battery current is integrated into mAh like the team's power meter (24 V basis: counts twice
# while on 48 V).
#
# Written for the Python 3.3 inside AC: no f-strings. Labels are ASCII (AC fonts lack Japanese).

import ac
import acsys
import json
import os
import time

CAR_ID = 'ene1_kv40'
LOG_HZ = 10.0
APP_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(APP_DIR, 'logs')
COLUMNS = ['time_s', 'lap', 'lap_time_s', 'spline', 'speed_kmh', 'gear', 'pack', 'field_step',
           'gas', 'brake', 'rpm', 'battery_a', 'motor_a', 'mah_24v', 'x', 'y', 'z']

app = None
labels = {}
btn_log = None
table = None
is_ours = False
logging_on = True
log_file = None
log_path = ''
t_total = 0.0
t_log = 0.0
mah = 0.0
rows_since_flush = 0


def find_table():
    rel = os.path.join('content', 'cars', CAR_ID, 'ui', 'ene1_field_table.json')
    for base in (os.getcwd(), os.path.join(APP_DIR, '..', '..', '..')):
        p = os.path.join(base, rel)
        if os.path.exists(p):
            return p
    return None


def load_table():
    p = find_table()
    if not p:
        return None
    with open(p, 'r') as f:
        return json.load(f)


def lookup(gear, kmh, gas):
    """(pack, step, battery A, motor A) for AC gear (1 = 24 V, 2 = 48 V). step -1 = no drive"""
    if not table or gear < 1 or gear > len(table['gears']):
        return ('-', -1, 0.0, 0.0)
    g = table['gears'][gear - 1]
    speeds = table['speedsKmh']
    i = int(round(min(max(kmh, speeds[0]), speeds[-1]))) - speeds[0]
    gs = table['gas']
    x = min(max(gas, 0.0), 1.0) * (len(gs) - 1)
    j0 = int(x)
    j1 = min(j0 + 1, len(gs) - 1)
    w = x - j0
    step = g['steps'][i][j1 if w >= 0.5 else j0]
    ib = g['batteryA'][i][j0] * (1 - w) + g['batteryA'][i][j1] * w
    im = g['motorA'][i][j0] * (1 - w) + g['motorA'][i][j1] * w
    return (g['pack'], step, ib, im)


def add_label(name, x, y, size):
    l = ac.addLabel(app, '')
    ac.setPosition(l, x, y)
    ac.setFontSize(l, size)
    labels[name] = l
    return l


def open_log():
    global log_file, log_path
    try:
        if not os.path.isdir(LOG_DIR):
            os.makedirs(LOG_DIR)
        stem = os.path.join(LOG_DIR, time.strftime('ene1_%Y%m%d_%H%M%S'))
        log_path = stem + '.csv'
        n = 2
        while os.path.exists(log_path):          # never overwrite an earlier log
            log_path = '%s_%d.csv' % (stem, n)
            n += 1
        log_file = open(log_path, 'w')
        log_file.write(','.join(COLUMNS) + '\n')
        ac.log('ene1_kv40: logging to ' + log_path)
    except Exception as e:
        log_file = None
        ac.log('ene1_kv40: cannot open log: ' + repr(e))


def close_log():
    global log_file
    if log_file:
        try:
            log_file.close()
        except Exception:
            pass
    log_file = None


def on_log_clicked(*args):
    global logging_on
    logging_on = not logging_on
    if logging_on:
        open_log()
    else:
        close_log()
    update_button()


def update_button():
    if btn_log is not None:
        ac.setText(btn_log, 'LOG: ON' if logging_on else 'LOG: OFF')


def acMain(ac_version):
    global app, btn_log, table, is_ours
    app = ac.newApp('ene1_kv40')
    ac.setSize(app, 260, 210)
    ac.setTitle(app, 'Ene-1 field')
    add_label('pack', 10, 30, 20)
    add_label('step', 10, 55, 44)
    add_label('amps', 10, 110, 16)
    add_label('mah', 10, 130, 16)
    add_label('spline', 10, 150, 14)
    add_label('info', 10, 185, 12)
    btn_log = ac.addButton(app, '')
    ac.setPosition(btn_log, 170, 30)
    ac.setSize(btn_log, 80, 24)
    ac.addOnClickedListener(btn_log, on_log_clicked)
    is_ours = ac.getCarName(0) == CAR_ID
    try:
        table = load_table()
    except Exception as e:
        table = None
        ac.log('ene1_kv40: cannot read table: ' + repr(e))
    if not is_ours:
        ac.setText(labels['info'], 'not Ene-1 KV-40: nothing to do')
    elif not table:
        ac.setText(labels['info'], 'ene1_field_table.json not found')
    if is_ours and logging_on:
        open_log()
    update_button()
    return 'ene1_kv40'


def acUpdate(deltaT):
    global t_total, t_log, mah, rows_since_flush
    if not is_ours:
        return
    t_total += deltaT
    kmh = ac.getCarState(0, acsys.CS.SpeedKMH)
    gear = ac.getCarState(0, acsys.CS.Gear) - 1          # AC: 0 = R, 1 = N, 2 = 1st
    gas = ac.getCarState(0, acsys.CS.Gas)
    pack, step, ib, im = lookup(gear, kmh, gas)
    # mAh on the 24 V basis (like the power meter): 48 V pack current counts twice
    if pack == '48V':
        mah += ib * 2 * deltaT / 3.6
    elif pack == '24V':
        mah += ib * deltaT / 3.6

    if gear < 1:
        ac.setText(labels['pack'], 'N' if gear == 0 else 'R')
    else:
        ac.setText(labels['pack'], 'gear %d  %s' % (gear, pack))
    ac.setText(labels['step'], 'FIELD %d' % step if step >= 0 else 'FIELD -')
    ac.setText(labels['amps'], 'bat %.1f A   motor %.1f A' % (ib, im))
    ac.setText(labels['mah'], '%.0f mAh (24V basis)' % mah)
    # track position 0-1 (for the goal line setting of the start-on-line script: lineProgress)
    ac.setText(labels['spline'], 'track pos %.5f' % ac.getCarState(0, acsys.CS.NormalizedSplinePosition))
    if log_file:
        ac.setText(labels['info'], os.path.basename(log_path))

    if not log_file:
        return
    t_log += deltaT
    if t_log < 1.0 / LOG_HZ:
        return
    t_log = 0.0
    lap = ac.getCarState(0, acsys.CS.LapCount)
    spline = ac.getCarState(0, acsys.CS.NormalizedSplinePosition)
    pos = ac.getCarState(0, acsys.CS.WorldPosition)
    row = [
        '%.2f' % t_total, '%d' % lap, '%.3f' % (ac.getCarState(0, acsys.CS.LapTime) / 1000.0),
        '%.5f' % spline, '%.2f' % kmh, '%d' % gear, pack, '%d' % step,
        '%.3f' % gas, '%.3f' % ac.getCarState(0, acsys.CS.Brake), '%.0f' % ac.getCarState(0, acsys.CS.RPM),
        '%.2f' % ib, '%.2f' % im, '%.1f' % mah,
        '%.2f' % pos[0], '%.2f' % pos[1], '%.2f' % pos[2],
    ]
    try:
        log_file.write(','.join(row) + '\n')
        rows_since_flush += 1
        if rows_since_flush >= LOG_HZ:          # write to disk once a second (keeps the data if AC crashes)
            log_file.flush()
            rows_since_flush = 0
    except Exception as e:
        ac.log('ene1_kv40: log write failed: ' + repr(e))
        close_log()


def acShutdown():
    close_log()
