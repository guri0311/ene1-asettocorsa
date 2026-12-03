@echo off
rem Ene-1 KV-40 for Assetto Corsa - install on Windows (Python is not needed).
rem Double-click this file. It finds Assetto Corsa, asks which car to borrow the 3D model and
rem sound from, and copies the Ene-1 car into assettocorsa\content\cars\ene1_kv40.
rem Options (from a command prompt): -Donor abarth500  -SoundDonor <car>  -AC "<folder>"
rem                                  -Track rt_suzuka  -GoalLine 0.98  -NoTrack  -ListDonors  -Remove  -DryRun
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install_car.ps1" %*
set RESULT=%ERRORLEVEL%
if "%~1"=="" (
  echo.
  pause
)
exit /b %RESULT%
