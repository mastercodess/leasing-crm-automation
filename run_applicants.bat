@echo off
:: Applicant Tracker Scraper
:: Point Windows Task Scheduler at this file. Runs from its own directory.

cd /d "%~dp0"
if not exist logs mkdir logs
echo. >> logs\applicants.log
echo ========== SCHEDULED RUN: %date% %time% ========== >> logs\applicants.log
python -m applicants.main >> logs\applicants.log 2>&1
