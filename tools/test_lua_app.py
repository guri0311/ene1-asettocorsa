#!/usr/bin/env python3
"""CSP の Lua アプリ (apps/lua/ene1_start) を、作りものの ac・physics・ui で動かして確かめる (CI 用)

  python3 tools/test_lua_app.py

Lua (luajit、lua5.1 など) が要る (Ubuntu なら sudo apt-get install luajit)。AC と CSP は使わない。
AC の中の本当の動き (CSP の版ごとの違い、車が本当に移るか) は、AC で走らせて確かめる。

確かめること:
  - セッションが始まったら、Ene-1 KV-40 のときだけ、ゴールラインの手前に前を向けて移す
  - メニューや一時停止の間は移さず、閉じてから移す。動いている車は移さない
  - ゴールラインの位置: 入れるスクリプトの goal_line.ini > ウィンドウで変えた値 > 決まった値 (rt_suzuka の suzukagp と、
    レイアウトが空のときだけ。大文字と小文字は区別しない)。ほかのコース・レイアウトでは移さない
  - -GoalLine なしで入れ直す (goal_line.ini がなくなる) と、前に入れるスクリプトが書いた値を忘れて決まった値に戻す
    (ウィンドウで変えた値はそのまま)
  - AI のラインがおかしく (コースの長さが 0)、0 で割ってしまう所では移さない
  - ウィンドウのボタンとメッセージが、manifest.ini の SIZE に入る (字の幅からの見積もり)
  - エラーになっても止まらず、次にピットに戻ったときにもう一度試す。同じエラーは 1 回だけログに書く
  - CSP の版によってない値 (isInMainMenu など) があっても止まらない
  - 画面とログの字が ASCII だけ
"""

import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(ROOT, 'apps', 'lua', 'ene1_start', 'ene1_start.lua')

