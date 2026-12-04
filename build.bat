@echo off
echo Installing requirements...
pip install PyQt5 pyinstaller
echo Building ButterflyDesk.exe ...
pyinstaller --noconsole --onefile --name ButterflyDesk butterfly_desk.py
if not exist dist\butterflies mkdir dist\butterflies
echo Drop butterfly PNGs here (optional) > dist\butterflies\README.txt
echo.
echo Done! Your exe: dist\ButterflyDesk.exe
echo Tip: run it, then right-click the butterfly tray icon - Import butterfly images...
pause
