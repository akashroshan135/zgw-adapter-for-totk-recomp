@echo off
rem Usage: Install-ZGW.cmd [recomp folder] [check|install|restore] [more options]
rem Run it from the recomp folder (the one with totk.exe), or pass that folder as the first argument.
setlocal
set "GAME=%~1"
if "%GAME%"=="" set "GAME=%CD%"
set "CMD=%~2"
if "%CMD%"=="" set "CMD=install"
if not exist "%GAME%\build-kit\python\python.exe" (
  echo No build-kit\python\python.exe in "%GAME%". Pass the recomp folder as the first argument.
  pause & exit /b 1
)
"%GAME%\build-kit\python\python.exe" -B "%~dp0src\zgw_adapter.py" %CMD% --game "%GAME%" %3 %4 %5 %6
echo.
pause
