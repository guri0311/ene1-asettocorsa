@echo off
rem Ene-1 KV-40 for Assetto Corsa - install on Windows (Python is not needed).
rem Double-click this file. It finds Assetto Corsa and copies the Ene-1 car into
rem assettocorsa\content\cars\ene1_kv40. If the folder "model" next to this file has the team
rem 3D model (ene1_kv40.kn5 and collider.kn5), it is used and the sound is borrowed from
rem abarth500. Otherwise it asks which car to borrow the 3D model and sound from.
rem Options (from a command prompt): -Donor abarth500  -SoundDonor <car>  -AC "<folder>"
rem                                  -Model "<folder>"  -NoModel  -ListDonors  -Remove  -DryRun
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install_car.ps1" %*
set RESULT=%ERRORLEVEL%
if "%~1"=="" (
  echo.
  pause
)
exit /b %RESULT%
