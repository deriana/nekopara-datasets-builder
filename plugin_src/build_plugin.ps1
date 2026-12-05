<#
.SYNOPSIS
    Builds 32-bit x86 KiriKiri Z plugin (plugin\auto_dumper.dll) using MinGW-w64 or MSVC x86.
#>
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RootDir = Split-Path -Parent $ScriptDir
$OutDir = Join-Path $RootDir "plugin"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

$OutDll = Join-Path $OutDir "auto_dumper.dll"
$CppFile = Join-Path $ScriptDir "krkr_auto_dumper.cpp"
$DefFile = Join-Path $ScriptDir "krkr_auto_dumper.def"

$mingw = Get-Command "i686-w64-mingw32-g++" -ErrorAction SilentlyContinue
if ($mingw) {
    Write-Host "[build] Compiling with i686-w64-mingw32-g++ (32-bit x86)..."
    & $mingw.Source -shared -O2 -Wall -Wextra -DUNICODE -D_UNICODE `
        $CppFile $DefFile `
        -o $OutDll `
        -static-libgcc -static-libstdc++ "-Wl,--kill-at" -lole32
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "[build] Success: $OutDll"
    exit 0
}

$cl = Get-Command "cl.exe" -ErrorAction SilentlyContinue
if ($cl) {
    Write-Host "[build] Compiling with MSVC cl.exe (ensure x86 Native Tools prompt)..."
    & $cl.Source /nologo /LD /O2 /W3 /EHsc /DUNICODE /D_UNICODE `
        $CppFile `
        "/Fe:$OutDll" `
        /link "/DEF:$DefFile" ole32.lib
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    Write-Host "[build] Success: $OutDll"
    exit 0
}

Write-Error "Neither i686-w64-mingw32-g++ nor MSVC cl.exe was found in PATH. Install MinGW-w64 (i686) or use x86 Native Tools Command Prompt."
exit 1
