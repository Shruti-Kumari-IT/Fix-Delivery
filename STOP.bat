@echo off
rem Stops the Fix Delivery server (only python processes running "uvicorn app.main").
powershell -NoProfile -ExecutionPolicy Bypass -Command "Get-CimInstance Win32_Process -Filter \"Name='python.exe'\" | Where-Object { $_.CommandLine -like '*uvicorn app.main*' } | ForEach-Object { Write-Host ('Stopping Fix Delivery server (PID ' + $_.ProcessId + ')'); Stop-Process -Id $_.ProcessId -Force }"
echo Fix Delivery server stopped.
timeout /t 2 >nul
