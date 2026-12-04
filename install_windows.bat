@echo off
rem Ene-1 KV-40 for Assetto Corsa - install on Windows (Python is not needed).
rem Double-click this file. It finds Assetto Corsa, asks which car to borrow the sound, collider
rem and driver from (the 3D model is model\ene1_kv40.kn5, made from the team's cowl), and copies
rem the Ene-1 car into assettocorsa\content\cars\ene1_kv40.
rem It also installs the field step display app (apps\python\ene1_kv40) and the CSP Lua app that
rem moves the car onto the goal line (apps\lua\ene1_start).
rem Options (from a command prompt):
rem   -Donor abarth500    car to borrow the sound, collider and driver from (asked if not given)
rem   -DonorModel         use the 3D model of the donor car instead of model\ene1_kv40.kn5
rem   -SoundDonor <car>   borrow only the sound from another car
rem   -AC "<folder>"      the assettocorsa folder (found from Steam if not given)
rem   -GoalLine 0.00065   goal line as track progress 0-1 for the Lua app (rt_suzuka suzukagp: built in)
rem   -Track rt_suzuka    track for -GoalLine; also undoes the track changes of older versions
rem   -NoTrack            do nothing about the track
rem   -SkinFromDonor  -NoSound  -ListDonors  -Remove  -DryRun
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install_car.ps1" %*
set RESULT=%ERRORLEVEL%
if "%~1"=="" (
  echo.
  pause
)
exit /b %RESULT%
