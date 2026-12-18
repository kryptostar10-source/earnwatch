# EarnWatch-Agent für Windows – meldet jede Sekunde CPU, Arbeitsspeicher und Internet an EarnWatch.
# Läuft unsichtbar, braucht keine Admin-Rechte. Der Schlüssel unten wird NIE gesendet,
# jede Meldung wird damit nur unterschrieben (HMAC-SHA256).
# Sparsam: keine schweren Module (kein Get-NetAdapter), Krypto-Objekte nur einmal, Verdienst-Apps nur alle 5 s,
# und alle 30 s wird nicht mehr benötigter Arbeitsspeicher an Windows zurückgegeben.
$ErrorActionPreference = 'SilentlyContinue'
$ProgressPreference = 'SilentlyContinue'
$mutex = New-Object System.Threading.Mutex($false, 'Local\EarnWatchAgent')
if (-not $mutex.WaitOne(0)) { exit }   # läuft schon
$Url = '__URL__/api/agent/__ID__'
$hex = '__KEY__'
[byte[]]$Key = for ($i = 0; $i -lt $hex.Length; $i += 2) { [Convert]::ToByte($hex.Substring($i, 2), 16) }
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
$script:lax = $false
# Unsicheres Zertifikat nur im Heimnetz/Tailscale hinnehmen (selbst signiert), nie bei Adressen im Internet
$h = ([Uri]$Url).Host
$script:homeNet = ($h -notmatch '\.') -or ($h -match '\.(local|lan|home|internal|ts\.net)$') -or
  ($h -match '^(10\.|127\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.|100\.(6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.)') -or ($h -match '^\[?f[cd]')

function Hex([byte[]]$b) { [BitConverter]::ToString($b).Replace('-', '').ToLower() }
$script:sha = [Security.Cryptography.SHA256]::Create()
$script:mac = New-Object Security.Cryptography.HMACSHA256 -ArgumentList (,$Key)
$script:rng = [Security.Cryptography.RandomNumberGenerator]::Create()
$script:nb = New-Object byte[] 16

# Nicht mehr benötigten Speicher freigeben (wie es Windows sonst erst bei Speichermangel macht)
try {
  Add-Type -Namespace EW -Name Mem -MemberDefinition '[DllImport("kernel32.dll")] public static extern bool SetProcessWorkingSetSize(IntPtr h, IntPtr min, IntPtr max);'
} catch { }
$script:trim = [bool]('EW.Mem' -as [type])
function Trim-Memory {
  [GC]::Collect(); [GC]::WaitForPendingFinalizers(); [GC]::Collect()
  if ($script:trim) { [void][EW.Mem]::SetProcessWorkingSetSize([Diagnostics.Process]::GetCurrentProcess().Handle, [IntPtr]-1, [IntPtr]-1) }
}

