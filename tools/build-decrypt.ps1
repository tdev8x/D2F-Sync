param([string]$PythonExe)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$source = Join-Path $root 'app\d2f_decrypt.py'
$build = Join-Path $root '.test\decrypt-win'
$output = Join-Path $root 'dist'
$venv = Join-Path $build 'venv'
$python = Join-Path $venv 'Scripts\python.exe'

function Invoke-DecryptPython {
    & $python @args
    if ($LASTEXITCODE -ne 0) { throw "Build step failed (exit $LASTEXITCODE)." }
}

if (-not (Test-Path -LiteralPath $source -PathType Leaf)) {
    throw 'Run this script from the tools directory of a complete D2F-Sync checkout.'
}
$previous = @($env:PYTHONNOUSERSITE, $env:PYTHONPATH, $env:PYINSTALLER_CONFIG_DIR)
try {
    $env:PYTHONNOUSERSITE = '1'
    $env:PYTHONPATH = ''
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $build 'cache'
    if ($PythonExe) {
        & $PythonExe -m venv $venv
    } else {
        & py -3.12 -m venv $venv
    }
    if ($LASTEXITCODE -ne 0) { throw 'Cannot create Python environment.' }
    Invoke-DecryptPython -c "import sys, tkinter, platform; assert sys.version_info[:2] == (3, 12) and platform.machine().lower() in ('amd64', 'x86_64') and sys.maxsize > 2**32, 'Expected Python 3.12 x64'"
    Invoke-DecryptPython -m pip install --only-binary=:all: pyinstaller==6.22.3 cryptography==51.0.1
    Invoke-DecryptPython -m PyInstaller --onefile --windowed --name D2F-Decrypt --specpath $build --workpath (Join-Path $build 'work') --distpath $output $source
    $exe = Join-Path $output 'D2F-Decrypt.exe'
    Invoke-DecryptPython -c "import marshal, sys, pathlib; from PyInstaller.archive.readers import CArchiveReader; entry = marshal.loads(CArchiveReader(sys.argv[1]).extract('d2f_decrypt')); assert entry == compile(pathlib.Path(sys.argv[2]).read_bytes(), entry.co_filename, 'exec'), 'Embedded entry point differs from source'" $exe $source
    Get-FileHash -Algorithm SHA256 -LiteralPath $source, $exe | Format-List
} finally {
    $env:PYTHONNOUSERSITE, $env:PYTHONPATH, $env:PYINSTALLER_CONFIG_DIR = $previous
}
