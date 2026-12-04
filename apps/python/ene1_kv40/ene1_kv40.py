# Ene-1 KV-40: variable field step display and data logger (Assetto Corsa Python app)
#
# Installed by tools/install_car.py / install_car.ps1 into assettocorsa\apps\python\ene1_kv40.
# Turn it on in Content Manager (Settings -> Assetto Corsa -> Apps -> Python apps: "ene1_kv40"),
# then open it from the app bar on the right side of the screen while driving.
#
# AC has no "field step" of its own: power.lut already holds the torque of the best step.
# The table content/cars/ene1_kv40/ui/ene1_field_table.json (made by tools/build_car.py with the
# same motor model as the Suzuka sim) says which step the real motor would use to give the torque
# AC is giving now (gear, AC rpm, gas). Gear 1 = 24 V, gear 2 = 48 V. The table is looked up by the
# AC rpm (24 V basis), so it stays right when the sprocket is changed in the setup (44T-72T).
# While the KERS button is pressed (ERS = "12 A on climbs") in gear with gas, below the rpm where the
# extra torque ends, the boost table is used until the energy per lap of ers.ini is used up. The energy
# used on the lap comes from AC itself (acsys.CS.ERSCurrentKJ) when this AC has it; else it is counted
# here (the same limit as AC; checked only by the model).
# Battery current is integrated into mAh like the team's power meter (24 V basis: counts twice
# while on 48 V). A frame longer than MAX_DT (after a pause) is not counted in the mAh, the ERS energy
# or the time. A restarted session (lap count going down, or the lap time going back on the same lap
# while the car stands still or is in the pit box) resets the mAh and starts a new log file (not when
# nothing has been used yet). Crossing the goal line (the lap time goes back to 0 while driving: on the
# out lap from the start of the Lua app ene1_start the lap count stays 0) is not a restart.
#
# Written for the Python 3.3 inside AC: no f-strings. Labels are ASCII (AC fonts lack Japanese).

import ac
import acsys
import json
import os
import time

CAR_ID = 'ene1_kv40'
LOG_HZ = 10.0
MAX_DT = 0.5          # s: a longer frame is a pause (or a load) and is not counted
STOP_KMH = 2.0        # km/h: slower = standing still (a restart puts the car back standing still)
APP_DIR = os.path.dirname(os.path.abspath(__file__))
LOG_DIR = os.path.join(APP_DIR, 'logs')
COLUMNS = ['time_s', 'lap', 'lap_time_s', 'spline', 'speed_kmh', 'gear', 'pack', 'field_step',
           'gas', 'brake', 'rpm', 'battery_a', 'motor_a', 'mah_24v', 'ers', 'x', 'y', 'z']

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
last_lap = None
last_lap_ms = None
ers_j = 0.0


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
    with open(p, 'r', encoding='utf-8') as f:
        t = json.load(f)
    if 'rpms' not in t:
        return None          # an old table (looked up by speed): run the installer again
    return t


def _interp_row(arr, i0, i1, wi, j0, j1, wj):
    a = arr[i0][j0] * (1 - wj) + arr[i0][j1] * wj
    b = arr[i1][j0] * (1 - wj) + arr[i1][j1] * wj
    return a * (1 - wi) + b * wi


