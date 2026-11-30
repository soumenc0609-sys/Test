@echo off
rem Animated Video Studio - one click start.
rem 1) installs any missing tools (asks for Administrator rights only if something is missing)
rem 2) starts the website on http://localhost:5080
cd /d "%~dp0"

echo Checking the required applications ...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-tools.ps1"
if errorlevel 1 (
    echo.
    echo Some required applications are still missing. The website will start anyway and
    echo shows what is missing in the status bar at the top of the page.
    echo.
    pause
)

echo Starting the website - open http://localhost:5080
dotnet run --launch-profile AnimatedVideoStudio
