@echo off
cd /d "%~dp0"
echo Checking for updates...
curl -fsSL -o tempo.new https://raw.githubusercontent.com/TempoOwner/Tempo/main/tempo.py
if exist tempo.new move /y tempo.new tempo.py >nul
if not exist tempo.py goto fail
py -m pip install --quiet customtkinter pynput mss pillow winocr pywin32
if errorlevel 1 goto fail
py tempo.py
if errorlevel 1 goto fail
exit /b
:fail
echo.
echo Something went wrong. Copy the text above and send it back.
pause
