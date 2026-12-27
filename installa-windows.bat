@echo off
rem Installa o aggiorna ManageYuHome su Windows: doppio clic su questo file.
setlocal
chcp 65001 >nul
set PYTHONUTF8=1
cd /d "%~dp0"

call :cerca
if defined PYTHON goto installa

echo Serve Python 3.10 o piu' recente. Provo a installarlo...
winget install --exact --id Python.Python.3.14 --scope user --accept-package-agreements --accept-source-agreements
call :cerca
if defined PYTHON goto installa

echo.
echo Non riesco a installare Python da solo. Scaricalo dalla pagina che si apre,
echo installalo e poi apri di nuovo questo file.
start "" "https://www.python.org/downloads/windows/"
pause
exit /b 1

:installa
%PYTHON% installa.py %*
set ESITO=%ERRORLEVEL%
rem Con argomenti e' un uso da terminale: la finestra non va tenuta aperta.
if "%~1"=="" pause
exit /b %ESITO%

:cerca
set PYTHON=
for %%P in ("py -3" "python" "%LocalAppData%\Programs\Python\Python314\python.exe") do (
  if not defined PYTHON call :prova %%P
)
exit /b 0

:prova
set CANDIDATO=%~1
if exist "%~1" set CANDIDATO="%~1"
%CANDIDATO% -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
if not errorlevel 1 set PYTHON=%CANDIDATO%
exit /b 0
