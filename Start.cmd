@echo off
setlocal
pushd "%~dp0" || exit /b 1
where py >nul 2>nul
if not errorlevel 1 (
    py -3 -c "import sys, tkinter; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
    if not errorlevel 1 goto pylauncher
)
where python >nul 2>nul
if not errorlevel 1 (
    python -c "import sys, tkinter; sys.exit(sys.version_info < (3, 10))" >nul 2>nul
    if not errorlevel 1 goto pythonexe
)
echo Fieldhand Market needs Python 3.10 or newer with Tcl/Tk.
echo Install the standard Windows build from https://www.python.org/downloads/windows/
echo Keep Tcl/Tk and the Python launcher selected, then reopen Start.cmd.
pause
popd
exit /b 1
:pylauncher
py -3 -B main.py
goto done
:pythonexe
python -B main.py
:done
if errorlevel 1 pause
popd
endlocal
