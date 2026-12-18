@echo off
setlocal
cd /d "%~dp0.."
set "OCR_POSTGRES=1"
set "PGPASSFILE=%USERPROFILE%\.ssh\vietdub-ocr.pgpass"
set "VIETDUB_PG_DSN=host=127.0.0.1 port=55432 dbname=vietdub_ocr user=vdocr_client"
if not exist "%PGPASSFILE%" exit /b 1
powershell.exe -NoProfile -Command "if (!(Get-NetTCPConnection -LocalPort 55432 -State Listen -ErrorAction SilentlyContinue)) { Start-Process -WindowStyle Hidden ssh.exe -ArgumentList '-N -o BatchMode=yes -o StrictHostKeyChecking=yes -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o IdentitiesOnly=yes -i ~/.ssh/vietdub_oracle_ed25519 -L 127.0.0.1:55432:127.0.0.1:5432 ubuntu@140.245.32.109'; Start-Sleep -Seconds 3 }"
.venv\Scripts\python.exe -c "import os,psycopg; c=psycopg.connect(os.environ['VIETDUB_PG_DSN'],connect_timeout=5);print('VietDub OCR connected:',c.info.dbname);c.close()" || (pause & exit /b 1)
if /I "%~1"=="check" exit /b 0
call run_local_client.bat
