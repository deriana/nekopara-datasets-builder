@echo off
setlocal
REM Build 32-bit x86 KiriKiri Z plugin: plugin\auto_dumper.dll
REM Supports MinGW-w64 32-bit (i686-w64-mingw32-g++) or MSVC x86 (cl.exe)

set "SCRIPT_DIR=%~dp0"
set "ROOT_DIR=%SCRIPT_DIR%.."
set "OUT_DIR=%ROOT_DIR%\plugin"
if not exist "%OUT_DIR%" mkdir "%OUT_DIR%"

where i686-w64-mingw32-g++ >nul 2>nul
if %ERRORLEVEL%==0 (
    echo [build] Compiling with i686-w64-mingw32-g++ (32-bit x86)...
    i686-w64-mingw32-g++ -shared -O2 -Wall -Wextra -DUNICODE -D_UNICODE ^
        "%SCRIPT_DIR%krkr_auto_dumper.cpp" ^
        "%SCRIPT_DIR%krkr_auto_dumper.def" ^
        -o "%OUT_DIR%\auto_dumper.dll" ^
        -static-libgcc -static-libstdc++ -Wl,--kill-at -lole32
    if errorlevel 1 exit /b 1
    echo [build] Success: %OUT_DIR%\auto_dumper.dll
    exit /b 0
)

where cl >nul 2>nul
if %ERRORLEVEL%==0 (
    echo [build] Compiling with MSVC cl.exe (ensure x86 Native Tools prompt)...
    cl /nologo /LD /O2 /W3 /EHsc /DUNICODE /D_UNICODE ^
        "%SCRIPT_DIR%krkr_auto_dumper.cpp" ^
        /Fe:"%OUT_DIR%\auto_dumper.dll" ^
        /link /DEF:"%SCRIPT_DIR%krkr_auto_dumper.def" ole32.lib
    if errorlevel 1 exit /b 1
    echo [build] Success: %OUT_DIR%\auto_dumper.dll
    exit /b 0
)

echo [ERROR] Neither i686-w64-mingw32-g++ nor MSVC cl.exe was found in PATH.
echo         Install MinGW-w64 (i686) or run from "x86 Native Tools Command Prompt for VS".
exit /b 1
