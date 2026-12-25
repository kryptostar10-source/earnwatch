#!/usr/bin/env python3
# EarnWatch-Agent für Linux und Raspberry Pi.
# Meldet jede Sekunde CPU, Arbeitsspeicher, Netzwerk und die Verdienst-Apps an EarnWatch.
# Nur Python-Standardbibliothek. Zugangsdaten stehen in /etc/earnwatch-agent.conf (3 Zeilen: Adresse, ID, Schlüssel).
# Jede Meldung ist mit dem Schlüssel unterschrieben (HMAC-SHA256); der Schlüssel selbst wird nie gesendet.
import hashlib
import hmac
import json
import os
import platform
import re
import secrets
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

CONF = os.environ.get("EW_AGENT_CONF", "/etc/earnwatch-agent.conf")
APPS = __APPS__   # Schlüssel -> Programmnamen
APP_RE = re.compile("|".join(f"(?P<{k}>{v})" for k, v in APPS.items()))
RUNNERS = re.compile(r"^(python|node|java|dotnet|bun|deno)[\d.]*$")   # hier steckt der Name im ersten Argument (z. B. PC_Miner.py)
SKIP_NET = ("lo", "veth", "docker", "br-", "virbr", "tailscale", "zt", "wg", "tun", "cni", "flannel", "kube")
TICK = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
PAGE = os.sysconf("SC_PAGE_SIZE") if hasattr(os, "sysconf") else 4096
CORES = os.cpu_count() or 1


def read(path, default=""):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return default


def load_conf():
    lines = [x.strip() for x in read(CONF).splitlines() if x.strip()]
    if len(lines) < 3:
        sys.exit(f"Konfiguration {CONF} fehlt oder ist unvollständig")
    url, aid, key = lines[:3]
    if not url.startswith(("http://", "https://")):
        sys.exit("Ungültige Adresse in der Konfiguration")
    return url.rstrip("/") + "/api/agent/" + aid, bytes.fromhex(key)


def cpu_times():
    f = read("/proc/stat").split("\n", 1)[0].split()[1:]
    v = [int(x) for x in f[:8]] if f else [0] * 8
    idle = v[3] + (v[4] if len(v) > 4 else 0)
    return sum(v), idle


def mem():
    m = {}
    for line in read("/proc/meminfo").splitlines():
        k, _, rest = line.partition(":")
        try:
            m[k] = int(rest.split()[0]) * 1024
        except (IndexError, ValueError):
            pass
    total = m.get("MemTotal", 0)
    avail = m.get("MemAvailable", m.get("MemFree", 0) + m.get("Cached", 0))
    return max(total - avail, 0), total


def net():
    rx = tx = 0
    for line in read("/proc/net/dev").splitlines()[2:]:
        name, _, rest = line.partition(":")
        name = name.strip()
        if not name or name.startswith(SKIP_NET):
            continue
        f = rest.split()
        if len(f) >= 9:
            rx += int(f[0])
            tx += int(f[8])
    return rx, tx


def static_info():
    osname = ""
    for line in read("/etc/os-release").splitlines():
        if line.startswith("PRETTY_NAME="):
            osname = line.split("=", 1)[1].strip().strip('"')
    model = read("/proc/device-tree/model").strip("\x00\n ")
    cpu = ""
    for line in read("/proc/cpuinfo").splitlines():
        k, _, v = line.partition(":")
        if k.strip() in ("model name", "Model", "Hardware") and v.strip():
            cpu = v.strip()
            if k.strip() == "model name":
                break
    if model and "Raspberry" in model:
        cpu = model
    return {"host": socket.gethostname()[:40], "os": (osname or platform.platform())[:60],
            "cpu_name": (cpu or platform.machine())[:60], "cores": CORES, "pi": "Raspberry" in model}


def uptime():
    try:
        return int(float(read("/proc/uptime").split()[0]))
    except (IndexError, ValueError):
        return 0


class Apps:
    """CPU und Arbeitsspeicher der Verdienst-Apps (auch in Docker-Containern sichtbar)."""
    def __init__(self):
        self.prev, self.t = {}, None

    def scan(self):
        now = time.monotonic()
        cur, out = {}, {}
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            comm = read(f"/proc/{pid}/comm").strip().lower()
            m = APP_RE.search(comm)
            if not m:
                args = read(f"/proc/{pid}/cmdline").lower().split("\x00")
                name = args[0].rsplit("/", 1)[-1]
                if RUNNERS.match(name):
                    name = next((a for a in args[1:] if a and not a.startswith("-")), "").rsplit("/", 1)[-1]
                    name = re.sub(r"\.(py|js|mjs|jar|dll)$", "", name)
                m = APP_RE.search(name)
            key = m.lastgroup if m else None
            if not key:
                continue
            st = read(f"/proc/{pid}/stat").rsplit(")", 1)[-1].split()
            sm = read(f"/proc/{pid}/statm").split()
            try:
                ticks = int(st[11]) + int(st[12])
                rss = int(sm[1]) * PAGE
            except (IndexError, ValueError):
                continue
            cur[pid] = ticks
            a = out.setdefault(key, {"k": key, "cpu": 0.0, "mem": 0, "n": 0})
            a["mem"] += rss
            a["n"] += 1
            if self.t is not None and pid in self.prev:
                a["cpu"] += max(ticks - self.prev[pid], 0) / TICK / max(now - self.t, 0.5) / CORES * 100
        self.prev, self.t = cur, now
        for a in out.values():
            a["cpu"] = round(min(a["cpu"], 100.0), 2)
        return list(out.values())[:40]


