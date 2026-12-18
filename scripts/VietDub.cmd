@echo off
rem VietDub -v1.0.5 : build bo cai Windows, dua len GitHub Release va VPS.
setlocal
set "GITBASH=%ProgramFiles%\Git\bin\bash.exe"
if not exist "%GITBASH%" set "GITBASH=%LocalAppData%\Programs\Git\bin\bash.exe"
if not exist "%GITBASH%" (
  echo Chua cai Git for Windows. Chay: winget install Git.Git
  exit /b 1
)
set "SCRIPT=%~dp0vietdub_build.sh"
set "SCRIPT=%SCRIPT:\=/%"
"%GITBASH%" -lc "exec bash \"$(cygpath -u \"$0\")\" \"$@\"" "%SCRIPT%" %*