HARNESS = r'''
ENE1_START_TEST = {}
S = { carId = 'ene1_kv40', track = 'rt_suzuka', layout = 'suzukagp', inPit = true, laps = 0, kmh = 0,
      paused = false, menu = false, replay = false, spline = 0.25, hasSpline = true, failMove = false,
      noMenuField = false }
LOGS, MOVES, UI, CALLS = {}, {}, {}, 0
STORE = STORE or {}

local V = {}
V.__index = V
function vec(x, y, z) return setmetatable({ x = x, y = y, z = z }, V) end
V.__sub = function(a, b) return vec(a.x - b.x, a.y - b.y, a.z - b.z) end
function V:distance(o) local d = self - o return math.sqrt(d.x * d.x + d.y * d.y + d.z * d.z) end
function V:normalize() local n = math.sqrt(self.x ^ 2 + self.y ^ 2 + self.z ^ 2) return vec(self.x / n, self.y / n, self.z / n) end

-- CSP の ac.getSim() / ac.getCar() は cdata で、ない値を読むとエラーになる。それをまねる
local function strict(get)
  return setmetatable({}, { __index = function(_, k)
    local v = get(k)
    if v == nil then error("'struct' has no member named '" .. k .. "'") end
    return v
  end })
end
local sim = strict(function(k)
  if k == 'isPaused' then return S.paused end
  if k == 'isInMainMenu' and not S.noMenuField then return S.menu end
  if k == 'isReplayActive' then return S.replay end
end)
local car = strict(function(k)
  if k == 'isInPit' then return S.inPit end
  if k == 'lapCount' then return S.laps end
  if k == 'speedKmh' then return S.kmh end
  if k == 'splinePosition' then return S.spline end
end)

ac = {
  log = function(s) LOGS[#LOGS + 1] = s end,
  getCarID = function() return S.carId end,
  getTrackID = function() return S.track end,
  getTrackLayout = function() return S.layout end,
  storage = function(layout)
    for k, v in pairs(layout) do if STORE[k] == nil then STORE[k] = v end end
    return STORE
  end,
  getSim = function() return sim end,
  getCar = function() return car end,
  hasTrackSpline = function() return S.hasSpline end,
  trackProgressToWorldCoordinate = function(p) return vec(p * 5807, 0, 0) end,
}
physics = { setCarPosition = function(i, pos, dir)
  CALLS = CALLS + 1
  if S.failMove then error('Physics API is not available here') end
  MOVES[#MOVES + 1] = { i = i, pos = pos, dir = dir }
end }
-- ウィンドウの行 (ui.sameLine でつないだものは同じ行)
ROWS, SAME = {}, false
local function item(kind, s)
  if SAME and #ROWS > 0 then
    local r = ROWS[#ROWS]
    r[#r + 1] = { kind = kind, s = tostring(s) }
  else
    ROWS[#ROWS + 1] = { { kind = kind, s = tostring(s) } }
  end
  SAME = false
end
ui = {
  text = function(s) UI[#UI + 1] = s item('text', s) end,
  textWrapped = function(s) UI[#UI + 1] = s item('wrap', s) end,
  sameLine = function() SAME = true end,
  button = function(s) UI[#UI + 1] = s item('button', s) return PRESS == s end,
}
script = {}
__dirname = DIR

dofile(APP)
M = ENE1_START_TEST.M

function frames(n) for _ = 1, n do script.update(0.05) end end
function window() UI = {} ROWS = {} SAME = false windowMain(0.05) PRESS = nil end
-- ウィンドウに入るか (CSP の字を 1 字 7.5px、ボタンの左右の余白 4px ずつ、間 8px、ウィンドウの余白 8px ずつ、
-- 題の帯 22px、字の行 17px、ボタンの行 23px とした見積もり)
function fits()
  local CW, bad, h = 7.5, {}, 22 + 16
  for _, row in ipairs(ROWS) do
    local w, rh = 16, 0
    for i, it in ipairs(row) do
      if i > 1 then w = w + 8 end
      if it.kind == 'button' then
        w = w + #it.s * CW + 8
        rh = math.max(rh, 23)
      elseif it.kind == 'wrap' then
        rh = math.max(rh, 17 * math.max(1, math.ceil(#it.s * CW / (WIN_W - 16))))
      else
        w = w + #it.s * CW
        rh = math.max(rh, 17)
      end
    end
    if w > WIN_W then bad[#bad + 1] = string.format('row %d is %.0f px wide', _, w) end
    h = h + rh
  end
  if h > WIN_H then bad[#bad + 1] = string.format('%.0f px high', h) end
  return #bad == 0, table.concat(bad, ', ')
end
function check(cond, what) print((cond and 'OK ' or 'NG ') .. what) end
function ascii(list) for _, s in ipairs(list) do if tostring(s):find('[\128-\255]') then return false end end return true end
'''

