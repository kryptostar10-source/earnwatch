"""Prüft die Mess-Programme (Agenten) auf einem echten Windows bzw. Linux – läuft bei GitHub, siehe agent-test.yml.

Startet EarnWatch, richtet den Agenten mit genau dem Befehl ein, den die Oberfläche anzeigt, und schaut nach, was
ankommt: Strom gemessen oder geschätzt, Werte aus einem nachgestellten HWiNFO, Update von einem älteren Stand.
Aufruf:  python tests/agent_test.py [alte-agenten-vorlage]
"""
import http.cookiejar
import json
import mmap
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp())
os.environ.update(EW_DATA_DIR=str(TMP / "data"), EW_SECURE_COOKIES="false", EW_SETUP_TOKEN="nur-fuer-den-test")
sys.path.insert(0, str(ROOT / "app"))
from earnwatch import agents, db  # noqa: E402

WIN = os.name == "nt"
BASE = "http://127.0.0.1:8080"
web = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def get(path, form=None):
    data = urllib.parse.urlencode(form).encode() if form else None
    with web.open(BASE + path, data, timeout=30) as r:
        return r.read().decode()


def login():
    csrf = lambda html: re.search(r'name="csrf" value="([^"]+)"', html).group(1)  # noqa: E731
    who = {"username": "tester", "password": "Testpasswort12345"}
    get("/setup", {"csrf": csrf(get("/setup")), "token": "nur-fuer-den-test", "password2": who["password"], **who})
    get("/login", {"csrf": csrf(get("/login")), **who})


def pc(aid):
    return json.loads(get(f"/api/pcs/{aid}"))


def wait(aid, what, test, secs=60):
    """Wartet, bis die Angaben des Rechners passen – sonst Abbruch mit den letzten Werten."""
    end, d = time.time() + secs, {}
    while time.time() < end:
        d = pc(aid)
        if test(d):
            print(f"ok    {what}: {d['wlabel']}, zusammen {d['wtotal']}, Prozessor {d['wcpu']}, Grafik {d['wgpu']}", flush=True)
            return d
        time.sleep(1)
    raise SystemExit(f"FEHLER {what}: {json.dumps({k: v for k, v in d.items() if k != 'apps'}, ensure_ascii=False)}")


def stays(aid, what, test, secs):
    end = time.time() + secs
    while time.time() < end:
        d = pc(aid)
        if not test(d):
            raise SystemExit(f"FEHLER {what}: {d['wlabel']} {d['wcpu']}")
        time.sleep(1)
    print(f"ok    {what}", flush=True)


def estimated(d):
    return d["online"] and d["wmode"] == "est"


def shows(cpu, gpu=None, label="gemessen · HWiNFO"):
    return lambda d: d["online"] and (d["wlabel"], d["wcpu"], d["wgpu"]) == (label, cpu, gpu)


def running(aid, want, secs=40):
    """Genau diese Apps müssen erkannt werden – nicht mehr und nicht weniger."""
    end, got = time.time() + secs, set()
    while time.time() < end:
        got = {a["k"] for a in pc(aid)["apps"] if a["running"]}
        if got == want:
            print(f"ok    {len(got)} Apps erkannt", flush=True)
            return
        time.sleep(1)
    raise SystemExit(f"FEHLER Apps: fehlen {sorted(want - got)}, zu viel {sorted(got - want)}")


# Programmname -> App; None = darf nicht erkannt werden (heißt nur ähnlich)
PROGRAMS = {"Honeygain": "honeygain", "Traffmonetizer": "traffmonetizer", "Repocket": "repocket", "psclient": "packetstream",
            "ProxyLite.Windows": "proxylite", "proxybase-cli": "proxybasexyz", "storagenode": "storj", "myst": "mysterium",
            "Salad": "salad", "unMineable": "unmineable", "Kryptex": "kryptex", "xmrig": "xmrig", "SRBMiner-MULTI": "srbminer",
            "Theta Edge Node": "theta", "hostd": "sia", "uprock": "uprock", "yagna": "golem", "fluxd": "flux",
            "flux": None, "SentinelAgent": None, "arduino-cli": None, "mystery": None, "vmware-hostd": None}


