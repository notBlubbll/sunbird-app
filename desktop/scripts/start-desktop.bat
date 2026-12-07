@echo off
title Sunbird - Phoenix Desktop (Spacebar relay)
REM Patches the nightly exe with the entry stub and starts it with phoenix.dll.
REM Pass the app directory as the first argument; defaults to
REM %LOCALAPPDATA%\DiscordPhoenix\app.
cd /d "%~dp0"
python launch.py %*
echo.
echo If the client did not open, read the message above.
pause
