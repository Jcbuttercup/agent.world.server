@echo off
title Agent World
cd /d "%~dp0"
echo Starting Agent World... your browser will open in a moment.
echo.
py -3 -m agentworld.server --open
if errorlevel 9009 python -m agentworld.server --open
if errorlevel 9009 (
  echo.
  echo Python is not installed. Get it from https://www.python.org/downloads/
  echo and tick "Add python.exe to PATH" during install. Then double-click this file again.
)
pause
