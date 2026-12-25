# EarnWatch-Agent für Windows – meldet jede Sekunde CPU, Arbeitsspeicher und Internet an EarnWatch.
# Läuft unsichtbar, braucht keine Admin-Rechte. Der Schlüssel unten wird NIE gesendet,
# jede Meldung wird damit nur unterschrieben (HMAC-SHA256).
# Sparsam: keine schweren Module (kein Get-NetAdapter), Krypto-Objekte nur einmal, Verdienst-Apps nur alle 5 s,
# und alle 30 s räumt der Agent seinen Arbeitsspeicher auf.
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

# Nicht mehr benötigten Speicher freigeben (nur die normale .NET-Speicherbereinigung – keine Systemaufrufe)
function Trim-Memory { [GC]::Collect(); [GC]::WaitForPendingFinalizers(); [GC]::Collect() }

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

# ---- Stromverbrauch: echte Messwerte statt Schätzung (nur lesen, ohne Admin-Rechte) ----
#  1. HWiNFO, wenn es läuft und Werte freigibt (HWiNFO-Gadget oder Shared Memory): Prozessor und Grafikkarte
#  2. Energiezähler von Windows 11: derselbe Messwert direkt vom Prozessor, ohne Zusatzprogramm
#  3. "Power Meter" von Windows: ganzes Gerät (haben nur wenige Rechner)
# Liefert nichts davon einen Wert, schätzt EarnWatch aus der CPU-Last.

# "12,345" oder "12.345" (je nach Ländereinstellung) -> 12.345. Der letzte Trenner ist das Komma.
function ConvertTo-Watt([string]$s) {
  if ($s -match '-') { return $null }
  $s = ($s -replace '[^\d.,]', '').Replace(',', '.')
  $i = $s.LastIndexOf('.')
  if ($i -ge 0) { $s = $s.Substring(0, $i).Replace('.', '') + $s.Substring($i) }
  $v = 0.0
  if ([double]::TryParse($s, [Globalization.NumberStyles]::Float, [Globalization.CultureInfo]::InvariantCulture, [ref]$v)) { return $v }
  return $null
}

# Welcher HWiNFO-Wert ist was? Englische und deutsche Bezeichnungen. rank: kleiner = passt besser.
# Grafik im Prozessor zählt nicht extra - sie steckt schon im Prozessor-Wert.
function Get-HwKind([string]$sensor, [string]$label) {
  if ($label -match 'limit|grenz|maxim') { return $null }
  if ($sensor -match '^(CPU \[#\d+\])') {
    $id = $Matches[1]
    if ($label -match '^(CPU Package Power|CPU-Gesamt-Leistungsaufnahme)') { return @{ id = $id; kind = 'cpu'; rank = 1 } }
    if ($label -match '^CPU PPT') { return @{ id = $id; kind = 'cpu'; rank = 2 } }
  }
  elseif ($sensor -match '(GPU \[#\d+\])') {
    $id = $Matches[1]
    if ($sensor -notmatch 'NVIDIA|GeForce|Quadro|Radeon(\(TM\))? (RX|Pro|VII|HD|R[579])|Arc(\(TM\))? (Pro )?[AB]\d' -or $sensor -match 'Vega \d+ Graphics') { return $null }
    if ($label -match '^(Total Board Power|Gesamtleistung der Platine)') { return @{ id = $id; kind = 'gpu'; rank = 1 } }
    if ($label -match '^GPU[ -](Power|Leistung)$') { return @{ id = $id; kind = 'gpu'; rank = 2 } }
    if ($label -match '^(Total Graphics Power|Gesamtleistung der Grafik)') { return @{ id = $id; kind = 'gpu'; rank = 3 } }
    if ($label -match '^GPU (PPT|ASIC Power|Chip Power)$|^GPU-Chipleistung$') { return @{ id = $id; kind = 'gpu'; rank = 4 } }
  }
  return $null
}

