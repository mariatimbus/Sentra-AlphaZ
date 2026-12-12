# Pornește hub-ul SENTRA în modul Demo pe Windows, accesibil din Wi-Fi, pentru testul cu telefonul (etapa 2).
# Doar pentru test: cheia și secretul JWT de aici sunt locale și nu se folosesc la un eveniment real.
#
#   powershell -ExecutionPolicy Bypass -File apps\mobile\scripts\run-hub-for-phone.ps1
#
# Necesită .NET 10 SDK (dotnet în PATH sau în D:\Dev\dotnet).

$ErrorActionPreference = 'Stop'
$repo = Resolve-Path (Join-Path $PSScriptRoot '..\..\..')
$data = Join-Path $env:LOCALAPPDATA 'sentra-hub'          # în afara repo-ului: cheia nu ajunge în git
New-Item -ItemType Directory -Force $data | Out-Null

$keyFile = Join-Path $data 'gateway.key'
if (-not (Test-Path $keyFile)) {
    $bytes = New-Object byte[] 32
    [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
    [Convert]::ToBase64String($bytes) | Set-Content -NoNewline $keyFile
}
$key = (Get-Content -Raw $keyFile).Trim()

$dotnet = if (Get-Command dotnet -ErrorAction SilentlyContinue) { 'dotnet' } elseif (Test-Path 'D:\Dev\dotnet\dotnet.exe') { 'D:\Dev\dotnet\dotnet.exe' } else { throw 'Lipsește .NET 10 SDK.' }

$ip = Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.InterfaceAlias -match 'Wi-?Fi|Wireless|WLAN' -and $_.IPAddress -notlike '169.254*' } |
    Select-Object -First 1 -ExpandProperty IPAddress

Write-Host ''
Write-Host '=== Pune asta în aplicație: Setări hub (rotița din dreapta sus) ===' -ForegroundColor Cyan
Write-Host ("Adresa hub : http://{0}:5080" -f $ip)
Write-Host  'ID cheie   : pi1'
Write-Host ("Cheie      : {0}" -f $key)
Write-Host ''
Write-Host 'Dacă Windows Firewall întreabă, permite accesul pe rețele private.' -ForegroundColor Yellow
Write-Host 'Oprire: Ctrl+C. Baza de date demo: ' (Join-Path $data 'sentra-sim.db') ' (ștearg-o pentru o pornire curată).'
Write-Host ''

$env:ASPNETCORE_ENVIRONMENT = 'Demo'
$env:ASPNETCORE_URLS = 'http://0.0.0.0:5080'
$env:Supabase__JwtSecret = 'sentra-local-simulation-secret-0123456789abcdef'
$env:Gateway__Keys__pi1 = $key
$env:ConnectionStrings__Sentra = "Data Source=$(Join-Path $data 'sentra-sim.db')"
& $dotnet run --project (Join-Path $repo 'backend\src\Sentra.Api')
