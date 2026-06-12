@echo off
REM ─── AI Data Cleaning Agent ── setup.bat ─────────────────────────────────────
REM Run once:   setup.bat
REM Then run:   venv\Scripts\activate && python agent.py --demo

echo.
echo ==================================================
echo   AI Data Cleaning Agent -- Setup (Windows)
echo ==================================================

REM 1. Check python
python --version >nul 2>&1
IF ERRORLEVEL 1 (
  echo   ERROR: python not found. Install from https://www.python.org/
  pause & exit /b 1
)

REM 2. Virtual environment
IF NOT EXIST venv (
  echo   Creating virtual environment ...
  python -m venv venv
) ELSE (
  echo   Virtual environment already exists -- skipping.
)

REM 3. Install deps
echo   Installing dependencies ...
if exist venv\Scripts\python.exe (
  set "VENV_PY=venv\Scripts\python.exe"
) else (
  set "VENV_PY=python"
)
echo   Using %VENV_PY% to install requirements
%VENV_PY% -m pip install --disable-pip-version-check -r requirements.txt
IF ERRORLEVEL 1 (
  echo   ERROR: Failed to install Python dependencies. Check the output above.
  pause & exit /b 1
)

REM 4. .env
IF NOT EXIST .env (
  copy .env.example .env >nul
  echo.
  echo   ^!  .env created. Open it and set ANTHROPIC_API_KEY before running.
) ELSE (
  echo   .env already exists -- skipping.
)

REM 5. Directories
IF NOT EXIST data\input   mkdir data\input
IF NOT EXIST data\output  mkdir data\output
IF NOT EXIST data\backup  mkdir data\backup
IF NOT EXIST reports      mkdir reports
IF NOT EXIST logs         mkdir logs

echo.
echo   Setup complete!
echo.
echo   Next steps:
echo   1) Open .env and set ANTHROPIC_API_KEY=sk-ant-...
echo   2) venv\Scripts\activate
echo   3) python agent.py --demo              (run demo)
echo      python agent.py --file myfile.csv   (clean your file)
echo      python agent.py                     (interactive mode)
echo.
pause
