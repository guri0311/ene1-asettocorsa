@echo off
rem Ene-1 KV-40 for Assetto Corsa - install on Windows (Python is not needed).
rem Double-click this file. It finds Assetto Corsa, asks which car to borrow the sound, collider
rem and driver from (the 3D model is model\ene1_kv40.kn5, made from the team's cowl), and copies
rem the Ene-1 car into assettocorsa\content\cars\ene1_kv40.
rem It also installs the field step display app (apps\python\ene1_kv40) and the CSP Lua app that
rem moves the car onto the goal line (apps\lua\ene1_start).
rem If the Suzuka track mod rt_suzuka is installed, it also adds the layout suzukagp_ene1
rem ("Japan GP (Ene-1 back straight)"): the back straight follows the height chart of the race rules.
rem It is made on this PC from your own rt_suzuka and track_patch\rt_suzuka_suzukagp_ene1.bin
rem (only how far to move each point); the original track files are not changed.
rem Options (from a command prompt):
rem   -Donor abarth500    car to borrow the sound, collider and driver from (asked if not given)
rem   -DonorModel         use the 3D model of the donor car instead of model\ene1_kv40.kn5
rem   -SoundDonor <car>   borrow only the sound from another car
rem   -AC "<folder>"      the assettocorsa folder (found from Steam if not given)
rem   -GoalLine 0.0525    goal line as track progress 0-1 for the Lua app (rt_suzuka suzukagp: built in)
rem   -Track rt_suzuka    track for -GoalLine; also undoes the track changes of older versions
rem   -NoTrack            do nothing about the track (no suzukagp_ene1 layout either)
rem   -SkinFromDonor  -NoSound  -ListDonors  -Remove  -DryRun
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install_car.ps1" %*
set RESULT=%ERRORLEVEL%
if "%~1"=="" (
  echo.
  pause
)
exit /b %RESULT%
