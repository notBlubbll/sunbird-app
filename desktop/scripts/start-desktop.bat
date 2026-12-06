@echo off
title Sunbird - Phoenix Desktop (Spacebar build)
REM Patches Discord.exe with the phoenix.dll entry-point stub if needed
REM (survives Discord updates - just run this again), then starts the client.
REM Debug shell on http://127.0.0.1:4242
cd /d "%~dp0"
python launch.py
echo.
echo If the client did not open, read the message above and send it.
pause
