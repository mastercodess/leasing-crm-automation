@echo off
:: Weekly Team Performance Report
:: Point Windows Task Scheduler at this file. Runs from its own directory.

cd /d "%~dp0"
if not exist logs mkdir logs
echo. >> logs\performance.log
echo ========== SCHEDULED RUN: %date% %time% ========== >> logs\performance.log
python -m performance.main >> logs\performance.log 2>&1
