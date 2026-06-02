@echo off
REM 基金每日监控 - 定时运行脚本
REM 建议用 Windows 任务计划程序每天 15:30 以后执行

cd /d "%~dp0"
"C:\Python\Python314\python.exe" fund_monitor.py >> fund_data\daily_log.txt 2>&1