def lookup(gear, rpm, gas, boost=False):
    """(pack, step, battery A, motor A) for AC gear (1 = 24 V, 2 = 48 V) at the AC rpm and gas 0-1.
    step -1 = no drive (gas 0 or AC's coast drag is larger than the torque)"""
    if not table or gear < 1 or gear > len(table['gears']):
        return ('-', -1, 0.0, 0.0)
    g = table['gears'][gear - 1]
    t = g['boost'] if boost and 'boost' in g else g
    rpms = table['rpms']
    x = (min(max(rpm, rpms[0]), rpms[-1]) - rpms[0]) / float(rpms[1] - rpms[0])
    i0 = min(int(x), len(rpms) - 1)
    i1 = min(i0 + 1, len(rpms) - 1)
    wi = x - i0
    gs = table['gas']
    y = min(max(gas, 0.0), 1.0) * (len(gs) - 1)
    j0 = min(int(y), len(gs) - 1)
    j1 = min(j0 + 1, len(gs) - 1)
    wj = y - j0
    ib = _interp_row(t['batteryA'], i0, i1, wi, j0, j1, wj)
    im = _interp_row(t['motorA'], i0, i1, wi, j0, j1, wj)
    if ib <= 1e-6:
        return (g['pack'], -1, 0.0, 0.0)
    # the step of the nearest row and column that drives (never the gas-0 column: the current is
    # above 0 here, so the motor drives)
    j = max(1, j0 if wj < 0.5 else j1)
    for i in ((i0, i1) if wi < 0.5 else (i1, i0)):
        for s in t['steps'][i][j:]:
            if s >= 0:
                return (g['pack'], s, ib, im)
    return (g['pack'], 0, ib, im)


def ers_torque(rpm):
    if not table or 'ersTorque' not in table:
        return 0.0
    rpms = table['rpms']
    x = (min(max(rpm, rpms[0]), rpms[-1]) - rpms[0]) / float(rpms[1] - rpms[0])
    i0 = min(int(x), len(rpms) - 1)
    i1 = min(i0 + 1, len(rpms) - 1)
    w = x - i0
    return table['ersTorque'][i0] * (1 - w) + table['ersTorque'][i1] * w


def car_state(name, default=0.0):
    """getCarState for names that some AC versions lack (KersInput)"""
    try:
        return ac.getCarState(0, getattr(acsys.CS, name))
    except Exception:
        return default


def ac_ers_used_j():
    """the ERS energy AC itself has used on this lap (J, from acsys.CS.ERSCurrentKJ), or None when this
    AC does not have it (then the app counts it)"""
    try:
        x = float(ac.getCarState(0, acsys.CS.ERSCurrentKJ))
    except Exception:
        return None
    if x != x or x < 0:                  # NaN or not a count
        return None
    return x * 1000.0


def in_pit_box():
    """True in the pit box (ac.isCarInPit). False when this AC does not have it"""
    try:
        return bool(ac.isCarInPit(0))
    except Exception:
        return False


def frame_dt(deltaT):
    """the time of this frame to count (s): 0 for a frame that is not normal (0 or less, or longer than
    MAX_DT: the first frame after a pause, when the car did not drive)"""
    try:
        dt = float(deltaT)
    except Exception:
        return 0.0
    if not (0.0 < dt <= MAX_DT):        # also NaN
        return 0.0
    return dt


def is_restart(lap, lap_ms, kmh):
    """a restarted session (or back to the pits) since the last frame. The lap time going back to 0 while
    the car drives is the goal line (on the out lap the lap count stays 0 there), not a restart"""
    if last_lap is None:
        return False
    if lap < last_lap:
        return True
    if lap == last_lap and lap_ms + 500 < last_lap_ms:
        return kmh < STOP_KMH or in_pit_box()
    return False


def add_label(name, x, y, size):
    l = ac.addLabel(app, '')
    ac.setPosition(l, x, y)
    ac.setFontSize(l, size)
    labels[name] = l
    return l


def open_log():
    global log_file, log_path, rows_since_flush
    try:
        if not os.path.isdir(LOG_DIR):
            os.makedirs(LOG_DIR)
        stem = os.path.join(LOG_DIR, time.strftime('ene1_%Y%m%d_%H%M%S'))
        log_path = stem + '.csv'
        n = 2
        while os.path.exists(log_path):          # never overwrite an earlier log
            log_path = '%s_%d.csv' % (stem, n)
            n += 1
        log_file = open(log_path, 'w', encoding='utf-8')
        log_file.write(','.join(COLUMNS) + '\n')
        rows_since_flush = 0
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


