# Fetches PALMS into the folder PALMS in your user folder, and starts it:
#
#     irm https://raw.githubusercontent.com/suyash2906/palms/main/setup/install.ps1 | iex
#
# The same line brings a PALMS that is there already up to date. Its settings stay as they are.
& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    [Net.ServicePointManager]::SecurityProtocol = 'Tls12'
    $folder = if ($env:PALMS_FOLDER) { $env:PALMS_FOLDER } else { Join-Path $HOME 'PALMS' }
    $source = if ($env:PALMS_SOURCE) { $env:PALMS_SOURCE } else {
        'https://github.com/suyash2906/palms/archive/refs/heads/main.zip'
    }
    if ((Test-Path "$folder\*") -and -not (Test-Path "$folder\palms.bat")) {
        Write-Host "There is a folder $folder already, with something else in it." -ForegroundColor Yellow
        Write-Host 'Set $env:PALMS_FOLDER to another place, or move that folder, and try again.'
        return
    }
    $new = Join-Path ([IO.Path]::GetTempPath()) "palms-$([guid]::NewGuid())"
    try {
        Write-Host "Fetching PALMS into $folder"
        New-Item -ItemType Directory $new | Out-Null
        Invoke-WebRequest -UseBasicParsing $source -OutFile "$new\palms.zip"
        # (Expand-Archive does not work as Windows is set by default.)
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory("$new\palms.zip", $new)
        $inside = Get-ChildItem $new -Directory | Select-Object -First 1
        New-Item -ItemType Directory -Force $folder | Out-Null
        if (Test-Path "$folder\config.toml") { Remove-Item "$($inside.FullName)\config.toml" }
        foreach ($old in 'palms', 'tests', 'setup') {
            if (Test-Path "$folder\$old") { Remove-Item -Recurse -Force "$folder\$old" }
        }
        Copy-Item -Recurse -Force "$($inside.FullName)\*" $folder
        Copy-Item -Recurse -Force "$($inside.FullName)\.git*" $folder -ErrorAction SilentlyContinue
    } catch {
        Write-Host "That did not work: $($_.Exception.Message)" -ForegroundColor Yellow
        return
    } finally {
        Remove-Item -Recurse -Force $new -ErrorAction SilentlyContinue
    }
    & "$folder\palms.bat"
}
