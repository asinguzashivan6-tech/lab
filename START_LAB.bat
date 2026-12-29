@echo off
title LabCare Server - KEEP THIS WINDOW OPEN
cd /d "%~dp0"
echo ===================================================
echo   LabCare Laboratory Management System
echo   KEEP THIS WINDOW OPEN while using the system
echo   Your browser will open automatically
echo   Close this window to stop the server
echo ===================================================
echo.
py app.py
echo.
echo Server stopped. Press any key to close this window.
pause >nul
