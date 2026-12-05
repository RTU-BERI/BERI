$ErrorActionPreference = 'Stop'
$Script = Join-Path $PSScriptRoot 'scripts/demo/runtime.py'
foreach ($Candidate in @('python', 'python3', 'py')) {
    $Python = Get-Command $Candidate -ErrorAction SilentlyContinue
    if ($Python) {
        if ($Candidate -eq 'py') { & $Python.Source -3 $Script start @args }
        else { & $Python.Source $Script start @args }
        exit $LASTEXITCODE
    }
}
throw 'Python is missing. Install Python 3.13 and configure the existing virtual environment.'