# ---------------------------------------------------------------- Windows
def powershell(code, check=True):
    f = TMP / "block.ps1"
    f.write_text(code, encoding="utf-8-sig")
    r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(f)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    if check and (r.returncode or r.stderr.strip()):
        raise SystemExit(f"FEHLER PowerShell: {r.returncode}\n{r.stdout}\n{r.stderr}")
    return r.stdout.strip()


def agent_processes():
    return powershell("@(Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | Where-Object CommandLine -like '*EarnWatchAgent*').Count")


def hwinfo_memory(watt):
    """Speicherbereich wie von HWiNFO (Shared Memory) mit einem Prozessor-Wert."""
    text = lambda s, n: s.encode().ljust(n, b"\0")  # noqa: E731
    sensor = (struct.pack("<II", 1, 0) + text("CPU [#0]: Intel Core i5-6500T: Enhanced", 128) * 2).ljust(392, b"\0")
    rows = b""
    for kind, label, unit, v in ((1, "CPU Package", "C", 51.0), (5, "IA Cores Power", "W", 5.5), (5, "CPU Package Power", "W", watt)):
        rows += (struct.pack("<III", kind, 0, 1) + text(label, 128) * 2 + text(unit, 16) + struct.pack("<dddd", v, v, v, v)).ljust(460, b"\0")
    head = b"HWiS" + struct.pack("<IIqIIIIIII", 2, 1, int(time.time()), 48, 392, 1, 48 + 392, 460, 3, 2000)
    mem = mmap.mmap(-1, 65536, tagname="Global\\HWiNFO_SENS_SM2")
    mem.write(head + sensor + rows)
    return mem


