$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$output = Join-Path $root '伊瑟助手.exe'
$compiler = Join-Path $env:windir 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$icon = Join-Path $PSScriptRoot 'assistant.ico'
$source = Join-Path $PSScriptRoot 'Launcher.cs'
& (Join-Path $root '.venv\Scripts\python.exe') (Join-Path $PSScriptRoot 'icon.py')
if ($LASTEXITCODE -ne 0) { throw 'Icon build failed' }
& $compiler /nologo /codepage:65001 /target:winexe /optimize+ /platform:x64 "/win32icon:$icon" "/out:$output" $source
if ($LASTEXITCODE -ne 0) { throw 'Launcher build failed' }
Write-Output $output
