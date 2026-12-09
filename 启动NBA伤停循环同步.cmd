@echo off
chcp 65001 >nul
title NBA 伤停自动同步
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start-loop.ps1"
if errorlevel 1 (
  echo.
  echo 启动程序异常退出，请查看 logs 文件夹中的日志。
  pause
)
