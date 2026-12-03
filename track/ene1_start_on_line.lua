-- Ene-1 KV-40: スタートをゴールラインの上からにする (CSP のコースのスクリプト)
--
-- tools/install_car.py / install_car.ps1 が、鈴鹿のコース (既定は rt_suzuka) の extension\ に入れる。
-- 大会の計測は「ゴールラインからゴールラインまで」で、止まった状態から走り出すので、
-- 自分の車が Ene-1 KV-40 (ene1_kv40) のときだけ、次のときに車をゴールラインのすぐ手前に移す:
--   - セッションが始まったとき (ピットからでもグリッドからでも)
--   - ピットのボックスに戻ったとき (Esc → ピットに戻る、セッションのやり直し)
-- ほかの車のときは何もしない。
--
-- ゴールラインの位置は、ext_config.ini の lineProgress (コース上の位置 0〜1。アプリ ene1_kv40 の track pos で読む)。
-- 書いていなければ AI のライン (fast_lane) の 0 (この鈴鹿のコース MOD ではスタートライン)。
-- (周回が増えた所を覚える形も試したが、このコースでは AC が周回を数える線もスタートラインだったのでやめた)
-- 動いたこと・移したこと・エラーは CSP のログ (Documents\Assetto Corsa\logs\custom_shaders_patch.log) に
-- 「ene1_start_on_line:」で出る。
-- 車の中心をラインの backM [m] 手前に置く (全長 2.68m の半分 + 0.2m。前の端がラインの 0.2m 手前)。
-- 走り出してすぐラインを越えるので、そこから AC の 1 周の計測が始まる。
-- physics.setCarPosition はコースが許可したときだけ使える (surfaces.ini の [_SCRIPTING_PHYSICS] ALLOW_TRACK_SCRIPTS=1)。

local CAR_ID = 'ene1_kv40'
local cfg = ac.configValues({ backM = 1.54, lineProgress = -1 })

local function goalProgress()
  if cfg.lineProgress >= 0 then return cfg.lineProgress end
  return 0
end

local isOurs = nil        -- 自分の車が Ene-1 か (最初の update で調べる。読み込みのときは車がまだないことがある)
local waitS = 0.5          -- セッションが始まってから移すまで (物理が動き出すのを待つ)
local wasInPit = false
local lastLaps = nil      -- 前のフレームの周回の数 (最初の update で入れる)

local function placeOnLine()
  if not ac.hasTrackSpline() then
    ac.log('ene1_start_on_line: AI のライン (fast_lane) がないので移せません')
    return
  end
  local g = goalProgress()
  local step = 0.0005
  local ahead = ac.trackProgressToWorldCoordinate((g + step) % 1)
  local behind = ac.trackProgressToWorldCoordinate((g - step) % 1)
  local length = ahead:distance(behind) / (2 * step)       -- 1 周の長さ [m] (おおよそ)
  local dir = (ahead - behind):normalize()
  local pos = ac.trackProgressToWorldCoordinate((g - cfg.backM / length) % 1)
  physics.setCarPosition(0, pos, dir)
  ac.log(string.format('ene1_start_on_line: 線 (位置 %.5f) の %.2fm 手前に移しました (1 周 %.0fm)', g, cfg.backM, length))
end

local function step(dt)
  if isOurs == nil then
    local id = ac.getCarID(0)
    isOurs = id == CAR_ID
    ac.log('ene1_start_on_line: 動き始めました。車 = ' .. tostring(id) .. (isOurs and ' (移します)' or ' (Ene-1 ではないので何もしない)')
      .. '、ゴールラインの位置 = ' .. string.format('%.5f', goalProgress()))
  end
  if not isOurs or sim.isReplayActive then return end
  local inPit = car.isInPit
  if lastLaps == nil then lastLaps = car.lapCount end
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

local failed = false
function script.update(dt)
  if failed then return end
  local ok, err = pcall(step, dt)
  if not ok then
    failed = true
    ac.log('ene1_start_on_line: エラーで止まりました: ' .. tostring(err))
  end
end