# Je Prozessor und Grafikkarte nur den passendsten Wert behalten
function Select-HwBest($found) {
  $best = @{}
  foreach ($f in $found) { if ($f -and (-not $best.ContainsKey($f.id) -or $f.rank -lt $best[$f.id].rank)) { $best[$f.id] = $f } }
  return ,@($best.Values)
}

function Add-Hw($sum, $pick, $w) {
  if ($null -ne $w -and $w -gt 0 -and $w -lt 2000) { $sum[$pick.kind] = [double]$sum[$pick.kind] + $w }
}

# HWiNFO Shared Memory: Kopf, Sensoren, Messwerte. In der freien Version nach 12 Stunden aus.
$script:smPick = @(); $script:smNext = [DateTime]::MinValue; $script:smLayout = ''
function Read-HwMemory($st) {
  $h = New-Object byte[] 44
  if ($st.Read($h, 0, 44) -lt 44 -or [Text.Encoding]::ASCII.GetString($h, 0, 4) -cne 'HWiS') { return $null }
  if ([math]::Abs([DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - [BitConverter]::ToInt64($h, 12)) -gt 120) { return $null }   # veraltet
  $n = foreach ($o in 20, 24, 28, 32, 36, 40) { [long][BitConverter]::ToUInt32($h, $o) }
  $sOff, $sLen, $sNum, $rOff, $rLen, $rNum = $n
  if ($sLen -lt 264 -or $rLen -lt 316 -or $sNum -gt 2000 -or $rNum -gt 20000) { return $null }
  if (($n -join ',') -ne $script:smLayout -or (Get-Date) -ge $script:smNext) {   # Werte suchen: alle 15 s, sonst nur ablesen
    $b = New-Object byte[] ($rOff + $rLen * $rNum)
    $st.Position = 0; $got = 0
    while ($got -lt $b.Length) { $r = $st.Read($b, $got, $b.Length - $got); if ($r -le 0) { break }; $got += $r }
    if ($got -lt $b.Length) { return $null }
    $text = { param($o) [Text.Encoding]::ASCII.GetString($b, $o, 128).Split([char]0)[0] }
    $found = for ($i = 0; $i -lt $rNum; $i++) {
      $o = $rOff + $rLen * $i
      if ([BitConverter]::ToUInt32($b, $o) -ne 5) { continue }          # 5 = Leistung in Watt
      $s = [BitConverter]::ToUInt32($b, $o + 4)
      if ($s -ge $sNum) { continue }
      $k = Get-HwKind (& $text ($sOff + $sLen * $s + 8)) (& $text ($o + 12))
      if ($k) { $k.at = $o + 284; $k }
    }
    $script:smPick = Select-HwBest $found
    $script:smLayout = $n -join ','; $script:smNext = (Get-Date).AddSeconds(15)
  }
  $sum = @{ cpu = $null; gpu = $null }
  $d = New-Object byte[] 8
  foreach ($k in $script:smPick) {
    $st.Position = $k.at
    if ($st.Read($d, 0, 8) -eq 8) { Add-Hw $sum $k ([BitConverter]::ToDouble($d, 0)) }
  }
  return $sum
}
$script:smTry = [DateTime]::MinValue
function Get-HwMemory {
  if ((Get-Date) -lt $script:smTry) { return $null }
  $mm = $null; $st = $null; $sum = $null
  try {
    $mm = [IO.MemoryMappedFiles.MemoryMappedFile]::OpenExisting('Global\HWiNFO_SENS_SM2', [IO.MemoryMappedFiles.MemoryMappedFileRights]::Read)
    $st = $mm.CreateViewStream(0, 0, [IO.MemoryMappedFiles.MemoryMappedFileAccess]::Read)
    $sum = Read-HwMemory $st
  } catch { } finally { if ($st) { $st.Dispose() }; if ($mm) { $mm.Dispose() } }
  if (-not $sum) { $script:smTry = (Get-Date).AddSeconds(15) }          # nicht da: erst in 15 s wieder nachsehen
  return $sum
}

# HWiNFO-Gadget: HWiNFO schreibt die angehakten Werte in die Registrierung (Label0, Sensor0, Value0, ValueRaw0 ...)
$script:gaPick = @(); $script:gaNext = [DateTime]::MinValue; $script:gaRaw = ''; $script:gaSince = Get-Date
function Get-HwGadget {
  $key = $null
  foreach ($p in 'Software\HWiNFO64\VSB', 'Software\HWiNFO32\VSB') { $key = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey($p); if ($key) { break } }
  if (-not $key) { return $null }
  try {
    if ((Get-Date) -ge $script:gaNext) {
      $script:gaNext = (Get-Date).AddSeconds(15)
      $found = @()
      if (Get-Process -Name 'HWiNFO*' -ErrorAction SilentlyContinue) {   # sonst stehen dort nur alte Werte
        $found = foreach ($name in $key.GetValueNames()) {
          if ($name -notmatch '^Label(\d+)$') { continue }
          $i = $Matches[1]
          if ([string]$key.GetValue("Value$i") -notmatch '[\d\s]W\s*$') { continue }
          $k = Get-HwKind ([string]$key.GetValue("Sensor$i")) ([string]$key.GetValue($name))
          if ($k) { $k.at = $i; $k }
        }
      }
      $script:gaPick = Select-HwBest $found
    }
    $sum = @{ cpu = $null; gpu = $null }; $raw = ''
    foreach ($k in $script:gaPick) {
      $v = [string]$key.GetValue("ValueRaw$($k.at)")
      if (-not $v) { $v = [string]$key.GetValue("Value$($k.at)") }
      $raw += "$v|"
      Add-Hw $sum $k (ConvertTo-Watt $v)
    }
  } finally { $key.Close() }
  # 10 Minuten lang exakt derselbe Wert: HWiNFO misst nicht mehr (Sensorfenster zu)
  if ($raw -ne $script:gaRaw) { $script:gaRaw = $raw; $script:gaSince = Get-Date }
  elseif (((Get-Date) - $script:gaSince).TotalMinutes -gt 10) { return $null }
  return $sum
}

# Energiezähler von Windows: verbrauchte Energie seit dem letzten Ablesen = mittlere Leistung (Power in Milliwatt)
$script:emPrev = @{}; $script:emNext = [DateTime]::MinValue
function Get-WindowsCpu {
  if ((Get-Date) -lt $script:emNext) { return $null }
  $all = @(Get-CimInstance -Query 'SELECT Name, Power, Power_Base, Energy, Time FROM Win32_PerfRawData_PowerMeterCounter_EnergyMeter' | Where-Object { $_.Name -match 'PKG' })
  if ($all.Count -eq 0) { $script:emNext = (Get-Date).AddMinutes(10); return $null }   # dieser PC hat keine: selten nachsehen
  $sum = $null
  foreach ($m in $all) {
    $o = $script:emPrev[$m.Name]
    if (-not $o) { $script:emPrev[$m.Name] = @{ m = $m; w = $null }; continue }
    $dp = [double]$m.Power - [double]$o.m.Power; $db = [double]$m.Power_Base - [double]$o.m.Power_Base
    if ($db -lt 0) { $db += 4294967296 }                                  # Zähler läuft über (32 Bit)
    $de = [double]$m.Energy - [double]$o.m.Energy; $dt = [double]$m.Time - [double]$o.m.Time
    $w = 0.0
    if ($db -gt 0) { $w = $dp / $db / 1000 }
    if (($w -le 0.05 -or $w -ge 1500) -and $dt -gt 0) { $w = $de * 3.6e-6 / $dt }   # Ersatz: Pikowattstunden je Millisekunde
    if ($w -gt 0.05 -and $w -lt 1500) { $script:emPrev[$m.Name] = @{ m = $m; w = $w } } else { $w = $o.w }
    if ($null -ne $w) { $sum = [double]$sum + $w }
  }
  return $sum
}

$script:pmNext = [DateTime]::MinValue
function Get-WindowsDevice {
  if ((Get-Date) -lt $script:pmNext) { return $null }
  $all = @(Get-CimInstance -Query 'SELECT Name, Power FROM Win32_PerfRawData_PowerMeterCounter_PowerMeter')
  $max = 0.0
  foreach ($m in $all) { $w = [double]$m.Power / 1000; if ($w -gt $max -and $w -lt 3000) { $max = $w } }
  if ($max -ge 1) { return $max }
  $script:pmNext = (Get-Date).AddSeconds($(if ($all.Count) { 15 } else { 600 }))
  return $null
}

$script:wAt = [DateTime]::MinValue; $script:wLast = $null
function Get-Watt {
  if (((Get-Date) - $script:wAt).TotalSeconds -lt 1.8) { return $script:wLast }   # alle 2 s reicht: öfter misst HWiNFO auch nicht
  $script:wAt = Get-Date; $script:wLast = $null
  $hw = Get-HwMemory
  if (-not $hw -or $null -eq $hw.cpu) { $g = Get-HwGadget; if ($g -and ($null -ne $g.cpu -or -not $hw)) { $hw = $g } }
  $cpu = $null; $gpu = $null; $via = 'hwinfo'
  if ($hw) { $cpu = $hw.cpu; $gpu = $hw.gpu }
  if ($null -eq $cpu) { $cpu = Get-WindowsCpu; $via = 'windows' }
  $all = Get-WindowsDevice
  $r = @{}
  if ($null -ne $cpu) { $r.wcpu = [math]::Round($cpu, 2) }
  if ($null -ne $gpu) { $r.wgpu = [math]::Round($gpu, 2) }
  if ($null -ne $all -and $all -ge [double]$cpu + [double]$gpu) { $r.watt = [math]::Round($all, 2); $r.wsrc = 'meter'; $r.wvia = 'windows' }
  elseif ($null -ne $cpu) { $r.watt = [math]::Round($cpu + [double]$gpu, 2); $r.wsrc = 'cpu'; $r.wvia = $via }
  else { return $null }
  $script:wLast = $r
  return $r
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
  $pw = $null
  try { $pw = Get-Watt } catch { }   # ohne Messwert geht die Meldung trotzdem raus
  if ($pw) { foreach ($k in $pw.Keys) { $r[$k] = $pw[$k] } }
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
    $r['ver'] = 2   # Stand dieses Agenten (AGENT_VER in agents.py)
    $r['uptime'] = [int]((Get-Date) - $os.LastBootUpTime).TotalSeconds
    $script:staticAt = Get-Date
  }
  $r | ConvertTo-Json -Compress -Depth 4
}

