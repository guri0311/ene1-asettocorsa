-- Ene-1 KV-40: start on the goal line (CSP の Lua アプリ)
--
-- tools/install_car.py / install_car.ps1 が assettocorsa\apps\lua\ene1_start に入れる。
-- コースのスクリプトでは CSP が車を動かす命令 (physics) を使わせてくれなかったので、アプリで動かす。
-- 自分の車が Ene-1 KV-40 (ene1_kv40) のときだけ、次のときに車をゴールラインのすぐ手前に移す:
--   - セッションが始まったとき
--   - ピットのボックスに戻ったとき (Esc → ピットに戻る、セッションのやり直し)
-- ウィンドウの「ゴールラインへ」ボタンでも移せる。ゴールラインの位置もウィンドウで変えられる (覚えておく)。
-- ゴールラインの位置はコース上の位置 0〜1 (Python アプリ ene1_kv40 の track pos で読む)。
-- 車の中心をラインの BACK_M [m] 手前に置く (全長 2.68m の半分 + 0.2m)。
-- ログは CSP のログ (Documents\Assetto Corsa\logs\custom_shaders_patch.log) に「ene1_start:」で出る。

local CAR_ID = 'ene1_kv40'
local BACK_M = 1.54
local store = ac.storage({ lineProgress = 0.00065 })

local isOurs = nil
local waitS = 0.5
local wasInPit = false
local lastLaps = nil
local lastMsg = ''

local function say(msg)
  lastMsg = msg
  ac.log('ene1_start: ' .. msg)
end

local function placeOnLine()
  if not ac.hasTrackSpline() then
    say('AI のライン (fast_lane) がないので移せません')
    return
  end
  local g = store.lineProgress
  local d = 0.0005
  local ahead = ac.trackProgressToWorldCoordinate((g + d) % 1)
  local behind = ac.trackProgressToWorldCoordinate((g - d) % 1)
  local length = ahead:distance(behind) / (2 * d)
  -- (ahead - behind) で渡すと車が後ろ向きになった (2026-12-03 にチームが確かめた) ので逆にする
  local dir = (behind - ahead):normalize()
  local pos = ac.trackProgressToWorldCoordinate((g - BACK_M / length) % 1)
  physics.setCarPosition(0, pos, dir)
  say(string.format('線 (位置 %.5f) の %.2fm 手前に移しました', g, BACK_M))
end

local function safe(fn)
  local ok, err = pcall(fn)
  if not ok then say('エラー: ' .. tostring(err)) end
  return ok
end

local failed = false
local function step(dt)
  if isOurs == nil then
    local id = ac.getCarID(0)
    isOurs = id == CAR_ID
    say('動き始めました。車 = ' .. tostring(id) .. (isOurs and ' (移します)' or ' (Ene-1 ではないので何もしない)'))
  end
  if not isOurs or ac.getSim().isReplayActive then return end
  local car = ac.getCar(0)
  if lastLaps == nil then lastLaps = car.lapCount end
  if (car.isInPit and not wasInPit) or car.lapCount < lastLaps then waitS = 0.5 end
  wasInPit = car.isInPit
  lastLaps = car.lapCount
  if waitS ~= nil then
    waitS = waitS - dt
    if waitS <= 0 then
      waitS = nil
      if not safe(placeOnLine) then failed = true end
    end
  end
end

function script.update(dt)
  if failed then return end
  if not safe(function() step(dt) end) then failed = true end
end

function windowMain(dt)
  ui.text(string.format('ゴールラインの位置: %.5f', store.lineProgress))
  if ui.button('-0.00005') then store.lineProgress = (store.lineProgress - 0.00005) % 1 end
  ui.sameLine()
  if ui.button('+0.00005') then store.lineProgress = (store.lineProgress + 0.00005) % 1 end
  ui.sameLine()
  if ui.button('0.00065') then store.lineProgress = 0.00065 end
  if ui.button('ゴールラインへ') then
    failed = false
    safe(placeOnLine)
  end
  ui.textWrapped(lastMsg)
end
