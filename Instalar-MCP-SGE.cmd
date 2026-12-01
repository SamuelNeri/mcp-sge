@echo off
setlocal
where py.exe >nul 2>&1
if errorlevel 1 (
    python.exe "%~dp0instalar.py"
) else (
    py.exe -3 "%~dp0instalar.py"
)
set "SGE_INSTALL_EXIT=%errorlevel%"
if not "%SGE_INSTALL_EXIT%"=="0" echo Verifique a mensagem acima e execute novamente se necessario.
echo.
pause
exit /b %SGE_INSTALL_EXIT%
