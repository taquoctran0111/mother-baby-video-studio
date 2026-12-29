param(
  [ValidateSet("all", "build", "dev", "migration", "down")]
  [string]$Action = "all",
  [string]$MigrationMessage = "",
  [switch]$Bootstrap
)

$ErrorActionPreference = "Stop"

function Invoke-Script {
  param([string]$Path, [string[]]$Arguments = @())

  & $Path @Arguments
  if ($LASTEXITCODE -ne 0) {
    throw "Script failed: $Path (exit code $LASTEXITCODE)."
  }
}

$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$buildScript = Join-Path $PSScriptRoot "build.ps1"
$devScript = Join-Path $PSScriptRoot "dev.ps1"

Push-Location $root
try {
  switch ($Action) {
    "build" {
      Invoke-Script $buildScript
    }

    "dev" {
      $arguments = @()
      if ($Bootstrap) {
        $arguments += "-Bootstrap"
      }
      Invoke-Script $devScript $arguments
    }

    "down" {
      Invoke-Script $devScript @("-Down")
    }

    "migration" {
      if ([string]::IsNullOrWhiteSpace($MigrationMessage)) {
        throw "MigrationMessage is required. Example: -Action migration -MigrationMessage 'add invoice table'"
      }

      Invoke-Script $devScript

      & docker compose exec -T api alembic -c apps/api/alembic.ini revision --autogenerate -m $MigrationMessage
      if ($LASTEXITCODE -ne 0) {
        throw "Alembic migration generation failed (exit code $LASTEXITCODE)."
      }

      & docker compose cp api:/app/alembic/versions/. apps/api/alembic/versions/
      if ($LASTEXITCODE -ne 0) {
        throw "Could not copy generated migrations to the host."
      }

      & docker compose exec -T api alembic -c apps/api/alembic.ini upgrade head
      if ($LASTEXITCODE -ne 0) {
        throw "Alembic upgrade failed (exit code $LASTEXITCODE)."
      }

      Write-Host "Generated and applied Alembic migration: $MigrationMessage"
    }

    "all" {
      Invoke-Script $buildScript
      Invoke-Script $devScript

      if (-not [string]::IsNullOrWhiteSpace($MigrationMessage)) {
        & docker compose exec -T api alembic -c apps/api/alembic.ini revision --autogenerate -m $MigrationMessage
        if ($LASTEXITCODE -ne 0) {
          throw "Alembic migration generation failed (exit code $LASTEXITCODE)."
        }

        & docker compose cp api:/app/alembic/versions/. apps/api/alembic/versions/
        if ($LASTEXITCODE -ne 0) {
          throw "Could not copy generated migrations to the host."
        }

        & docker compose exec -T api alembic -c apps/api/alembic.ini upgrade head
        if ($LASTEXITCODE -ne 0) {
          throw "Alembic upgrade failed (exit code $LASTEXITCODE)."
        }

        Write-Host "Generated and applied Alembic migration: $MigrationMessage"
      }
    }
  }
}
finally {
  Pop-Location
}
