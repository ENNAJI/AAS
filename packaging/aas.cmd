@echo off
rem ABI (a la memoire de ABI) - developpe par ENNAJI Moh (Darkus)
rem AAS - lanceur Windows : double-clic ou "aas" dans cmd/PowerShell, sans toucher a la strategie d'execution.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0aas.ps1" %*
if "%~1"=="" pause