def windows(old_template):
    import winreg
    # Genau hier lag der Fehler: Der Agent fragte nach Zählern, die es auf keinem Windows gibt
    names = sorted(set(re.findall(r"\bWin32_\w+", agents._TPL.read_text(encoding="utf-8"))))
    missing = powershell("\n".join(f"if (-not (Get-CimClass -ClassName {n} -ErrorAction SilentlyContinue)) {{ '{n}' }}" for n in names))
    if missing:
        raise SystemExit(f"FEHLER: Diese Windows-Klassen gibt es nicht: {missing}")
    print(f"ok    alle {len(names)} Windows-Klassen vorhanden", flush=True)

    aid, key = agents.create("Test-PC", "windows")
    folder = Path(os.environ["LOCALAPPDATA"]) / "EarnWatchAgent"
    if old_template:   # zuerst der alte Stand, dann das Update
        new = agents._TPL
        agents._TPL = Path(old_template)
        print(powershell(agents.windows_install(BASE, aid, key)))
        agents._TPL = new
        wait(aid, "alter Agent meldet sich", lambda d: d["online"] and d["outdated"], 90)
        if 'id="update"' not in get(f"/pc/{aid}"):
            raise SystemExit("FEHLER: Die Seite bietet das Update nicht an")
        time.sleep(20)   # irgendwann mitten in der Minute aktualisieren
        print(powershell(agents.windows_update()))
        wait(aid, "nach dem Update", lambda d: d["online"] and not d["outdated"], 90)
        if 'id="update"' in get(f"/pc/{aid}"):
            raise SystemExit("FEHLER: Der Update-Hinweis bleibt stehen")
        if BASE not in (folder / "agent.ps1").read_text(encoding="utf-8-sig") or key not in (folder / "agent.ps1").read_text(encoding="utf-8-sig"):
            raise SystemExit("FEHLER: Adresse oder Schlüssel nicht übernommen")
    else:
        print(powershell(agents.windows_install(BASE, aid, key)))
    wait(aid, "ohne HWiNFO", estimated, 90)
    if (n := agent_processes()) != "1":
        raise SystemExit(f"FEHLER: {n} Agenten laufen")

    # HWiNFO-Gadget: Werte stehen in der Registrierung (deutsch mit Komma, englisch mit Punkt)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\HWiNFO64\VSB") as k:
        def put(i, sensor, label, value, unit="W"):
            for n, v in (("Sensor", sensor), ("Label", label), ("Value", f"{value} {unit}"), ("ValueRaw", value), ("Color", "")):
                winreg.SetValueEx(k, f"{n}{i}", 0, winreg.REG_SZ, v)
        cpu = "CPU [#0]: Intel Core i5-6500T: Erweitert"
        put(0, cpu, "IA-Kerne Leistungsaufnahme", "5,512")
        put(1, cpu, "CPU-Gesamt-Leistungsaufnahme", "9,812")
        put(2, cpu, "CPU-Gehäuse", "51", "°C")
        put(3, "GPU [#1]: NVIDIA GeForce RTX 3060: ASUS", "GPU Power", "45.310")
        stays(aid, "HWiNFO aus: alte Werte zählen nicht", estimated, 18)
        fake = TMP / "HWiNFO64.exe"
        shutil.copy(Path(os.environ["SystemRoot"]) / "System32" / "PING.EXE", fake)
        proc = subprocess.Popen([str(fake), "-n", "900", "127.0.0.1"], stdout=subprocess.DEVNULL)
        d = wait(aid, "HWiNFO-Gadget", shows("9,8 W", "45,3 W"))
        if d["wtotal"] != "59,1 W":   # 9,812 + 45,31 + 4 Rest
            raise SystemExit(f"FEHLER Summe: {d['wtotal']}")
        put(1, cpu, "CPU Package Power", "21.460")
        winreg.DeleteValue(k, "Label3")
        wait(aid, "geänderte Werte", shows("21,5 W"))
        mem = hwinfo_memory(12.52)
        wait(aid, "HWiNFO Shared Memory hat Vorrang", shows("12,5 W"))
        mem.close()
        wait(aid, "Shared Memory abgelaufen, Gadget übernimmt", shows("21,5 W"))
        proc.kill()
    wait(aid, "HWiNFO beendet", estimated)
    cost = powershell("$p = Get-CimInstance Win32_Process -Filter \"Name='powershell.exe'\" | Where-Object CommandLine -like '*EarnWatchAgent*'\n"
                      "$a = (Get-Process -Id $p.ProcessId).TotalProcessorTime.TotalMilliseconds; Start-Sleep 30\n"
                      "$b = Get-Process -Id $p.ProcessId; '{0:N0} ms Rechenzeit in 30 s, {1:N0} MB Arbeitsspeicher' -f ($b.TotalProcessorTime.TotalMilliseconds - $a), ($b.WorkingSet64 / 1MB)")
    print("info  Agent braucht", cost, flush=True)

    # Alle Apps gleichzeitig, dazu Programme, die nur ähnlich heißen
    fakes = []
    for name in PROGRAMS:
        shutil.copy(Path(os.environ["SystemRoot"]) / "System32" / "PING.EXE", TMP / f"{name}.exe")
        fakes.append(subprocess.Popen([str(TMP / f"{name}.exe"), "-n", "900", "127.0.0.1"], stdout=subprocess.DEVNULL))
    running(aid, {k for k in PROGRAMS.values() if k})
    for f in fakes:
        f.kill()
    running(aid, set())

    # Windows Defender: hat frühere Fassungen fälschlich als Schadsoftware gemeldet
    for name, code in (("install.ps1", agents.windows_install(BASE, aid, key)), ("update.ps1", agents.windows_update())):
        (folder / name).write_text(code, encoding="utf-8-sig")
    scanner = sorted(Path(os.environ["ProgramData"]).glob("Microsoft/Windows Defender/Platform/*/MpCmdRun.exe"))[-1]
    subprocess.run([str(scanner), "-SignatureUpdate"], capture_output=True, timeout=600)
    r = subprocess.run([str(scanner), "-Scan", "-ScanType", "3", "-File", str(folder), "-DisableRemediation"], capture_output=True, text=True, timeout=600)
    found = powershell("Get-MpThreatDetection | ForEach-Object { $_.Resources }", check=False)
    if r.returncode or "EarnWatch" in found:
        raise SystemExit(f"FEHLER Defender: {r.returncode}\n{r.stdout}\n{found}")
    print("ok    Windows Defender:", r.stdout.strip().splitlines()[-1], flush=True)

    # Frisch einrichten, wie bei einem neuen Rechner
    aid2, key2 = agents.create("Neuer PC", "windows")
    print(powershell(agents.windows_install(BASE, aid2, key2)))
    wait(aid2, "neu eingerichtet", lambda d: estimated(d) and not d["outdated"], 90)

    powershell(agents.WINDOWS_UNINSTALL)
    if folder.exists() or agent_processes() != "0":
        raise SystemExit("FEHLER: Entfernen hat nicht geklappt")
    print("ok    entfernt", flush=True)


