-- Ene-1 KV-40: start on the goal line (CSP の Lua アプリ)
--
-- tools/install_car.py / install_car.ps1 が assettocorsa\apps\lua\ene1_start に入れる。
-- (コースのスクリプトでは CSP が車を動かす命令 (physics) を使わせてくれなかったので、アプリで動かす。2026-12-03)
-- 自分の車が Ene-1 KV-40 (ene1_kv40) のときだけ、次のときに車をゴールラインのすぐ手前に移す:
--   - セッションが始まったとき・やり直したとき
--   - ピットのボックスに戻ったとき (Esc → ピットに戻る)
-- メニュー (ピットのセットアップの画面など) や一時停止の間は待ち、閉じてから移す。動いている車は移さない。
-- ウィンドウ (Ene-1 Start) の「Move to goal line」ボタンでも移せる。
--
-- ゴールラインの位置はコース上の位置 0〜1 (Python アプリ ene1_kv40 の track pos で読む)。決め方 (上が先):
--   1. 入れるスクリプトの -GoalLine / --goal-line (このフォルダの goal_line.ini。入れ直して値が変わったら、それを使う)
--   2. ウィンドウのボタンで変えた値 (コースとレイアウトごとに覚える)
--   3. 決まった値 (BUILTIN。rt_suzuka の suzukagp は 0.0525: 鈴鹿シミュの距離 0 = コントロールライン)
--   -GoalLine なしで入れ直して goal_line.ini がなくなったら、前に入れるスクリプトが書いた値は忘れて 3 に戻す
--   (ウィンドウで変えていれば、変えた値のまま)。
--   どれもないコースでは、車を移さない (ウィンドウの「Use car pos」で、いまの位置をゴールラインにできる)。
-- 車の中心をラインの BACK_M [m] 手前に置く (全長 2.68m の半分 + 0.2m)。
-- ログは CSP のログ (Documents\Assetto Corsa\logs\custom_shaders_patch.log) に「ene1_start:」で出る。
-- 画面の字は英語だけ (AC・CSP の字には日本語がない)。

local CAR_ID = 'ene1_kv40'
local BACK_M = 1.54
local STEP = 0.00005
local WAIT_S = 0.5            -- 移すまで待つ時間 (物理が動き出すのを待つ)
-- 決まった値。キーは小文字の「コース/レイアウト」(レイアウトが空のときは「コース」だけ)。
-- rt_suzuka の suzukagp は 0.0525。鈴鹿シミュ (大会資料の標高図) の距離 0 = コントロールラインの位置で、AI のラインの
-- 標高を大会資料の図に重ねて決めた (2026-12-04)。AC のコースの計測ライン (0.00065。2026-12-03 にチームが測った) は、
-- そこから約 300m 手前のスタートライン側にある。レイアウトが空のとき (CSP の版によって ac.getTrackLayout がない) も
-- 同じ値にする。suzukagp_ene1 (バックストレートの勾配を大会資料の標高図に合わせたレイアウト。AI のラインの長さは
-- suzukagp と同じ) も同じ値。rt_suzuka のほかのレイアウトには使わない。Python アプリ (ene1_kv40) も同じ値を持っている
local BUILTIN = { ['rt_suzuka/suzukagp'] = 0.0525, ['rt_suzuka/suzukagp_ene1'] = 0.0525, ['rt_suzuka'] = 0.0525 }

local M = {}                  -- テスト (tools/test_lua_app.py) から中を見るための入れ物

local isOurs = nil
local trackId, layoutId, trackKey = nil, nil, nil
local store = nil             -- ac.storage (コースとレイアウトごと。最初の update で作る)
local installed = nil         -- goal_line.ini の値 (なければ nil)
local waitS = WAIT_S
local wasInPit = false
local lastLaps = nil
local lastMsg = ''
local lastErr = nil
local coolS = 0
local goal, goalSrc = nil, 'not set'

local function say(msg)
  lastMsg = msg
  ac.log('ene1_start: ' .. msg)
end

-- CSP の版によってない値を読んでも止まらないように (ない値を読むとエラーになる)
local function field(obj, name)
  local ok, v = pcall(function() return obj[name] end)
  if ok then return v end
  return nil
end

local function callOr(fn, fallback)
  local ok, v = pcall(fn)
  if ok and v ~= nil then return v end
  return fallback
end

local function keyOf(s)
  return (tostring(s or ''):gsub('[^%w_]', '_'))
end

local function appDir()
  if __dirname then return __dirname end
  return callOr(function() return ac.getFolder(ac.FolderID.ACApps) .. '/lua/ene1_start' end, 'apps/lua/ene1_start')
