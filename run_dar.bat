@echo off
:: DAR (Daily Activity Report) Scheduled Update
:: Point Windows Task Scheduler at this file. Runs from its own directory.

cd /d "%~dp0"
if not exist logs mkdir logs
echo. >> logs\dar.log
echo ========== SCHEDULED RUN: %date% %time% ========== >> logs\dar.log
python -m dar.main >> logs\dar.log 2>&1
