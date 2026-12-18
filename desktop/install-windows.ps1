# EarnWatch Desktop für Windows installieren oder aktualisieren – ohne SmartScreen-Warnung.
# Aufruf in PowerShell:
#   irm https://raw.githubusercontent.com/kryptostar10-source/earnwatch/main/desktop/install-windows.ps1 | iex
# Lädt die neueste Version aus den GitHub-Releases dieses Projekts, prüft die Prüfsumme (SHA-256)
# und installiert EarnWatch nur für deinen Benutzer (kein Administrator nötig).
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$repo = 'kryptostar10-source/earnwatch'
function Say($t) { Write-Host "> $t" -ForegroundColor Green }
function Fail($t) { Write-Host "x $t" -ForegroundColor Red; throw $t }

Say 'Suche die neueste EarnWatch-Version ...'
$rels = Invoke-RestMethod -UseBasicParsing -Headers @{ 'User-Agent' = 'earnwatch-installer' } "https://api.github.com/repos/$repo/releases?per_page=30"
$rel = $rels | Where-Object { $_.tag_name -match '^desktop-v[0-9.]+$' -and -not $_.draft } | Select-Object -First 1
if (-not $rel) { Fail 'Keine Desktop-Version gefunden.' }
$asset = $rel.assets | Where-Object { $_.name -match '^EarnWatch_[0-9.]+_x64-setup\.exe$' } | Select-Object -First 1
$sums = $rel.assets | Where-Object { $_.name -eq 'SHA256SUMS.txt' } | Select-Object -First 1
if (-not $asset) { Fail 'Im Release fehlt der Windows-Installer.' }
if (-not $sums) { Fail 'Pruefsummen-Datei fehlt - Abbruch.' }

$tmp = Join-Path $env:TEMP ("earnwatch-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $tmp | Out-Null
try {
  $exe = Join-Path $tmp $asset.name
  Say ("Lade EarnWatch " + $rel.tag_name.Substring(9) + ' ...')
  Invoke-WebRequest -UseBasicParsing -Uri $asset.browser_download_url -OutFile $exe
  $sumText = (Invoke-WebRequest -UseBasicParsing -Uri $sums.browser_download_url).Content
  if ($sumText -is [byte[]]) { $sumText = [Text.Encoding]::UTF8.GetString($sumText) }
  $want = ($sumText -split "`n" | Where-Object { $_ -match ('[\s\*]' + [regex]::Escape($asset.name) + '\s*$') } |
           ForEach-Object { ($_ -split '\s+')[0] } | Select-Object -First 1)
  $have = (Get-FileHash -Algorithm SHA256 $exe).Hash
  if (-not $want -or $want.ToLower() -ne $have.ToLower()) { Fail 'Pruefsumme stimmt nicht - die Datei wurde NICHT installiert.' }
  Say 'Pruefsumme stimmt.'

  Get-Process -Name 'EarnWatch' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
  Say 'Installiere ...'
  $p = Start-Process -FilePath $exe -ArgumentList '/S' -Wait -PassThru
  if ($p.ExitCode -ne 0) { Fail ("Installation fehlgeschlagen (Code " + $p.ExitCode + ').') }

  $dir = Join-Path $env:LOCALAPPDATA 'EarnWatch'
  $app = Get-ChildItem -Path $dir -Filter '*.exe' -ErrorAction SilentlyContinue |
         Where-Object { $_.Name -notmatch '^uninstall' } | Select-Object -First 1
  Say 'Fertig: EarnWatch ist im Startmenue und startet jetzt.'
  if ($app) { Start-Process -FilePath $app.FullName }
} finally {
  Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
}
