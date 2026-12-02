@echo off
setlocal EnableExtensions
cd /d "%~dp0"
title HumbleNutri - local run

rem Prevent two double-clicked launchers from writing into the same virtual environment.
2>nul mkdir ".hn_setup.lock"
if errorlevel 1 goto :already_installing
set "HN_RETRY=0"

set "HN_PY=%LocalAppData%\Programs\Python\Python311\python.exe"
set "HN_FLAG="
if exist "%HN_PY%" goto :python_ready
set "HN_PY=%ProgramFiles%\Python311\python.exe"
if exist "%HN_PY%" goto :python_ready
py -3.11 -c "import sys" >nul 2>nul
if errorlevel 1 goto :missing_python
set "HN_PY=py"
set "HN_FLAG=-3.11"

:python_ready

:validate_venv
if not exist ".venv_final\Scripts\python.exe" goto :create_venv
".venv_final\Scripts\python.exe" -m pip --version >nul 2>nul
if errorlevel 1 goto :repair_venv
goto :install

:create_venv
echo [1/3] Creating local virtual environment...
"%HN_PY%" %HN_FLAG% -m venv .venv_final
if errorlevel 1 goto :error_with_lock

:install
echo [2/3] Installing verified runtime packages...
".venv_final\Scripts\python.exe" -m ensurepip --upgrade >nul 2>nul
if errorlevel 1 goto :install_failed
".venv_final\Scripts\python.exe" -m pip install --upgrade "pip>=24.2" --disable-pip-version-check
if errorlevel 1 goto :install_failed
".venv_final\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :install_failed
".venv_final\Scripts\python.exe" -m pip check
if errorlevel 1 goto :install_failed
rd ".hn_setup.lock" >nul 2>nul

if exist ".streamlit\secrets.toml" goto :start
echo [INFO] API key file is not included in the submission package.
echo        The verified domestic-food cache remains available offline.
echo        To refresh public data, copy .streamlit\secrets.toml.example to secrets.toml
echo        and enter only keys permitted by the issuing service.

:start
set HN_PORT=8506
netstat -ano | findstr /R /C:":8506 .*LISTENING" >nul
if not errorlevel 1 set HN_PORT=8507
echo [3/3] Starting HumbleNutri at http://localhost:%HN_PORT%
".venv_final\Scripts\python.exe" -m streamlit run Home.py --server.address localhost --server.port %HN_PORT% --browser.gatherUsageStats false
goto :end

:install_failed
if "%HN_RETRY%"=="1" goto :error_with_lock
set "HN_RETRY=1"
echo [INFO] The local environment is incomplete. Rebuilding it once...
goto :repair_venv

:repair_venv
echo [INFO] Repairing the local virtual environment...
if exist ".venv_final" rd /s /q ".venv_final"
goto :create_venv

:already_installing
echo [INFO] Another HumbleNutri setup is already running. Wait for it to finish, then open http://localhost:8506.
goto :end

:error_with_lock
rd ".hn_setup.lock" >nul 2>nul
echo [ERROR] Setup or launch failed. Read the message above and verify Python 3.11 and internet access for pip.
goto :end

:missing_python
rd ".hn_setup.lock" >nul 2>nul
echo [ERROR] Python 3.11 was not found. Install Python 3.11 from python.org, then run this file again.
goto :end

:end
pause
endlocal