$script:trimAt = Get-Date
$script:lastSend = (Get-Date).AddSeconds(-10)
while ($true) {
  $start = Get-Date
  if (($start - $script:trimAt).TotalSeconds -ge 30) { try { Trim-Memory } catch { }; $script:trimAt = $start }
  try {
    $json = Get-Report
    # mindestens 1 s Abstand zwischen zwei Meldungen (eine langsame Runde darf keine zweite direkt hinterherschicken)
    $wait = 1000.0 - ((Get-Date) - $script:lastSend).TotalMilliseconds
    if ($wait -gt 0) { Start-Sleep -Milliseconds ([int][math]::Min($wait, 1000)) }
    $script:lastSend = Get-Date
    try { Send-Report $json }
    catch {
      # PowerShell verpackt den Fehler (MethodInvocationException) – die eigentliche WebException steckt darin
      $we = $_.Exception
      while ($we -and -not ($we -is [Net.WebException])) { $we = $we.InnerException }
      if ($script:homeNet -and -not $script:lax -and $we -and ($we.Status -eq 'TrustFailure' -or $we.Status -eq 'SecureChannelFailure')) {
        $script:lax = $true; Send-Report $json
      } else { throw }
    }
  } catch { Start-Sleep -Seconds 5 }   # EarnWatch nicht erreichbar: kurz warten statt jede Sekunde zu versuchen
  $rest = 1000 - [int]((Get-Date) - $start).TotalMilliseconds
  if ($rest -gt 50) { Start-Sleep -Milliseconds $rest }
}
