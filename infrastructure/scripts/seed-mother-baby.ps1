$ErrorActionPreference = "Stop"

Push-Location (Join-Path $PSScriptRoot "..\..")
try {
  & docker compose exec api python -m app.seed_mother_baby
  if ($LASTEXITCODE -ne 0) {
    throw "Seed failed (exit code $LASTEXITCODE). See the error message above for details."
  }
}
finally {
  Pop-Location
}