# ---------------------------------------------------------------- Linux
def bash(code):
    r = subprocess.run(["bash", "-c", code], capture_output=True, text=True, timeout=120)
    if r.returncode:
        raise SystemExit(f"FEHLER bash: {r.returncode}\n{r.stdout}\n{r.stderr}")
    return r.stdout.strip()


def linux():
    aid, key = agents.create("Test-Server", "linux")
    print(bash(agents.linux_install(BASE, aid, key)))
    wait(aid, "ohne Energiezähler (virtuelle Maschine)", estimated)
    # Energiezähler wie bei einem echten Intel/AMD-Prozessor: darf nur root lesen, 12,5 Joule pro Sekunde
    bash("""sudo mkdir -p /opt/rapl/intel-rapl:0 /opt/rapl/intel-rapl:0:0 && echo package-0 | sudo tee /opt/rapl/intel-rapl:0/name >/dev/null
      echo core | sudo tee /opt/rapl/intel-rapl:0:0/name >/dev/null; echo 1 | sudo tee /opt/rapl/intel-rapl:0/energy_uj >/dev/null
      sudo chmod 400 /opt/rapl/intel-rapl:0/energy_uj && sudo mount --bind /opt/rapl /sys/class/powercap
      sudo sed -i 's/ver=[0-9]*)/ver=1)/' /opt/earnwatch-agent/agent.py && sudo systemctl restart earnwatch-agent""")
    counter = subprocess.Popen(["sudo", "python3", "-c", "import time\nt=time.monotonic()\nwhile True:\n"
                                " open('/opt/rapl/intel-rapl:0/energy_uj','r+').write(str(int(1e6+(time.monotonic()-t)*12.5e6))); time.sleep(.02)"])
    wait(aid, "älterer Stand", lambda d: d["online"] and d["outdated"])
    time.sleep(20)
    print(bash(agents.linux_update()))
    wait(aid, "nach dem Update gemessen", lambda d: d["online"] and not d["outdated"] and d["wlabel"] == "gemessen · Prozessor"
         and 12 <= float(d["wcpu"].split()[0].replace(",", ".")) <= 13)
    rights = bash("stat -c '%a %G' /opt/rapl/intel-rapl:0/energy_uj; systemctl show earnwatch-agent -p User --value")
    if rights.split() != ["440", "earnwatch-agent", "earnwatch-agent"]:
        raise SystemExit(f"FEHLER Rechte: {rights}")
    print("ok    läuft ohne Root-Rechte, nur der Agent darf den Zähler lesen", flush=True)
    counter.kill()
    # Apps und Programme, die nur ähnlich heißen; Duino-Coin läuft als Python-Skript
    fakes = []
    for name in PROGRAMS:
        shutil.copy(shutil.which("tail"), TMP / name)
        fakes.append(subprocess.Popen([str(TMP / name), "-f", "/dev/null"]))
    (TMP / "PC_Miner.py").write_text("import time; time.sleep(900)")
    (TMP / "honeygain.log").write_text("")
    fakes += [subprocess.Popen(["python3", str(TMP / "PC_Miner.py")]), subprocess.Popen(["tail", "-f", str(TMP / "honeygain.log")], stderr=subprocess.DEVNULL)]
    running(aid, {k for k in PROGRAMS.values() if k} | {"duinocoin"})
    for f in fakes:
        f.kill()
        f.wait()
    running(aid, set())
    bash(agents.LINUX_UNINSTALL + "; sudo umount /sys/class/powercap")


if __name__ == "__main__":
    db.init()
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "earnwatch.main:app", "--port", "8080", "--log-level", "warning"], cwd=ROOT / "app")
    try:
        for _ in range(60):
            try:
                get("/healthz")
                break
            except OSError:
                time.sleep(1)
        login()
        windows(sys.argv[1] if len(sys.argv) > 1 else None) if WIN else linux()
        print("Alles in Ordnung.")
    finally:
        server.kill()
