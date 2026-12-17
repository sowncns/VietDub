$ErrorActionPreference = "Stop"
$originalPath = $env:Path
$originalLib = $env:LIB
Push-Location (Split-Path -Parent $PSScriptRoot)
try {
    $env:Path = "$HOME\.cargo\bin;$env:Path"
    # Some Visual Studio installations provide only OneCore libraries.
    $sdk = Join-Path $env:LOCALAPPDATA 'CapCapBuild\sdk'
    if (!$env:LIB -and (Test-Path "$sdk\um\x64\kernel32.lib")) {
        $vc = Get-Item "$env:ProgramFiles\Microsoft Visual Studio\*\*\VC\Tools\MSVC\*" |
            Where-Object { Test-Path "$($_.FullName)\lib\onecore\x64\msvcrt.lib" } |
            Sort-Object LastWriteTime -Descending | Select-Object -First 1
        if ($vc) {
            $env:Path = "$($vc.FullName)\bin\Hostx64\x64;$env:Path"
            $env:LIB = "$($vc.FullName)\lib\onecore\x64;$sdk\um\x64;$sdk\ucrt\x64"
        }
    }
    cargo build --release --locked --manifest-path rust_core/Cargo.toml
    if ($LASTEXITCODE) { throw "Rust core build failed" }
    & .\.venv\Scripts\python.exe -m unittest tests.test_ocr_core
    if ($LASTEXITCODE) { throw "Rust core integration tests failed" }
} finally {
    $env:Path = $originalPath
    $env:LIB = $originalLib
    Pop-Location
}
