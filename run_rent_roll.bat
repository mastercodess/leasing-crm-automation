@echo off
:: Rent Roll Scheduled Update
:: Point Windows Task Scheduler at this file. Runs from its own directory.

cd /d "%~dp0"
if not exist logs mkdir logs
echo. >> logs\rent_roll.log
echo ========== SCHEDULED RUN: %date% %time% ========== >> logs\rent_roll.log
python -m rent_roll.main >> logs\rent_roll.log 2>&1
