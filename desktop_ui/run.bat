@echo off
setlocal
set "ROOT=%LOCALAPPDATA%\CapCapQt"
set "QT=%ROOT%\6.8.3\mingw_64"
set "PATH=%QT%\bin;%ROOT%\Tools\mingw1310_64\bin;%ROOT%\tools\Scripts;%PATH%"
set "BUILD=%ROOT%\build-studio"
if /I "%~1"=="fixed" set "BUILD=%ROOT%\build-studio-fixed"
cmake -S "%~dp0." -B "%BUILD%" -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_PREFIX_PATH="%QT%" || exit /b 1
cmake --build "%BUILD%" --parallel 4 || exit /b 1
start "" "%BUILD%\capcap_ui.exe"
