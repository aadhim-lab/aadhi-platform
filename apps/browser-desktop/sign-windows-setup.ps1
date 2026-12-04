$ErrorActionPreference = 'Stop'
if (!$env:AADHI_SIGNING_PFX_BASE64 -and !$env:AADHI_SIGNING_PFX_PASSWORD) {
    Write-Host 'Release certificate is unconfigured. This build is an unsigned preview.'
    exit 0
}
if (!$env:AADHI_SIGNING_PFX_BASE64 -or !$env:AADHI_SIGNING_PFX_PASSWORD) {
    throw 'Configure both Windows signing secrets.'
}
$setup = Join-Path $PWD 'AADHI-Browser-Setup.exe'
$tools = Join-Path ${env:ProgramFiles(x86)} 'Windows Kits\10\bin'
$signtool = Get-ChildItem $tools -Filter signtool.exe -Recurse |
    Where-Object { $_.Directory.Name -eq 'x64' } |
    Sort-Object FullName -Descending |
    Select-Object -First 1
if (!$signtool) { throw 'Windows SDK SignTool was not found.' }
$pfx = Join-Path $env:RUNNER_TEMP ('aadhi-' + [Guid]::NewGuid() + '.pfx')
$certificate = $null
try {
    [IO.File]::WriteAllBytes($pfx, [Convert]::FromBase64String($env:AADHI_SIGNING_PFX_BASE64))
    $password = ConvertTo-SecureString $env:AADHI_SIGNING_PFX_PASSWORD -AsPlainText -Force
    $certificate = Import-PfxCertificate -FilePath $pfx -Password $password -CertStoreLocation Cert:\CurrentUser\My |
        Where-Object HasPrivateKey | Select-Object -First 1
    if (!$certificate) { throw 'Signing certificate private key unavailable.' }
    & $signtool.FullName sign /sha1 $certificate.Thumbprint /fd SHA256 /tr https://timestamp.digicert.com /td SHA256 $setup
    if ($LASTEXITCODE -ne 0) { throw 'Authenticode signing failed.' }
    & $signtool.FullName verify /pa $setup
    if ($LASTEXITCODE -ne 0) { throw 'Authenticode verification failed.' }
} finally {
    Remove-Item $pfx -Force -ErrorAction SilentlyContinue
    if ($certificate) {
        Remove-Item "Cert:\CurrentUser\My\$($certificate.Thumbprint)" -DeleteKey -Force
    }
}
