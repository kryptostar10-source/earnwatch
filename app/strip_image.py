"""Läuft einmal beim Bau des Images (siehe Dockerfile) und entfernt alles, was EarnWatch nicht braucht,
Schadsoftware aber helfen würde. Die Paketliste (/var/lib/dpkg) bleibt für den Sicherheits-Scan erhalten."""
import os
import shutil
import stat
from pathlib import Path

NAMES = ("sh", "dash", "bash", "rbash", "perl", "perl5*", "apt", "apt-*", "dpkg", "dpkg-*", "pip", "pip3*")
n = 0
for d in ("/bin", "/sbin", "/usr/bin", "/usr/sbin", "/usr/local/bin"):
    for pat in NAMES:
        for f in Path(d).glob(pat):
            f.unlink(missing_ok=True)
            n += 1
for p in Path("/usr/local/lib").glob("python3*/ensurepip"):
    shutil.rmtree(p)
# Programme mit Sonderrechten (setuid/setgid), z. B. su, mount, passwd
dev = os.stat("/").st_dev
for root, dirs, files in os.walk("/"):
    dirs[:] = [x for x in dirs if os.lstat(os.path.join(root, x)).st_dev == dev]
    for f in files:
        p = os.path.join(root, f)
        st = os.lstat(p)
        if stat.S_ISREG(st.st_mode) and st.st_mode & (stat.S_ISUID | stat.S_ISGID):
            os.unlink(p)
            n += 1
os.unlink(__file__)
print(f"{n} Programme entfernt")
