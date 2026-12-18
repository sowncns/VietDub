@echo off
setlocal
set "VIETDUB_SETUP=%~f0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "$src=Get-Content -Raw -LiteralPath $env:VIETDUB_SETUP; & ([scriptblock]::Create(($src -split '(?m)^# POWERSHELL_START',2)[1]))"
if errorlevel 1 echo Setup failed. See error above and rerun this file.
pause
exit /b
# POWERSHELL_START
$ErrorActionPreference='Stop'
[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12
$root="$HOME\VietDub"
$qt="$env:LOCALAPPDATA\CapCapQt"
function Refresh-DevPath {
 $env:Path="$HOME\.cargo\bin;$env:APPDATA\npm;$env:LOCALAPPDATA\Microsoft\WinGet\Links;$env:LOCALAPPDATA\Microsoft\WindowsApps;"+[Environment]::GetEnvironmentVariable('Path','Machine')+';'+[Environment]::GetEnvironmentVariable('Path','User')
}
function Invoke-Checked($exe) {
 & $exe @args
 if ($LASTEXITCODE -ne 0) { throw "$exe failed ($LASTEXITCODE)" }
}
Refresh-DevPath
if (!(Get-Command winget.exe -ErrorAction SilentlyContinue)) {
 if (!([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole('Administrator')) { throw 'WinGet missing. Right-click this file and Run as administrator once.' }
 Install-PackageProvider NuGet -Force | Out-Null
 Install-Module Microsoft.WinGet.Client -Repository PSGallery -Force -Scope CurrentUser
 Repair-WinGetPackageManager -AllUsers
 Refresh-DevPath
}
function Install-DevTool($command,$id) {
 if (!(Get-Command $command -ErrorAction SilentlyContinue)) {
  Invoke-Checked winget.exe install --id $id --exact --source winget --silent --accept-package-agreements --accept-source-agreements
  Refresh-DevPath
 }
}
Set-Location $HOME
Install-DevTool git.exe Git.Git
Install-DevTool npm.cmd OpenJS.NodeJS.LTS
if (!(Get-Command codex.cmd -ErrorAction SilentlyContinue)) { Invoke-Checked npm.cmd install -g '@openai/codex@latest' }
Invoke-Checked codex.cmd --version
if (!(Test-Path "$root\.git")) {
 if (Test-Path $root) { throw "$root already exists without .git" }
 Invoke-Checked git.exe clone --branch main https://github.com/sowncns/VietDub.git $root
}
Set-Location $root
if ((git remote get-url origin) -ne 'https://github.com/sowncns/VietDub.git') { throw 'Unexpected repository origin' }
Invoke-Checked git.exe log -1 --oneline
$desktop=[Environment]::GetFolderPath('Desktop')
Set-Content "$desktop\VietDub-Codex.cmd" -Encoding ASCII -Value '@echo off','cd /d "%USERPROFILE%\VietDub"','call codex.cmd','pause'
Install-DevTool uv.exe astral-sh.uv
if (!(Test-Path .venv\Scripts\python.exe)) { Invoke-Checked uv.exe venv --python 3.14 --seed .venv }
$py="$root\.venv\Scripts\python.exe"
Invoke-Checked uv.exe pip install --python $py -r requirements-local.txt
Invoke-Checked uv.exe pip install --python $py --reinstall-package onnxruntime-gpu 'onnxruntime-gpu==1.24.4'
if (!(Test-Path "$env:windir\System32\vcruntime140_1.dll")) {
 Invoke-Checked winget.exe install --id Microsoft.VCRedist.2015+.x64 --exact --source winget --silent --accept-package-agreements --accept-source-agreements
}
$env:PYTHONPATH="$root\app"
$env:PYTHONUTF8='1'
$gpu=$false
if (Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue) { nvidia-smi.exe -L; $gpu=($LASTEXITCODE -eq 0) }
if (!$gpu) { Write-Warning 'NVIDIA GPU unavailable. Check rental driver and GPU assignment, then rerun.' }
try {
 foreach ($id in @('ocr:engine','sensevoice:model','cuda:whisper')) {
  if ($id -eq 'cuda:whisper' -and !$gpu) { continue }
  Write-Host "Checking $id"
  Invoke-Checked $py -c "import os,sys; from services.resource_download_service import ResourceDownloadService; s=ResourceDownloadService(os.getcwd()); k=sys.argv[1]; s.is_resource_installed(k) or s.download_resource(k); assert s.is_resource_installed(k), k" $id
 }
 if ($gpu) {
  $env:CAPCAP_DEVICE='cuda'
  Invoke-Checked $py -c "from ocr_processor import _load_ocr_engine; e=_load_ocr_engine(); assert getattr(e,'_studio_cuda_detector',False), 'OCR detector did not select CUDA'; print('OCR CUDA detector OK')"
 }
} catch { Write-Warning "GPU/model check incomplete: $_" }
Remove-Item Env:PYTHONPATH
Write-Host 'Codex ready on desktop. Local GUI requires Qt and Rust. No installer or release build.'
Install-DevTool rustup.exe Rustlang.Rustup
Invoke-Checked rustup.exe toolchain install stable-x86_64-pc-windows-gnu --profile minimal
Invoke-Checked rustup.exe override set stable-x86_64-pc-windows-gnu
$tools="$qt\tools\Scripts"
if (!(Test-Path "$tools\python.exe")) { Invoke-Checked uv.exe venv --python 3.12 --seed "$qt\tools" }
Invoke-Checked uv.exe pip install --python "$tools\python.exe" aqtinstall ninja 'cmake<4'
if (!(Test-Path "$qt\6.8.3\mingw_64\bin\Qt6Multimedia.dll")) {
 Invoke-Checked "$tools\aqt.exe" install-qt windows desktop 6.8.3 win64_mingw -m qtmultimedia -O $qt
}
if (!(Test-Path "$qt\Tools\mingw1310_64\bin\gcc.exe")) {
 Invoke-Checked "$tools\aqt.exe" install-tool windows desktop tools_mingw1310 qt.tools.win64_mingw1310 -O $qt
}
Set-Content "$desktop\VietDub-Local.cmd" -Encoding ASCII -Value '@echo off','cd /d "%USERPROFILE%\VietDub"','set "PATH=%USERPROFILE%\.cargo\bin;%PATH%"','call run_local_client.bat','if errorlevel 1 pause'
Write-Host 'Ready. Use VietDub-Local and VietDub-Codex on Desktop.'
