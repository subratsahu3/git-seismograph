@echo off
title Push git-seismograph to GitHub - @subratsahu3
echo ========================================================
echo   Pushing git-seismograph to GitHub (@subratsahu3)
echo ========================================================
cd /d "%~dp0"
git branch -M main
git push -u origin main
if %ERRORLEVEL% EQU 0 (
    echo.
    echo ========================================================
    echo   [SUCCESS] Repo: https://github.com/subratsahu3/git-seismograph
    echo   [WEBSITE] Live: https://subratsahu3.github.io/git-seismograph/
    echo ========================================================
)
pause
