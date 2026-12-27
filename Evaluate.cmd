@echo off
setlocal
cd /d "%~dp0"
echo Run 40 live Gemini tasks using the key in .env. API charges may apply.
echo This uses evaluation.db and updates the README results section.
choice /C YN /M "Start evaluation"
if errorlevel 2 exit /b 0
set "TWIGGY_EVAL_PACING=1"
set "DATABASE_URL=sqlite:///./evaluation.db"
python run.py --setup
if errorlevel 1 goto failed
".venv\Scripts\python.exe" evaluations\run_evals.py --limit 40 --delay 8
if errorlevel 1 goto failed
echo Review README.md and evaluations\results\latest_eval.md for failures.
pause
exit /b 0
:failed
echo Evaluation stopped. Check your local .env and terminal output.
pause
exit /b 1
