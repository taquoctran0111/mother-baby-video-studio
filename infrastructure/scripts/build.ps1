$ErrorActionPreference = "Stop"
& (Join-Path $PSScriptRoot "dev.ps1") -BuildOnly
