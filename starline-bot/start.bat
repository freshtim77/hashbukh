@echo off
chcp 65001 >nul
cd /d "%~dp0"
where node >nul 2>nul || (echo нужен Node.js 22+ : https://nodejs.org & pause & exit /b 1)
if not exist node_modules call npm install --omit=dev
call npm start
pause