function Send-Report([string]$json) {
  $bytes = [Text.Encoding]::UTF8.GetBytes($json)
  $ts = [string][DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
  $script:rng.GetBytes($script:nb)
  $nonce = Hex $script:nb
  $bodyHash = Hex ($script:sha.ComputeHash($bytes))
  $sig = Hex ($script:mac.ComputeHash([Text.Encoding]::UTF8.GetBytes("$ts|$nonce|$bodyHash")))
  $req = [Net.HttpWebRequest]::Create($Url)
  $req.Method = 'POST'; $req.ContentType = 'application/json'; $req.Timeout = 15000; $req.UserAgent = 'EarnWatch-Agent/1.0'
  $req.Headers.Add('x-ew-ts', $ts); $req.Headers.Add('x-ew-nonce', $nonce); $req.Headers.Add('x-ew-sig', $sig)
  # Heimnetz-Zertifikat (Caddy) ist nicht öffentlich prüfbar – nur dann lockern. Schutz kommt von der Signatur.
  if ($script:lax) { $req.ServerCertificateValidationCallback = { $true } }
  $req.ContentLength = $bytes.Length
  $s = $req.GetRequestStream(); $s.Write($bytes, 0, $bytes.Length); $s.Close()
  $req.GetResponse().Close()
}

# Verdienst-Apps erkennen (Prozessname enthält …) – Werte aus den Windows-Leistungsdaten, ohne Admin-Rechte
$AppKeys = [ordered]@{ 'honeygain'='honeygain'; 'jumptask'='jumptask'; 'earnapp'='earnapp'; 'pawns'='pawns';
  'bitping'='bitping'; 'earn\.?fm'='earnfm'; 'wipter'='wipter'; 'bytelixir'='bytelixir'; 'grass'='grass'; 'idlepay'='idlepay' }
$AppWql = "SELECT Name, PercentProcessorTime, WorkingSetPrivate, IODataBytesPersec FROM Win32_PerfFormattedData_PerfProc_Process WHERE " +
  "Name LIKE '%honeygain%' OR Name LIKE '%jumptask%' OR Name LIKE '%earnapp%' OR Name LIKE '%pawns%' OR Name LIKE '%bitping%' OR " +
  "Name LIKE '%earnfm%' OR Name LIKE '%earn.fm%' OR Name LIKE '%wipter%' OR Name LIKE '%bytelixir%' OR Name LIKE '%grass%' OR Name LIKE '%idlepay%'"
$script:cores = [Environment]::ProcessorCount
if ($script:cores -lt 1) { $script:cores = 1 }

# Internet-Zähler direkt aus .NET (statt Get-NetAdapter, das ein großes Modul lädt) – nur echte Netzwerkkarten
$script:virt = 'virtual|hyper-v|vethernet|vmware|virtualbox|tap-|tunnel|vpn|wireguard|tailscale|zerotier|loopback|bluetooth|wan miniport|teredo|isatap|pseudo'
function Get-Net {
  $rx = [int64]0; $tx = [int64]0
  foreach ($n in [Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces()) {
    if ($n.OperationalStatus -ne 'Up') { continue }
    $t = [string]$n.NetworkInterfaceType
    if ($t -eq 'Loopback' -or $t -eq 'Tunnel') { continue }
    if (($n.Description + ' ' + $n.Name) -match $script:virt) { continue }
    try { $st = $n.GetIPStatistics(); $rx += $st.BytesReceived; $tx += $st.BytesSent } catch { }
  }
  return $rx, $tx
}

$script:apps = @(); $script:appsAt = [DateTime]::MinValue
function Get-Apps {
  if (((Get-Date) - $script:appsAt).TotalSeconds -lt 5) { return ,$script:apps }   # nur alle 5 s neu abfragen
  $script:appsAt = Get-Date
  $sum = @{}
  foreach ($p in (Get-CimInstance -Query $AppWql)) {
    $n = ($p.Name -replace '#\d+$', '').ToLower()
    $key = $null
    foreach ($pat in $AppKeys.Keys) { if ($n -match $pat) { $key = $AppKeys[$pat]; break } }
    if (-not $key) { continue }
    if (-not $sum.ContainsKey($key)) { $sum[$key] = @{ k = $key; cpu = 0.0; mem = [int64]0; io = [int64]0; n = 0 } }
    $sum[$key].cpu += [double]$p.PercentProcessorTime / $script:cores
    $sum[$key].mem += [int64]$p.WorkingSetPrivate
    $sum[$key].io  += [int64]$p.IODataBytesPersec
    $sum[$key].n   += 1
  }
  foreach ($v in $sum.Values) { $v.cpu = [math]::Round([math]::Min(100, $v.cpu), 1) }
  $script:apps = @($sum.Values)
  ,$script:apps
}

# Stromverbrauch aus den Windows-Energiezählern (ohne Admin-Rechte, nicht jeder PC hat sie).
# "Power Meter" = ganzes Gerät, "Energy Meter" RAPL = nur Prozessor. Werte in Milliwatt.
$script:wclass = $null; $script:wcheck = [DateTime]::MinValue
function Get-Watt {
  if (-not $script:wclass -and ((Get-Date) - $script:wcheck).TotalMinutes -lt 10) { return $null }
  if (-not $script:wclass) {
    $script:wcheck = Get-Date
    foreach ($c in 'Win32_PerfFormattedData_Counters_PowerMeter', 'Win32_PerfFormattedData_Counters_EnergyMeter') {
      if (Get-CimInstance $c -ErrorAction SilentlyContinue | Where-Object { [double]$_.Power -gt 0 }) { $script:wclass = $c; break }
    }
    if (-not $script:wclass) { return $null }
  }
  $all = Get-CimInstance $script:wclass -ErrorAction SilentlyContinue
  if ($script:wclass -like '*PowerMeter') {
    $m = $all | Where-Object { [double]$_.Power -gt 0 } | Select-Object -First 1
    if ($m) { return @{ w = [math]::Round([double]$m.Power / 1000, 1); s = 'meter' } }
  } else {
    $m = $all | Where-Object { $_.Name -match 'PKG' -and [double]$_.Power -gt 0 } | Select-Object -First 1
    if ($m) { return @{ w = [math]::Round([double]$m.Power / 1000, 1); s = 'cpu' } }
  }
  $null
}

$script:static = $null
$script:staticAt = [DateTime]::MinValue

function Get-Report {
  $os = Get-CimInstance Win32_OperatingSystem -Property TotalVisibleMemorySize, FreePhysicalMemory, Caption, LastBootUpTime
  $cpu = (Get-CimInstance Win32_PerfFormattedData_PerfOS_Processor -Filter "Name='_Total'" -Property PercentProcessorTime).PercentProcessorTime
  $net = Get-Net
  $r = @{
    cpu       = [double]$cpu
    mem_total = [int64]$os.TotalVisibleMemorySize * 1024
    mem_used  = ([int64]$os.TotalVisibleMemorySize - [int64]$os.FreePhysicalMemory) * 1024
    rx        = [int64]$net[0]
    tx        = [int64]$net[1]
    apps      = Get-Apps
  }
  $pw = Get-Watt
  if ($pw) { $r['watt'] = $pw.w; $r['wsrc'] = $pw.s }
  # Feste Angaben (Name, Windows, Prozessor) nur einmal pro Minute mitschicken
  if (((Get-Date) - $script:staticAt).TotalSeconds -ge 60) {
    if (-not $script:static) {
      $script:static = @{
        host     = $env:COMPUTERNAME
        os       = $os.Caption
        cpu_name = (Get-CimInstance Win32_Processor | Select-Object -First 1).Name
        cores    = [Environment]::ProcessorCount
      }
    }
    foreach ($k in $script:static.Keys) { $r[$k] = $script:static[$k] }
    $r['uptime'] = [int]((Get-Date) - $os.LastBootUpTime).TotalSeconds
    $script:staticAt = Get-Date
  }
  $r | ConvertTo-Json -Compress -Depth 4
}

$script:trimAt = Get-Date
$script:lastSend = [DateTime]::MinValue
while ($true) {
  $start = Get-Date
  if (($start - $script:trimAt).TotalSeconds -ge 30) { try { Trim-Memory } catch { }; $script:trimAt = $start }
  try {
    $json = Get-Report
    # mindestens 1 s Abstand zwischen zwei Meldungen (eine langsame Runde darf keine zweite direkt hinterherschicken)
    $wait = 1000 - [int]((Get-Date) - $script:lastSend).TotalMilliseconds
    if ($wait -gt 0) { Start-Sleep -Milliseconds $wait }
    $script:lastSend = Get-Date
    try { Send-Report $json }
    catch [Net.WebException] {
      if ($script:homeNet -and -not $script:lax -and ($_.Exception.Status -eq 'TrustFailure' -or $_.Exception.Status -eq 'SecureChannelFailure')) {
        $script:lax = $true; Send-Report $json
      } else { throw }
    }
  } catch { Start-Sleep -Seconds 5 }   # EarnWatch nicht erreichbar: kurz warten statt jede Sekunde zu versuchen
  $rest = 1000 - [int]((Get-Date) - $start).TotalMilliseconds
  if ($rest -gt 50) { Start-Sleep -Milliseconds $rest }
}
