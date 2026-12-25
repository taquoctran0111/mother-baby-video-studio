param(
  [switch]$Down
)

$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..\..")

if (-not (Test-Path ".env")) {
  Copy-Item ".env.example" ".env"
}

if ($Down) {
  docker compose down
  exit 0
}

corepack pnpm install
docker compose up --build
