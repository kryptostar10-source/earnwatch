"""Programmsperre: Nach dem Start kann der EarnWatch-Prozess keine anderen Programme mehr ausführen.

Der Linux-Kernel (seccomp) lehnt execve/execveat für alle Threads dieses Prozesses ab, dazu ptrace & Co.
Selbst wenn jemand eine Lücke fände, ließe sich darüber keine heruntergeladene Datei und keine Shell starten.
Die Sperre lässt sich bis zum Neustart nicht mehr aufheben. EarnWatch selbst startet nie andere Programme.
Healthcheck, Backup und Container-Wächter laufen als eigene Prozesse (docker exec) und sind nicht betroffen.
"""
from __future__ import annotations

import ctypes
import errno
import logging
import platform
import struct
import sys

log = logging.getLogger("earnwatch")

# Je Prozessor: Kennung, Nummer von seccomp() und gesperrte Systemaufrufe:
# execve, execveat, ptrace, process_vm_readv, process_vm_writev
_ARCH = {
    "x86_64": (0xC000003E, 317, (59, 322, 101, 310, 311)),
    "aarch64": (0xC00000B7, 277, (221, 281, 117, 270, 271)),
}
_PR_SET_NO_NEW_PRIVS = 38
_SET_MODE_FILTER, _FLAG_TSYNC = 1, 1
_LD, _JEQ, _JGE, _RET = 0x20, 0x15, 0x35, 0x06
_ALLOW = 0x7FFF0000
_DENY = 0x00050000 | errno.EPERM


class _Prog(ctypes.Structure):
    _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_void_p)]


def _filter(arch: int, blocked: tuple[int, ...], x86: bool) -> bytes:
    n = len(blocked) + (1 if x86 else 0)
    ins = [(_LD, 0, 0, 4), (_JEQ, 0, n + 2, arch),   # andere Prozessor-Art (32 Bit) -> ablehnen
           (_LD, 0, 0, 0)]
    left = n
    if x86:                                           # x32-Aufrufe wären sonst ein Umweg
        ins.append((_JGE, left, 0, 0x40000000))
        left -= 1
    for nr in blocked:
        ins.append((_JEQ, left, 0, nr))
        left -= 1
    ins += [(_RET, 0, 0, _ALLOW), (_RET, 0, 0, _DENY)]
    return b"".join(struct.pack("=HBBI", *i) for i in ins)


def activate() -> bool:
    """Sperre einschalten. Geht es nicht (kein Linux, anderer Prozessor), läuft EarnWatch ohne sie weiter."""
    spec = _ARCH.get(platform.machine()) if sys.platform == "linux" and sys.maxsize > 2**32 else None
    if not spec:
        log.warning("Programmsperre auf diesem System nicht verfügbar")
        return False
    arch, nr_seccomp, blocked = spec
    try:
        libc = ctypes.CDLL(None, use_errno=True)
        code = _filter(arch, blocked, platform.machine() == "x86_64")
        buf = ctypes.create_string_buffer(code, len(code))
        prog = _Prog(len(code) // 8, ctypes.addressof(buf))
        ul = ctypes.c_ulong
        if libc.prctl(_PR_SET_NO_NEW_PRIVS, ul(1), ul(0), ul(0), ul(0)) != 0:
            raise OSError(ctypes.get_errno(), "prctl")
        libc.syscall.restype = ctypes.c_long
        if libc.syscall(ctypes.c_long(nr_seccomp), ul(_SET_MODE_FILTER), ul(_FLAG_TSYNC), ctypes.byref(prog)) != 0:
            raise OSError(ctypes.get_errno(), "seccomp")
    except (OSError, AttributeError) as e:
        log.warning("Programmsperre konnte nicht eingeschaltet werden (%s)", type(e).__name__)
        return False
    log.info("Programmsperre aktiv: EarnWatch kann keine anderen Programme starten")
    return True
