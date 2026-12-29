# Sets PALMS up, all inside its own folder: Python, the packages and the tracking models. This is
# the only time that PALMS uses the internet. palms.bat runs this when it is needed.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'                  # else downloads take ten times as long
[Net.ServicePointManager]::SecurityProtocol = 'Tls12'

# uv fetches Python and the packages, exactly those that uv.lock names.
$version = '0.14.0'
$sum = '4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f'

try {
    Set-Location (Split-Path $PSScriptRoot)
    $folder = (Get-Location).ProviderPath
    if (-not [Environment]::Is64BitOperatingSystem) { throw 'PALMS needs a 64-bit Windows.' }
    if ((Get-PSDrive $folder.Substring(0, 1)).Free -lt 2GB) {
        throw 'There are less than 2 GB free on this drive. PALMS needs that for a moment.'
    }
    Write-Host "`n  PALMS sets itself up. That takes a few minutes, once: some 300 MB are fetched."
    Write-Host "  Everything goes into $folder`n"
    New-Item -ItemType Directory -Force .tools | Out-Null
    Remove-Item .tools\ready -ErrorAction SilentlyContinue

    if (-not (Test-Path ".tools\uv-$version\uv.exe")) {
        $zip = "$folder\.tools\uv.zip"
        Invoke-WebRequest -UseBasicParsing -OutFile $zip `
            "https://github.com/astral-sh/uv/releases/download/$version/uv-x86_64-pc-windows-msvc.zip"
        $sha = [Security.Cryptography.SHA256]::Create()
        $found = [BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes($zip)))
        if ($found.Replace('-', '') -ne $sum) {
            Remove-Item $zip
            throw 'What was fetched is not what it should be, so it is not used. Try again.'
        }
        Remove-Item -Recurse -Force "$folder\.tools\uv-$version" -ErrorAction SilentlyContinue
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($zip, "$folder\.tools\uv-$version")
        Remove-Item $zip
    }
    $env:UV_PYTHON_INSTALL_DIR = "$folder\.tools\python"
    $env:UV_CACHE_DIR = "$folder\.tools\cache"
    $env:UV_PROJECT_ENVIRONMENT = "$folder\.venv"
    $env:UV_NO_CONFIG = $env:UV_MANAGED_PYTHON = $env:UV_PYTHON_NO_REGISTRY = '1'
    $env:UV_PYTHON_INSTALL_BIN = '0'
    & ".tools\uv-$version\uv.exe" sync --frozen --python cpython-3.12-windows-x86_64-none
    if ($LASTEXITCODE) { throw 'The packages could not be fetched.' }
    & .venv\Scripts\python.exe -m palms setup
    if ($LASTEXITCODE) { throw 'The tracking models could not be fetched.' }
    Remove-Item -Recurse -Force .tools\cache -ErrorAction SilentlyContinue
    Copy-Item uv.lock .tools\ready                        # palms.bat compares the two
} catch {
    Write-Host "`n  PALMS could not set itself up: $($_.Exception.Message)" -ForegroundColor Yellow
    Write-Host '  Is this computer connected to the internet? Start PALMS again to try once more.'
    exit 1
}
