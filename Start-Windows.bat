@echo off
setlocal
title partscribe
rem partscribe launcher for Windows. Double-click this file.
rem The first run installs everything into %LOCALAPPDATA%\partscribe, which
rem takes 5 to 15 minutes. Later runs start in a few seconds.
cd /d "%~dp0"
set "PATH=%USERPROFILE%\.local\bin;%USERPROFILE%\.cargo\bin;%PATH%"

rem Windows lets you open a file inside a ZIP without extracting it. That can't work here.
if not exist "pyproject.toml" goto :not_extracted

rem Keep the Python setup in a short folder: some packages have very long file
rem paths that fail to install inside a deep Downloads folder.
set "VENV=%LOCALAPPDATA%\partscribe\venv"

rem 1. uv: a small, official helper that downloads the right Python and packages.
where uv >nul 2>nul
if not errorlevel 1 goto :have_uv
echo.
echo   First-time setup: installing uv, a small helper that sets up Python for partscribe...
powershell -NoProfile -ExecutionPolicy ByPass -Command "irm https://astral.sh/uv/install.ps1 | iex"
set "PATH=%USERPROFILE%\.local\bin;%USERPROFILE%\.cargo\bin;%PATH%"
where uv >nul 2>nul
if errorlevel 1 goto :no_uv
:have_uv

rem 2. Install partscribe the first time, and again whenever it's been updated.
for /f "delims=" %%H in ('powershell -NoProfile -Command "(Get-FileHash pyproject.toml).Hash + (Get-FileHash src\partscribe\__init__.py).Hash"') do set "WANT=%%H"
set "HAVE="
if exist "%VENV%\.partscribe-installed" set /p HAVE=<"%VENV%\.partscribe-installed"
if not exist "%VENV%\Scripts\partscribe.exe" goto :install
if not "%HAVE%"=="%WANT%" goto :install
goto :run

:install
echo.
echo   Setting up partscribe. The first time, this downloads about 1 GB and takes 5 to 15 minutes.
echo   Later starts are quick.
echo.
uv venv --python 3.11 --allow-existing "%VENV%"
if errorlevel 1 goto :failed
uv pip install --python "%VENV%\Scripts\python.exe" ".[separate]"
if errorlevel 1 goto :failed
>"%VENV%\.partscribe-installed" echo %WANT%

rem 3. Run it.
:run
echo.
echo   Starting partscribe. Your browser will open in a moment.
echo   Keep this window open while you use partscribe. Close it to quit.
echo.
"%VENV%\Scripts\partscribe.exe" app
if errorlevel 1 goto :failed
exit /b 0

:not_extracted
echo.
echo   partscribe needs to be unzipped first.
echo   Close this window, right-click the ZIP file you downloaded, choose "Extract All",
echo   then open the extracted folder and double-click Start-Windows.bat there.
pause
exit /b 1

:no_uv
echo.
echo   Couldn't install uv. Check your internet connection and try again.
pause
exit /b 1

:failed
echo.
echo   Something went wrong. Scroll up to see the details, or ask for help at
echo   https://github.com/xxlikeassistantxx/for-Demetrius/issues
pause
exit /b 1
