$ErrorActionPreference = 'Stop'
$root = Join-Path $env:LOCALAPPDATA 'Programs\AADHI Browser'
$browser = Join-Path $root 'app\electron.exe'
$uninstaller = Join-Path $root 'Uninstall.exe'
$registry = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\AADHIBrowser'
$shortcuts = @(
    (Join-Path ([Environment]::GetFolderPath('Programs')) 'AADHI Browser.lnk')
    (Join-Path ([Environment]::GetFolderPath('DesktopDirectory')) 'AADHI Browser.lnk')
)
$setup = Start-Process (Join-Path $PWD 'AADHI-Browser-Setup.exe') -ArgumentList '/S' -Wait -PassThru
if ($setup.ExitCode -ne 0) { throw "Installer exited with $($setup.ExitCode)" }
try {
    if (!(Test-Path $browser) -or !(Test-Path $uninstaller)) { throw 'Installed files missing' }
    $entry = Get-ItemProperty $registry
    if ($entry.DisplayName -ne 'AADHI Browser' -or $entry.UninstallString.Trim('"') -ne $uninstaller) {
        throw 'Uninstall registration does not match the installed application'
    }
    $shell = New-Object -ComObject WScript.Shell
    foreach ($shortcut in $shortcuts) {
        if (!(Test-Path $shortcut) -or $shell.CreateShortcut($shortcut).TargetPath -ne $browser) {
            throw "Invalid shortcut: $shortcut"
        }
    }
    $env:AADHI_BROWSER_EXECUTABLE = $browser
    $env:AADHI_BROWSER_SCREENSHOT = Join-Path $PWD 'aadhi-browser-windows-installed.png'
    node packaged-smoke.js
    if ($LASTEXITCODE -ne 0) { throw 'Installed browser smoke failed' }
} finally {
    # Electron renderer processes can outlive the smoke harness's main process.
    Get-Process electron -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -eq $browser } |
        ForEach-Object {
            Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
            Wait-Process -Id $_.Id -Timeout 15 -ErrorAction SilentlyContinue
        }
    if (Test-Path $uninstaller) {
        $process = Start-Process $uninstaller -ArgumentList '/S' -Wait -PassThru
        if ($process.ExitCode -ne 0) { throw "Uninstaller exited with $($process.ExitCode)" }
    }
}
# NSIS delegates self-removal to a temporary uninstaller process.
$items = @($browser, $uninstaller, $registry) + $shortcuts
$deadline = (Get-Date).AddSeconds(30)
do {
    $remaining = @($items | Where-Object { Test-Path $_ })
    if (!$remaining.Count) { break }
    Start-Sleep -Milliseconds 250
} while ((Get-Date) -lt $deadline)
if ($remaining.Count) { throw "Uninstall left installed items: $($remaining -join ', ')" }
Write-Host 'Installed browser, shortcuts, uninstall registration and removal verified'