CASES = {
    'start': r'''
frames(5)
check(#MOVES == 0, 'すぐには移さない (0.5 秒待つ)')
frames(10)
check(#MOVES == 1, 'セッションが始まったら 1 回移す')
local m = MOVES[1]
check(m and m.i == 0 and math.abs(m.pos.x - (0.0525 * 5807 - 1.54)) < 0.01, 'rt_suzuka は決まった値 0.0525 の 1.54m 手前')
check(m and m.dir.x < -0.99, '向きは進む向きと逆に渡す (2026-12-03 にチームが確かめた形)')
S.inPit = false frames(40)
check(#MOVES == 1, '走っている間は移さない')
S.inPit = true frames(20)
check(#MOVES == 2, 'ピットに戻ったらもう一度移す')
S.inPit = false S.laps = 2 frames(5) S.laps = 0 frames(20)
check(#MOVES == 3, '周回の数が減った (やり直し) らもう一度移す')
check(ascii(LOGS), 'ログの字が ASCII だけ')
window()
check(ascii(UI) and #UI > 3, 'ウィンドウの字が ASCII だけ')
''',
    'menu': r'''
S.menu = true
frames(100)
check(#MOVES == 0, 'メニューの間は移さない')
S.menu = false S.paused = true frames(50)
check(#MOVES == 0, '一時停止の間は移さない')
S.paused = false frames(5)
check(#MOVES == 0, '閉じてすぐには移さない')
frames(10)
check(#MOVES == 1, 'メニューを閉じてから移す')
''',
    'nofield': r'''
S.noMenuField = true
frames(15)
check(#MOVES == 1, 'isInMainMenu がない CSP でも動く')
''',
    'moving': r'''
S.kmh = 20
frames(15)
check(#MOVES == 0 and LOGS[#LOGS]:find('moving'), '動いている車は移さない')
''',
    'other_car': r'''
S.carId = 'abarth500'
frames(30)
check(#MOVES == 0, 'ほかの車のときは何もしない')
''',
    'other_track': r'''
S.track = 'ks_nordschleife' S.layout = ''
frames(30)
check(#MOVES == 0 and CALLS == 0, 'ゴールラインを決めていないコースでは移さない (0.0525 に移さない)')
S.spline = 0.4321
PRESS = 'Use car pos' window()
check(math.abs(STORE['lp_ks_nordschleife'] - 0.4321) < 1e-9, '「Use car pos」でいまの位置をこのコースのゴールラインにする')
S.inPit = false frames(1) S.inPit = true frames(15)
check(#MOVES == 1 and math.abs(MOVES[1].pos.x - (0.4321 * 5807 - 1.54)) < 0.01, '覚えた位置に移す')
''',
    'error': r'''
S.failMove = true
frames(15)
check(CALLS == 1, '1 回目を試す')
S.inPit = false frames(5) S.inPit = true frames(15)
check(CALLS == 2, 'エラーのあとも止まらず、ピットに戻ったらもう一度試す')
local n = 0
for _, l in ipairs(LOGS) do if l:find('Physics API') then n = n + 1 end end
check(n == 1, '同じエラーはログに 1 回だけ')
S.failMove = false
PRESS = 'Move to goal line' window()
check(#MOVES == 1, 'ボタンでも移せる')
''',
    'installer': r'''
frames(15)
check(#MOVES == 1 and math.abs(MOVES[1].pos.x - (0.12345 * 5807 - 1.54)) < 0.01, '入れるスクリプトの値 (goal_line.ini) を使う')
PRESS = string.format('+%.5f', 0.00005) window()
check(math.abs(STORE['lp_rt_suzuka__suzukagp'] - 0.1235) < 1e-9, 'ウィンドウのボタンで変えた値を、コースとレイアウトごとに覚える')
''',
    'installer_again': r'''
-- 前に入れたときの値 (0.12345) から、ボタンで 0.1235 にしてある。入れ直しても値が同じなら、ボタンの値のまま
frames(15)
check(#MOVES == 1 and math.abs(MOVES[1].pos.x - (0.1235 * 5807 - 1.54)) < 0.01, '入れ直しても値が同じなら、ボタンで変えた値を使う')
''',
    'installer_new': r'''
frames(15)
check(#MOVES == 1 and math.abs(MOVES[1].pos.x - (0.5 * 5807 - 1.54)) < 0.01, '入れ直して値が変わったら、入れるスクリプトの値を使う')
''',
    'installer_removed': r'''
-- 前は --goal-line 0.5 で入れた (覚えた値 0.5 のまま)。--goal-line なしで入れ直すと goal_line.ini がない
frames(15)
check(#MOVES == 1 and math.abs(MOVES[1].pos.x - (0.0525 * 5807 - 1.54)) < 0.01,
  '--goal-line なしで入れ直したら、前に入れるスクリプトが書いた値を忘れて決まった値 (0.0525) に戻す')
check(STORE['lp_rt_suzuka__suzukagp'] == -1 and STORE['inst_rt_suzuka__suzukagp'] == -1, '覚えた値を消す')
window()
check(UI[2]:find('built%-in'), 'ウィンドウに built-in と出す')
''',
    'installer_back': r'''
frames(15)
check(#MOVES == 1 and math.abs(MOVES[1].pos.x - (0.3 * 5807 - 1.54)) < 0.01, 'もう一度 --goal-line 0.3 で入れたら、それを使う')
PRESS = string.format('+%.5f', 0.00005) window()
check(math.abs(STORE['lp_rt_suzuka__suzukagp'] - 0.30005) < 1e-9, 'ウィンドウのボタンで 0.30005 にする')
''',
    'installer_removed_tuned': r'''
-- ウィンドウで変えてから --goal-line なしで入れ直した: 変えた値のまま
frames(15)
check(#MOVES == 1 and math.abs(MOVES[1].pos.x - (0.30005 * 5807 - 1.54)) < 0.01,
  '--goal-line なしで入れ直しても、ウィンドウで変えた値は使い続ける')
window()
check(UI[2]:find('saved'), 'ウィンドウに saved と出す')
''',
    'layouts': r'''
S.layout = 'east'
frames(30)
check(#MOVES == 0 and CALLS == 0, 'rt_suzuka でも suzukagp でないレイアウトでは、決まった値に移さない')
check(M.builtinFor('RT_Suzuka', 'SuzukaGP') == 0.0525, '決まった値: 大文字と小文字は区別しない')
check(M.builtinFor('rt_suzuka', '') == 0.0525 and M.builtinFor('rt_suzuka', nil) == 0.0525,
  '決まった値: レイアウトが空のときは rt_suzuka の値')
check(M.builtinFor('rt_suzuka', 'suzukagp_ene1') == 0.0525, '決まった値: バックストレートを直したレイアウト (suzukagp_ene1) も同じ')
check(M.builtinFor('rt_suzuka', 'east') == nil and M.builtinFor('other', '') == nil, '決まった値: ほかのレイアウト・コースにはない')
''',
    'no_layout_fn': r'''
ac.getTrackLayout = nil
frames(15)
check(#MOVES == 1 and math.abs(MOVES[1].pos.x - (0.0525 * 5807 - 1.54)) < 0.01,
  'ac.getTrackLayout がない CSP (レイアウトが空) でも rt_suzuka は 0.0525 に移す')
''',
    'broken_spline': r'''
ac.trackProgressToWorldCoordinate = function(p) return vec(100, 0, 0) end
frames(15)
check(#MOVES == 0 and CALLS == 0, 'AI のラインの長さが 0 なら、0 で割らずに移さない')
check(LOGS[#LOGS]:find('broken'), 'そのときはログに書く')
local nan = 0 / 0
ac.trackProgressToWorldCoordinate = function(p) return vec(nan, 0, 0) end
PRESS = 'Move to goal line' window()
check(#MOVES == 0 and CALLS == 0, 'AI のラインが NaN でも移さない')
''',
    'layout': r'''
-- いちばん長いメッセージ (ゴールラインのないコースで「Move to goal line」を押したとき) で確かめる
S.track = 'ks_nordschleife' S.layout = 'nordschleife'
frames(15)
PRESS = 'Move to goal line' window()
window()
check(UI[#UI]:find('No goal line'), 'メッセージを出す')
local ok, why = fits()
check(ok, string.format('ウィンドウ (%dx%d) にボタンと字が入る %s', WIN_W, WIN_H, why))
local most = 0
for _, row in ipairs(ROWS) do
  local n = 0
  for _, it in ipairs(row) do if it.kind == 'button' then n = n + 1 end end
  most = math.max(most, n)
end
check(most <= 3, '1 行のボタンは 3 つまで (' .. most .. ')')
''',
    'parse': r'''
local t = '; x\r\n[rt_suzuka]\r\nLINE_PROGRESS=0.00065\r\n[rt_suzuka/east]\r\nLINE_PROGRESS = 0.5\r\n[other]\r\nLINE_PROGRESS=1.5\r\n'
check(M.parseGoalIni(t, 'rt_suzuka', 'suzukagp') == 0.00065, 'goal_line.ini: コースの値 (CRLF でも読める)')
check(M.parseGoalIni(t, 'rt_suzuka', 'east') == 0.5, 'goal_line.ini: レイアウトの値があればそれ')
check(M.parseGoalIni(t, 'other', '') == nil, 'goal_line.ini: 0〜1 の外の値は使わない')
check(M.parseGoalIni(nil, 'rt_suzuka', '') == nil, 'goal_line.ini がなければ nil')
local g, src, act = M.resolve(nil, 0.2, 0.2, nil)
check(g == nil and src == 'not set' and act == 'forget', 'resolve: 決まった値のないコースで goal_line.ini がなくなれば not set に戻す')
g, src, act = M.resolve(nil, 0.2, 0.2, 0.00065)
check(g == 0.00065 and src == 'built-in' and act == 'forget', 'resolve: 決まった値があればそれに戻す')
g, src, act = M.resolve(nil, 0.25, 0.2, 0.00065)
check(g == 0.25 and src == 'saved' and act == nil, 'resolve: ウィンドウで変えた値はそのまま')
g, src, act = M.resolve(nil, -1, -1, nil)
check(g == nil and src == 'not set' and act == nil, 'resolve: 何もなければ not set')
g, src, act = M.resolve(0.4, 0.2, 0.2, nil)
check(g == 0.4 and src == 'installer' and act == 'adopt', 'resolve: 入れ直して値が変わったら覚える')
'''
}


