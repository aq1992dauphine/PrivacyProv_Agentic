param([string]$Out="results/offline")
$ErrorActionPreference="Stop"
Set-Location (Join-Path $PSScriptRoot "..")
python -m unittest discover -s tests -v
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python -m privacyprov_agentic all --output $Out --repeats 5 --sizes 4,50,200
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
python scripts/build_tables.py --results $Out --output "${Out}_tables"
exit $LASTEXITCODE
