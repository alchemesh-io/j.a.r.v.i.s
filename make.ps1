# Windows launcher: .\make.ps1 <task> [<task>...]  (the tasks live in scripts/tasks.py)
#Requires -Version 7.0
param([Parameter(ValueFromRemainingArguments)][string[]] $Task = @('check'))

# A `uv` that cannot start must fail the script: it leaves no exit code behind.
$ErrorActionPreference = 'Stop'
$uv = if ($env:UV) { $env:UV } else { 'uv' }
& $uv run --no-project --isolated python "$PSScriptRoot/scripts/tasks.py" @Task
exit $LASTEXITCODE