def window_size():
    """manifest.ini の [WINDOW_...] の SIZE (幅, 高さ)"""
    with open(os.path.join(os.path.dirname(APP), 'manifest.ini'), encoding='utf-8') as f:
        for line in f:
            k, _, v = line.partition('=')
            if k.strip().upper() == 'SIZE':
                w, h = (int(x) for x in v.split(','))
                return w, h
    raise SystemExit('NG manifest.ini に SIZE がありません')


def find_lua():
    for name in ('luajit', 'lua5.1', 'lua'):
        p = shutil.which(name)
        if p:
            return p
    return None


def main():
    lua = find_lua()
    if not lua:
        print('NG Lua (luajit / lua5.1 / lua) がありません (Ubuntu なら sudo apt-get install luajit)')
        return 1
    fails = 0
    # 覚えた値を次へ渡す場合 (この順に動かす)
    store_runs = {'installer', 'installer_again', 'installer_new', 'installer_removed', 'installer_back',
                  'installer_removed_tuned'}
    inis = {'installer': '[rt_suzuka]\nLINE_PROGRESS=0.12345\n', 'installer_again': '[rt_suzuka]\nLINE_PROGRESS=0.12345\n',
            'installer_new': '[rt_suzuka]\nLINE_PROGRESS=0.5\n', 'installer_back': '[rt_suzuka]\nLINE_PROGRESS=0.3\n'}
    win_w, win_h = window_size()
    with tempfile.TemporaryDirectory(prefix='ene1_lua_') as tmp:
        store_file = os.path.join(tmp, 'store.lua')
        for name, body in CASES.items():
            print(f'-- {name}')
            app_dir = os.path.join(tmp, name)
            os.makedirs(app_dir)
            if name in inis:
                with open(os.path.join(app_dir, 'goal_line.ini'), 'w', encoding='ascii') as f:
                    f.write(inis[name])
            keep = name in store_runs
            pre = ''
            if keep and os.path.exists(store_file):
                pre = open(store_file, encoding='utf-8').read()
            post = ''
            if keep:
                # 覚えた値 (ac.storage) を次の場合に渡す (AC を立ち上げ直したときと同じ)
                post = ('local f = io.open(%r, "w") f:write("STORE = {") '
                        'for k, v in pairs(STORE) do f:write(string.format("[%%q] = %%.17g, ", k, v)) end '
                        'f:write("}\\n") f:close()\n' % store_file.replace('\\', '/'))
            script = (pre + f'DIR = {app_dir.replace(chr(92), "/")!r}\nAPP = {APP.replace(chr(92), "/")!r}\n'
                      + f'WIN_W, WIN_H = {win_w}, {win_h}\n' + HARNESS + body + post)
            path = os.path.join(tmp, name + '.lua')
            with open(path, 'w', encoding='utf-8') as f:
                f.write(script)
            r = subprocess.run([lua, path], capture_output=True)
            out = (r.stdout + r.stderr).decode('utf-8', errors='replace')
            print(out.rstrip())
            bad = r.returncode != 0 or 'NG ' in out or 'OK ' not in out
            if r.returncode != 0:
                print(f'NG Lua が止まった (終了コード {r.returncode})')
            fails += bad
    print()
    print('ALL PASS' if not fails else f'{fails} FAIL')
    return 1 if fails else 0


if __name__ == '__main__':
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors='replace')
        except (AttributeError, ValueError):
            pass
    sys.exit(main())
