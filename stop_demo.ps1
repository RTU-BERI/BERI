$ErrorActionPreference = 'Stop'
$Script = Join-Path $PSScriptRoot 'scripts/demo/runtime.py'
foreach ($Candidate in @('python', 'python3', 'py')) {
    $Python = Get-Command $Candidate -ErrorAction SilentlyContinue
    if ($Python) {
        if ($Candidate -eq 'py') { & $Python.Source -3 $Script stop @args }
        else { & $Python.Source $Script stop @args }
        exit $LASTEXITCODE
    }
}
throw 'Python is missing; no process or container has been stopped.'