def reset_session():
    """A new session (restart): start the mAh, the time and the log again"""
    global mah, t_total, t_log, ers_j
    mah = 0.0
    t_total = 0.0
    t_log = 0.0
    ers_j = 0.0
    if logging_on and is_ours:
        close_log()
        open_log()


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
        ac.setText(labels['info'], 'ene1_field_table.json not found (install again)')
    if is_ours and logging_on:
        open_log()
    update_button()
    return 'ene1_kv40'


def acUpdate(deltaT):
    global t_total, t_log, mah, rows_since_flush, last_lap, last_lap_ms, ers_j
    if not is_ours:
        return
    lap = ac.getCarState(0, acsys.CS.LapCount)
    lap_ms = ac.getCarState(0, acsys.CS.LapTime)
    kmh = ac.getCarState(0, acsys.CS.SpeedKMH)
    if is_restart(lap, lap_ms, kmh) and mah > 0:          # nothing used yet: nothing to start again
        reset_session()
    if last_lap is not None and lap != last_lap:
        ers_j = 0.0                                       # AC gives the ERS energy again on each lap
    last_lap, last_lap_ms = lap, lap_ms

    dt = frame_dt(deltaT)
    t_total += dt
    gear = ac.getCarState(0, acsys.CS.Gear) - 1          # AC: 0 = R, 1 = N, 2 = 1st
    gas = ac.getCarState(0, acsys.CS.Gas)
    rpm = ac.getCarState(0, acsys.CS.RPM)
    kers = car_state('KersInput', 0.0) > 0.5
    ac_used = ac_ers_used_j()
    if ac_used is not None:
        ers_j = ac_used                                   # AC counts the ERS energy itself: use its count
    limit_j = table.get('ersKjPerLap', 0) * 1000.0 if table else 0.0
    # the boost only where AC adds torque: in gear, with gas, below the rpm where the extra torque ends
    boost = bool(kers and gear >= 1 and gas > 0 and ers_torque(rpm) > 0 and ers_j < limit_j)
    pack, step, ib, im = lookup(gear, rpm, gas, boost)
    if boost and step >= 0 and ac_used is None:
        ers_j += ers_torque(rpm) * gas * rpm * 0.10471976 * dt
    # mAh on the 24 V basis (like the power meter): 48 V pack current counts twice
    if pack == '48V':
        mah += ib * 2 * dt / 3.6
    elif pack == '24V':
        mah += ib * dt / 3.6

    if gear < 1:
        ac.setText(labels['pack'], 'N' if gear == 0 else 'R')
    else:
        ac.setText(labels['pack'], 'gear %d  %s%s' % (gear, pack, '  ERS' if boost else ''))
    ac.setText(labels['step'], 'FIELD %d' % step if step >= 0 else 'FIELD -')
    ac.setText(labels['amps'], 'bat %.1f A   motor %.1f A' % (ib, im))
    ac.setText(labels['mah'], '%.0f mAh (24V basis)' % mah)
    # track position 0-1 (for the goal line of the Lua app ene1_start: -GoalLine / --goal-line)
    spline = ac.getCarState(0, acsys.CS.NormalizedSplinePosition)
    ac.setText(labels['spline'], 'track pos %.5f' % spline)
    if log_file:
        ac.setText(labels['info'], os.path.basename(log_path))

    if not log_file:
        return
    period = 1.0 / LOG_HZ
    t_log += dt
    if t_log < period:
        return
    t_log = min(t_log - period, period)                  # keep the rest (no drift); skip rows after a long pause
    pos = ac.getCarState(0, acsys.CS.WorldPosition)
    row = [
        '%.2f' % t_total, '%d' % lap, '%.3f' % (lap_ms / 1000.0),
        '%.5f' % spline, '%.2f' % kmh, '%d' % gear, pack, '%d' % step,
        '%.3f' % gas, '%.3f' % ac.getCarState(0, acsys.CS.Brake), '%.0f' % rpm,
        '%.2f' % ib, '%.2f' % im, '%.1f' % mah, '1' if boost else '0',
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