end

local function readFile(path)
  if io.load then
    local ok, text = pcall(io.load, path)
    if ok and text then return text end
  end
  local ok, f = pcall(io.open, path, 'rb')
  if not ok or not f then return nil end
  local text = f:read('*a')
  f:close()
  return text
end

-- goal_line.ini (入れるスクリプトが書く):
--   [rt_suzuka]
--   LINE_PROGRESS=0.0525
-- [コース] か [コース/レイアウト] の LINE_PROGRESS (0 以上 1 より小さい数)。なければ nil
function M.parseGoalIni(text, track, layout)
  if not text then return nil end
  local found, foundLayout = nil, nil
  local section = nil
  for line in (text .. '\n'):gmatch('([^\n]*)\n') do
    line = line:gsub('\r$', ''):gsub('^%s+', ''):gsub('%s+$', '')
    local sec = line:match('^%[(.-)%]$')
    if sec then
      section = sec:lower()
    elseif section and line:sub(1, 1) ~= ';' then
      local k, v = line:match('^([%w_]+)%s*=%s*(.-)$')
      local x = k and k:upper() == 'LINE_PROGRESS' and tonumber(v)
      if x and x >= 0 and x < 1 then
        if section == track:lower() then found = x end
        if layout ~= '' and section == (track .. '/' .. layout):lower() then foundLayout = x end
      end
    end
  end
  return foundLayout or found
end

-- このコースとレイアウトの決まった値 (なければ nil)。大文字と小文字は区別しない
function M.builtinFor(track, layout)
  local key = tostring(track or ''):lower()
  if layout and layout ~= '' then key = key .. '/' .. tostring(layout):lower() end
  return BUILTIN[key]
end

-- ゴールラインの位置と、どこから決めたかと、覚えた値をどうするか:
--   'adopt' = 入れるスクリプトの値を覚える、'forget' = 前に入れるスクリプトが書いた値を忘れる、nil = そのまま
-- inst: goal_line.ini の値 (なければ nil)、saved: 覚えた値 (なければ -1)、
-- seen: 前に覚えた goal_line.ini の値 (なければ -1)、builtin: 決まった値 (なければ nil)
function M.resolve(inst, saved, seen, builtin)
  if inst and math.abs(inst - seen) > 1e-9 then
    return inst, 'installer', 'adopt'       -- 入れ直して値が変わった: それを使って覚える
  end
  if not inst and seen >= 0 and math.abs(saved - seen) < 1e-9 then
    -- -GoalLine なしで入れ直した (goal_line.ini がない) のに、前に入れるスクリプトが書いた値のまま
    -- (ウィンドウで変えていない): 忘れて、決まった値に戻す
    if builtin then return builtin, 'built-in', 'forget' end
    return nil, 'not set', 'forget'
  end
  if saved >= 0 then
    if inst and math.abs(saved - inst) < 1e-9 then return saved, 'installer', nil end
    return saved, 'saved', nil
  end
  if inst then return inst, 'installer', nil end
  if builtin then return builtin, 'built-in', nil end
  return nil, 'not set', nil
end

local function refreshGoal()
  local saved = store['lp_' .. trackKey]
  local seen = store['inst_' .. trackKey]
  local g, src, action = M.resolve(installed, saved, seen, M.builtinFor(trackId, layoutId))
  if action == 'adopt' then
    store['lp_' .. trackKey] = g
    store['inst_' .. trackKey] = g
  elseif action == 'forget' then
    store['lp_' .. trackKey] = -1
    store['inst_' .. trackKey] = -1
  end
  goal, goalSrc = g, src
end

local function setSaved(x)
  if x ~= nil then x = x % 1 end
  store['lp_' .. trackKey] = x == nil and -1 or x
  refreshGoal()
end

local function init()
  trackId = callOr(ac.getTrackID, 'unknown')
  layoutId = callOr(ac.getTrackLayout, '')
  trackKey = keyOf(trackId .. (layoutId ~= '' and ('__' .. layoutId) or ''))
  store = ac.storage({ ['lp_' .. trackKey] = -1, ['inst_' .. trackKey] = -1 })
  installed = M.parseGoalIni(readFile(appDir() .. '/goal_line.ini'), trackId, layoutId)
  refreshGoal()
  local id = ac.getCarID(0)
  isOurs = id == CAR_ID
  say(string.format('started. car = %s%s, track = %s%s, goal line = %s (%s)', tostring(id),
    isOurs and '' or ' (not Ene-1: nothing to do)', trackId, layoutId ~= '' and (' / ' .. layoutId) or '',
    goal and string.format('%.5f', goal) or '-', goalSrc))
