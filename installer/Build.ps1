[CmdletBinding()]
param(
    [string]$Python,
    [string]$InnoSetupCompiler
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
if (-not $Python) {
    $Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
}
if (-not $InnoSetupCompiler) {
    $InnoSetupCompiler = (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
    if (-not $InnoSetupCompiler) {
        $InnoSetupCompiler = Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6\ISCC.exe'
    }
}
if (-not (Test-Path -LiteralPath $InnoSetupCompiler -PathType Leaf)) {
    throw 'ISCC.exe not found. Pass its path with -InnoSetupCompiler.'
}

$BuildDir = Join-Path $ProjectRoot 'build'
$BundleRoot = Join-Path $BuildDir 'bundle'
$BundleDir = Join-Path $BundleRoot 'DragShift'
$OutputDir = Join-Path $ProjectRoot 'dist'
$IconAppData = Join-Path $BuildDir 'icon'
$IconFile = Join-Path $IconAppData 'DragShift\dragshift.ico'

Push-Location -LiteralPath $ProjectRoot
try {
    & $Python -c "import sys, sysconfig; sys.exit(sysconfig.get_platform() != 'win-amd64')"
    if ($LASTEXITCODE -ne 0) { throw 'Use x64 Python on Windows to build DragShift.' }
    $Version = & $Python -c 'from dragshift import __version__; print(__version__)'
    if ($LASTEXITCODE -ne 0) { throw 'Could not read the DragShift version.' }

    $OriginalAppData = $env:APPDATA
    $OriginalQtPlatform = $env:QT_QPA_PLATFORM
    try {
        $env:APPDATA = $IconAppData
        $env:QT_QPA_PLATFORM = 'offscreen'
        & $Python -c 'from dragshift.install import write_icon; write_icon()'
        if ($LASTEXITCODE -ne 0) { throw 'Could not generate the DragShift icon.' }
    } finally {
        $env:APPDATA = $OriginalAppData
        $env:QT_QPA_PLATFORM = $OriginalQtPlatform
    }

    $PyInstallerArgs = @(
        '--noconfirm', '--onedir', '--windowed', '--name', 'DragShift',
        '--paths', $ProjectRoot, '--icon', $IconFile,
        '--distpath', $BundleRoot, '--workpath', (Join-Path $BuildDir 'pyinstaller'),
        '--specpath', $BuildDir, '--collect-data', 'docx', '--collect-data', 'reportlab',
        '--additional-hooks-dir', (Join-Path $PSScriptRoot 'hooks'),
        'dragshift/__main__.py'
    )
    & $Python -m PyInstaller @PyInstallerArgs
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed to bundle DragShift.' }

    & $Python (Join-Path $PSScriptRoot 'collect_licenses.py') $BundleDir
    if ($LASTEXITCODE -ne 0) { throw 'Could not include the license notices.' }

    & $InnoSetupCompiler '/Q' "/DAppVersion=$Version" "/DBundleDir=$BundleDir" `
        "/DOutputDir=$OutputDir" "/DIconFile=$IconFile" (Join-Path $PSScriptRoot 'DragShift.iss')
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup failed to build the installer.' }
    Get-Item -LiteralPath (Join-Path $OutputDir 'DragShift-Setup.exe')
} finally {
    Pop-Location
}
