@echo off
rem Nightly price refresh (Task Scheduler runs this at 22:30): regenerates app\data from cijene.dev.
rem Safe to run by hand too. Output goes to logs\cijene.log (the newest 2000 lines are kept).
cd /d "%~dp0.."
if not exist logs mkdir logs
echo ==== %date% %time% >> logs\cijene.log
"C:\Users\user\AppData\Local\Programs\Python\Python312\python.exe" -X utf8 tools\build_prices.py >> logs\cijene.log 2>&1
powershell -NoProfile -Command "Get-Content logs\cijene.log -Tail 2000 | Set-Content logs\cijene.tmp" && move /y logs\cijene.tmp logs\cijene.log > nul