end

local function placeOnLine()
  if goal == nil then
    say('No goal line for this track. Stop on the line and press "Use car pos".')
    return
  end
  if not ac.hasTrackSpline() then
    say('No AI line (fast_lane) on this track: cannot move the car.')
    return
  end
  local g = goal
  local d = 0.0005
  local ahead = ac.trackProgressToWorldCoordinate((g + d) % 1)
  local behind = ac.trackProgressToWorldCoordinate((g - d) % 1)
  local length = ahead:distance(behind) / (2 * d)   -- コース 1 周の長さ [m] (このあたりの AI のラインから)
  if not (length >= 1) then                        -- 0 や NaN: 0 で割らない (NaN の位置に移さない)
    say('The AI line (fast_lane) is broken near the goal line: cannot move the car.')
    return
  end
  -- (ahead - behind) で渡すと車が後ろ向きになった (2026-12-03 にチームが確かめた) ので逆にする
  local dir = (behind - ahead):normalize()
  local pos = ac.trackProgressToWorldCoordinate((g - BACK_M / length) % 1)
  physics.setCarPosition(0, pos, dir)
  say(string.format('Moved %.2f m before the goal line (%.5f).', BACK_M, g))
end

local function safe(fn)
  local ok, err = pcall(fn)
  if not ok then
    local msg = tostring(err)
    if msg ~= lastErr then say('error: ' .. msg) end   -- 同じエラーは 1 回だけ書く
    lastErr = msg
  end
  return ok
end

local function blocked(sim)
  return field(sim, 'isPaused') == true or field(sim, 'isInMainMenu') == true
end

local function requestMove()
  waitS = WAIT_S
end

local function step(dt)
  if isOurs == nil then init() end
  if not isOurs then return end
  local sim = ac.getSim()
  if field(sim, 'isReplayActive') == true then return end
  local car = ac.getCar(0)
  local inPit = field(car, 'isInPit') == true
  local laps = field(car, 'lapCount') or 0
  if lastLaps == nil then lastLaps = laps end
  if (inPit and not wasInPit) or laps < lastLaps then requestMove() end
  wasInPit = inPit
  lastLaps = laps
  if waitS == nil then return end
  if blocked(sim) then
    waitS = WAIT_S            -- メニューや一時停止の間は待つ (閉じてから WAIT_S 秒後に移す)
    return
  end
  waitS = waitS - dt
  if waitS > 0 then return end
  waitS = nil
  local kmh = field(car, 'speedKmh') or 0
  if kmh > 3 then
    say(string.format('Not moved: the car is moving (%.0f km/h).', kmh))
    return
  end
  safe(placeOnLine)           -- エラーでも止めない (次にピットに戻ったときにもう一度試す)
end

if ac.onSessionStart then
  pcall(ac.onSessionStart, function() requestMove() end)
end

function script.update(dt)
  if coolS > 0 then
    coolS = coolS - dt
    return
  end
  if not safe(function() step(dt) end) then coolS = 2 end   -- 思わぬエラー: 2 秒待ってもう一度
end

function windowMain(dt)
  if isOurs == nil or store == nil then
    ui.text('Waiting for the session...')
    return
  end
  ui.text('Track: ' .. tostring(trackId) .. (layoutId ~= '' and (' / ' .. layoutId) or ''))
  ui.text('Goal line: ' .. (goal and string.format('%.5f', goal) or '-') .. ' (' .. goalSrc .. ')')
  -- ボタンは 2 行に分ける (1 行に 4 つだと、ウィンドウからはみ出した)
  if ui.button(string.format('-%.5f', STEP)) then setSaved((goal or 0) - STEP) end
  ui.sameLine()
  if ui.button(string.format('+%.5f', STEP)) then setSaved((goal or 0) + STEP) end
  ui.sameLine()
  if ui.button('Default') then setSaved(nil) end
  if ui.button('Use car pos') then
    local p = field(ac.getCar(0), 'splinePosition')
    if p then
      setSaved(p)
      say(string.format('Goal line set to the car position %.5f.', p))
    end
  end
  ui.sameLine()
  if ui.button('Move to goal line') then
    if not isOurs then
      say('Not Ene-1 KV-40: nothing to do.')
    else
      safe(placeOnLine)
    end
  end
  ui.textWrapped(lastMsg)
end

-- テスト (tools/test_lua_app.py) のときだけ、中の関数を渡す
if rawget(_G, 'ENE1_START_TEST') then ENE1_START_TEST.M = M end
