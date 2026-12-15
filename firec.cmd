@echo off
powershell.exe -NoProfile -NonInteractive -File "%~dp0bootstrap\driver.ps1" %*
exit /b %errorlevel%
