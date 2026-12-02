-- Ene-1 KV-40: スタートをゴールラインの上からにする (CSP のコースのスクリプト)
--
-- tools/install_car.py / install_car.ps1 が、鈴鹿のコース (既定は rt_suzuka) の extension\ に入れる。
-- 大会の計測は「ゴールラインからゴールラインまで」で、止まった状態から走り出すので、
-- 自分の車が Ene-1 KV-40 (ene1_kv40) のときだけ、次のときに車をゴールラインのすぐ手前に移す:
--   - セッションが始まったとき (ピットからでもグリッドからでも)
--   - ピットのボックスに戻ったとき (Esc → ピットに戻る、セッションのやり直し)
-- ほかの車のときは何もしない。
--
-- ゴールラインの位置は、AI のライン (fast_lane) の 0 の所とする (ふつうはスタート・ゴールラインと同じ)。
-- 車の中心をラインの backM [m] 手前に置く (全長 2.68m の半分 + 0.2m。前の端がラインの 0.2m 手前)。
-- 走り出してすぐラインを越えるので、そこから AC の 1 周の計測が始まる。
-- physics.setCarPosition はコースが許可したときだけ使える (surfaces.ini の [_SCRIPTING_PHYSICS] ALLOW_TRACK_SCRIPTS=1)。

local CAR_ID = 'ene1_kv40'
local cfg = ac.configValues({ backM = 1.54 })

local isOurs = ac.getCarID(0) == CAR_ID
local waitS = 0.5          -- セッションが始まってから移すまで (物理が動き出すのを待つ)
local wasInPit = false
local lastLaps = 0

local function placeOnLine()
  if not ac.hasTrackSpline() then
    ac.log('ene1_start_on_line: AI のライン (fast_lane) がないので移せません')
    return
  end
  local p0 = ac.trackProgressToWorldCoordinate(0)
  local step = 0.0005
  local ahead = ac.trackProgressToWorldCoordinate(step)
  local behind = ac.trackProgressToWorldCoordinate(1 - step)
  local length = ahead:distance(behind) / (2 * step)       -- 1 周の長さ [m] (おおよそ)
  local dir = (ahead - behind):normalize()
  local pos = ac.trackProgressToWorldCoordinate((1 - cfg.backM / length) % 1)
  physics.setCarPosition(0, pos, dir)
  ac.log(string.format('ene1_start_on_line: ゴールラインの %.2fm 手前に移しました (1 周 %.0fm)', cfg.backM, length))
end

function script.update(dt)
  if not isOurs or sim.isReplayActive then return end
  local inPit = car.isInPit
  -- ピットのボックスに戻った、または周回の数が減った (セッションのやり直し) ら、もう一度移す
  if (inPit and not wasInPit) or car.lapCount < lastLaps then
    waitS = 0.5
  end
  wasInPit = inPit
  lastLaps = car.lapCount
  if waitS ~= nil then
    waitS = waitS - dt
    if waitS <= 0 then
      waitS = nil
      placeOnLine()
    end
  end
end
