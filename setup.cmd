@echo off
setlocal
set "SETUP=%~dp0scripts\setup_local.py"
rem Newest version the pinned packages install on comes first. Python 3.15 is too new for them.
for %%V in (3.14 3.13 3.12 3.11) do (
    py -%%V --version >nul 2>&1
    if not errorlevel 1 (
        py -%%V "%SETUP%"
        goto done
    )
)
python --version >nul 2>&1
if not errorlevel 1 (
    python "%SETUP%"
    goto done
)
echo Python was not found. Install Python 3.14 from
echo https://www.python.org/downloads/release/python-31411/
echo and tick "Add python.exe to PATH" on the first screen.
:done
echo.
pause
endlocal
