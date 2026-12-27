param(
  [switch]$Down,
  [switch]$BuildOnly,
  [switch]$Bootstrap
)

$ErrorActionPreference = "Stop"

if (($Down -and ($BuildOnly -or $Bootstrap)) -or ($BuildOnly -and $Bootstrap)) {
  throw "Use only one of -Down, -BuildOnly, or -Bootstrap."
}

function Invoke-Compose {
  & docker compose @args
  if ($LASTEXITCODE -ne 0) {
    throw "Docker Compose failed (exit code $LASTEXITCODE)."
  }
}

Push-Location (Join-Path $PSScriptRoot "..\..")
try {
  if ($Down) {
    Invoke-Compose down
    return
  }

  if (-not (Test-Path ".env")) {
    $envContent = Get-Content ".env.example" -Raw
    $secretBytes = New-Object byte[] 48
    $random = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try {
      $random.GetBytes($secretBytes)
    }
    finally {
      $random.Dispose()
    }
    $secret = [Convert]::ToBase64String($secretBytes)
    if ($envContent -notmatch '(?m)^JWT_SECRET=\s*$' -or
        $envContent -notmatch '(?m)^AUTH_COOKIE_SECURE=true\s*$') {
      throw "Cannot initialize .env: check JWT_SECRET and AUTH_COOKIE_SECURE in .env.example."
    }
    $envContent = $envContent -replace '(?m)^JWT_SECRET=[^\S\r\n]*\r?$', "JWT_SECRET=$secret"
    $envContent = $envContent -replace '(?m)^AUTH_COOKIE_SECURE=true[^\S\r\n]*\r?$', "AUTH_COOKIE_SECURE=false"
    [System.IO.File]::WriteAllText((Join-Path (Get-Location).Path ".env"), $envContent, (New-Object System.Text.UTF8Encoding($false)))
    Write-Host "Created .env with a new JWT secret and local HTTP cookie settings."
  }

  if ($BuildOnly) {
    Invoke-Compose build
    return
  }

  Invoke-Compose up -d --no-build --wait --wait-timeout 120 postgres redis api
  Invoke-Compose exec -T api alembic -c apps/api/alembic.ini upgrade head
  Invoke-Compose up -d --no-build --wait --wait-timeout 120
  Invoke-Compose ps

  if ($Bootstrap) {
    $email = Read-Host "Owner email"
    $name = Read-Host "Owner name"
    Invoke-Compose exec api python -m app.bootstrap --email $email --name $name
  }

  Write-Host "Services started. Check the web and API ports in .env (defaults: 4173 and 8000)."
}
finally {
  Pop-Location
}