class Rapl:
    """Gemessener Verbrauch des Prozessors (Energiezähler von Intel/AMD, derselbe Wert wie „CPU Package Power“ in HWiNFO).
    Der Dienst macht die Zähler beim Start für den Agenten lesbar. Gibt es keine, schätzt EarnWatch aus der CPU-Last."""
    BASE = "/sys/class/powercap"

    def __init__(self):
        self.last = {}
        try:
            names = [n for n in os.listdir(self.BASE) if n.startswith("intel-rapl:") and n.count(":") == 1]
        except OSError:
            names = []
        self.files = [f"{self.BASE}/{n}/energy_uj" for n in names if read(f"{self.BASE}/{n}/name").startswith("package")]

    def watt(self):
        total, ok = 0.0, bool(self.files)
        for f in self.files:
            try:
                e, t = int(read(f, "x").strip()), time.monotonic()
            except ValueError:
                return None                          # nicht lesbar
            old, self.last[f] = self.last.get(f), (e, t)
            if old and t > old[1] and e >= old[0]:
                total += (e - old[0]) / 1e6 / (t - old[1])
            else:
                ok = False                           # erste Runde oder Zähler übergelaufen: diese Runde nicht zählen
        return round(total, 2) if ok else None


def home_net(url):
    """Selbst signierte Zertifikate nur im Heimnetz oder über Tailscale hinnehmen – nie bei Internet-Adressen."""
    import ipaddress
    host = urllib.parse.urlsplit(url).hostname or ""
    if "." not in host and ":" not in host or host.endswith((".local", ".lan", ".home", ".internal", ".ts.net")):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip in ipaddress.ip_network("100.64.0.0/10")


def send(url, key, body, ctx):
    ts, nonce = str(int(time.time())), secrets.token_hex(12)
    sig = hmac.new(key, f"{ts}|{nonce}|{hashlib.sha256(body).hexdigest()}".encode(), hashlib.sha256).hexdigest()
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Content-Type": "application/json", "X-EW-Ts": ts, "X-EW-Nonce": nonce, "X-EW-Sig": sig,
        "User-Agent": "EarnWatch-Agent/linux"})
    with urllib.request.urlopen(req, timeout=8, context=ctx) as r:
        return r.status


def main():
    url, key = load_conf()
    ctx = ssl.create_default_context() if url.startswith("https") else None
    info, apps, rapl = static_info(), Apps(), Rapl()
    prev_cpu = cpu_times()
    n = 0
    app_list = []
    time.sleep(1)
    while True:
        start = time.monotonic()
        tot, idle = cpu_times()
        dt, di = tot - prev_cpu[0], idle - prev_cpu[1]
        prev_cpu = (tot, idle)
        used, total = mem()
        rx, tx = net()
        d = {"cpu": round(100 * (1 - di / dt), 1) if dt > 0 else 0.0, "mem_used": used, "mem_total": total, "rx": rx, "tx": tx}
        if n % 5 == 0:                       # Apps alle 5 Sekunden (schont kleine Geräte wie den Raspberry Pi)
            app_list = apps.scan()
        d["apps"] = app_list
        w = rapl.watt()
        if w is not None and 0 < w < 1000:
            d["watt"], d["wsrc"] = w, "cpu"
        if n % 60 == 0:
            d.update({k: v for k, v in info.items() if k != "pi"}, uptime=uptime(), ver=__VER__)
            if info["pi"]:
                d["wdef"] = [2.7, 6.4]       # typischer Verbrauch Raspberry Pi 4/5 (Leerlauf, Volllast)
        body = json.dumps(d, separators=(",", ":")).encode()
        try:
            send(url, key, body, ctx)
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            if isinstance(getattr(e, "reason", e), ssl.SSLCertVerificationError) and home_net(url):
                # Selbst signiertes Zertifikat im Heimnetz: Inhalt ist trotzdem durch die Unterschrift geschützt
                ctx = ssl._create_unverified_context()
            else:
                time.sleep(4)
        n += 1
        time.sleep(max(0.0, 1.0 - (time.monotonic() - start)))


if __name__ == "__main__":
    main()
