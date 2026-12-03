"""Plattformabhängiges an einer Stelle: Blender-Suche, Prozessliste, GPU-Wahl, Schrift, Job-Datei."""
import atexit
import ctypes
import glob
import json
import math
import os
import platform
import re
import shutil
import signal
import struct
import subprocess
import sys
import threading
import time
import warnings

GPU_REIHENFOLGE = ("METAL", "OPTIX", "CUDA", "HIP", "ONEAPI")


MIN_BLENDER = (5, 3)
BLENDER_ENV = "BINDIFY_BLENDER"


def _version(pfad):
    zahlen = re.findall(r"\d+", os.path.basename(os.path.dirname(pfad)))
    return tuple(int(z) for z in zahlen)


def _app_version(pfad):
    """Version aus dem ``Blender 5.3.app``-Namen (macOS) im Pfad; ohne Zahl ()."""
    app = next((t for t in pfad.split(os.sep) if t.endswith(".app")), "")
    return tuple(int(z) for z in re.findall(r"\d+", app))


def find_blender(system=None, env=None, home=None):
    """Pfad zur Blender-Programmdatei oder "". Vorrang hat die Umgebungsvariable ``BINDIFY_BLENDER`` (Pfad zur
    Programmdatei). macOS: /Applications, dann ~/Applications (``Blender.app``, sonst die neueste ``Blender *.app``;
    Finder-Start hat keinen Shell-PATH); Windows: neueste Version unter %ProgramFiles%\\Blender Foundation\\Blender *;
    sonst PATH."""
    system = system or platform.system()
    env = os.environ if env is None else env
    vorgabe = env.get(BLENDER_ENV)
    if vorgabe:
        if os.path.isfile(vorgabe):
            return vorgabe
        _einmal_warnen(f"{BLENDER_ENV} zeigt auf keine Datei ({vorgabe}); die automatische Suche gilt.")
    if system == "Darwin":
        home = home or os.path.expanduser("~")
        for basis in ("/Applications", os.path.join(home, "Applications")):
            versioniert = sorted(glob.glob(os.path.join(glob.escape(basis), "Blender*.app", "Contents", "MacOS", "Blender")),
                                 key=_app_version, reverse=True)
            for mac in (os.path.join(basis, "Blender.app", "Contents", "MacOS", "Blender"), *versioniert):
                if os.path.exists(mac):
                    return mac
    elif system == "Windows":
        basis = env.get("ProgramFiles") or r"C:\Program Files"
        treffer = glob.glob(os.path.join(glob.escape(basis), "Blender Foundation", "Blender *", "blender.exe"))
        if treffer:
            return max(treffer, key=_version)
    return shutil.which("blender") or ""


_GEWARNT = set()
_VERSIONEN = {}      # Blender-Pfad -> (Haupt, Neben) oder None; je Prozess nur einmal erfragt


def _einmal_warnen(text):
    if text not in _GEWARNT:
        _GEWARNT.add(text)
        warnings.warn(text, RuntimeWarning, stacklevel=3)


def blender_version(blender):
    """(Haupt, Neben) aus ``blender --version`` oder None (nicht lesbar). Je Pfad einmal erfragt."""
    if blender not in _VERSIONEN:
        try:
            extra = {"creationflags": _OHNE_FENSTER} if platform.system() == "Windows" else {}
            ausgabe = subprocess.run([blender, "--version"], capture_output=True, text=True, timeout=30,
                                     errors="replace", **extra).stdout
            treffer = re.search(r"Blender\s+(\d+)\.(\d+)", ausgabe)
            _VERSIONEN[blender] = (int(treffer[1]), int(treffer[2])) if treffer else None
        except (OSError, subprocess.SubprocessError):
            _VERSIONEN[blender] = None
    return _VERSIONEN[blender]


def blender_version_pruefen(blender):
    """Einmalige Warnung (``RuntimeWarning``), wenn Blender älter als ``MIN_BLENDER`` ist (die Szene braucht 5.3)."""
    v = blender_version(blender)
    if v is not None and v < MIN_BLENDER:
        _einmal_warnen(f"Blender {v[0]}.{v[1]} gefunden, Bindify braucht {MIN_BLENDER[0]}.{MIN_BLENDER[1]} oder neuer: "
                       f"Der Render kann fehlschlagen oder anders aussehen.")


TEMPOS = ("leise", "normal", "schnell")
TEMPO = "normal"          # gilt für jeden Blender-Start; die Oberfläche und --tempo setzen es (tempo_setzen)
_IDLE, _UNTER_NORMAL, _OHNE_FENSTER = 0x40, 0x4000, 0x08000000      # Windows-Prozess-Flags (ohne Windows nutzbar)


def tempo_setzen(tempo):
    """Tempo für alle folgenden Blender-Starts; ValueError bei Unbekanntem."""
    global TEMPO
    if tempo not in TEMPOS:
        raise ValueError(f"Render-Tempo „{tempo}“ unbekannt (erlaubt: {', '.join(TEMPOS)})")
    TEMPO = tempo
    if tempo == "leise":
        _sigterm_einrichten()       # läuft im Hauptthread (CLI, Oberfläche); die Takt-Threads selbst dürfen es nicht


def effizienzkerne():
    """Anzahl der Effizienzkerne (Apple Silicon, ``hw.perflevel1``) oder None (Intel-Mac, kein sysctl)."""
    try:
        out = subprocess.run(["sysctl", "-n", "hw.perflevel1.logicalcpu"], capture_output=True, text=True, timeout=5).stdout
        return int(out.strip())
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def tempo_start(tempo, system=None, kerne=None, effizienz=None):
    """(Kommando-Vorsatz, Blender-Argumente, Popen-Argumente) für das Render-Tempo.
    leise: macOS ``taskpolicy -b`` (Hintergrund-QoS: nur Effizienzkerne) und ``-t`` = Effizienzkerne (Standard 2);
    Windows Leerlauf-Priorität, Linux ``nice -n 19``, beide mit halben Kernen. normal: alle Threads, aber unter der
    Oberfläche (``nice -n 10`` bzw. unter normal). schnell: unverändert.
    ``creationflags`` enthält nur die Priorität; ``blender_popen`` ergänzt „kein Konsolenfenster“."""
    if tempo not in TEMPOS:
        raise ValueError(f"Render-Tempo „{tempo}“ unbekannt (erlaubt: {', '.join(TEMPOS)})")
    system = system or platform.system()
    if tempo == "schnell":
        return [], [], {}
    windows = system == "Windows"
    if tempo == "normal":
        return ([], [], {"creationflags": _UNTER_NORMAL}) if windows else (["nice", "-n", "10"], [], {})
    if system == "Darwin":
        threads = effizienz if effizienz is not None else effizienzkerne()
        return ["taskpolicy", "-b"], ["-t", str(threads if threads and threads > 0 else 2)], {}
    halbe = str(max(1, (kerne or os.cpu_count() or 2) // 2))
    if windows:
        return [], ["-t", halbe], {"creationflags": _IDLE}
    return ["nice", "-n", "19"], ["-t", halbe], {}


_NICE = {"normal": 10, "schnell": 0}       # nice-Wert je Tempo wie bei ``tempo_start`` (leise: Linux 19, macOS nur QoS)


def tempo_laufend(pid, tempo=None, system=None):
    """Tempo eines schon laufenden eigenen Prozesses ändern: macOS-QoS (``taskpolicy -b -p`` an, ``-B -p`` aus) und
    nice-Wert (``os.setpriority`` wie ``renice``). True, wenn das neue Tempo sofort voll gilt. False, wenn ein Teil erst
    beim nächsten Blender-Start gilt: eine höhere Priorität (kleinerer nice-Wert, z. B. Normal → Schnell) darf nur
    root setzen; unter Windows ändert sich der laufende Prozess gar nicht. Die Thread-Zahl (``-t``) ändert sich nie
    mehr, sie gilt immer erst für den nächsten Blender-Start."""
    tempo, system = tempo or TEMPO, system or platform.system()
    if system == "Windows":
        return False
    ok = True
    if system == "Darwin":
        try:
            subprocess.run(["taskpolicy", "-b" if tempo == "leise" else "-B", "-p", str(pid)],
                           capture_output=True, timeout=5, check=True)
        except (OSError, subprocess.SubprocessError):
            ok = False
    nice = 19 if tempo == "leise" and system != "Darwin" else _NICE.get(tempo)
    if nice is not None:
        try:
            os.setpriority(os.PRIO_PROCESS, pid, nice)
        except OSError:                     # PermissionError: Priorität erhöhen nur mit root; Prozess schon weg
            ok = False
    return ok


# ------------------------------------------------------------------ Lüfter lesen (macOS, AppleSMC über IOKit, ohne root)
class _Vers(ctypes.Structure):
    _fields_ = [("major", ctypes.c_char), ("minor", ctypes.c_char), ("build", ctypes.c_char), ("reserved", ctypes.c_char),
                ("release", ctypes.c_uint16)]


class _PLimit(ctypes.Structure):
    _fields_ = [("version", ctypes.c_uint16), ("length", ctypes.c_uint16), ("cpu", ctypes.c_uint32),
                ("gpu", ctypes.c_uint32), ("mem", ctypes.c_uint32)]


class _KeyInfo(ctypes.Structure):
    _fields_ = [("data_size", ctypes.c_uint32), ("data_type", ctypes.c_uint32), ("attr", ctypes.c_char)]


class _SMCKeyData(ctypes.Structure):
    """``SMCKeyData_t`` aus smcFanControl (80 Byte); data8 9 = Schlüsselinfo, 5 = Bytes lesen."""
    _fields_ = [("key", ctypes.c_uint32), ("vers", _Vers), ("p_limit", _PLimit), ("key_info", _KeyInfo),
                ("result", ctypes.c_uint8), ("status", ctypes.c_uint8), ("data8", ctypes.c_uint8),
                ("data32", ctypes.c_uint32), ("bytes", ctypes.c_uint8 * 32)]


def _smc_wert(typ, daten):
    """Zahl aus SMC-Bytes: ``flt `` = Float (little-endian, Apple Silicon), ``ui8 `` = Byte; sonst None."""
    if typ == b"flt " and len(daten) >= 4:
        return struct.unpack("<f", bytes(daten[:4]))[0]
    if typ == b"ui8 " and daten:
        return daten[0]
    return None


_IOKIT = None       # (IOKit, libSystem) mit gesetzten Prototypen, je Prozess einmal geladen


def _iokit_laden():
    global _IOKIT
    if _IOKIT is None:
        iokit = ctypes.CDLL("/System/Library/Frameworks/IOKit.framework/IOKit")
        system = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
        iokit.IOServiceMatching.restype = ctypes.c_void_p
        iokit.IOServiceMatching.argtypes = [ctypes.c_char_p]
        iokit.IOServiceGetMatchingService.restype = ctypes.c_uint
        iokit.IOServiceGetMatchingService.argtypes = [ctypes.c_uint, ctypes.c_void_p]
        iokit.IOServiceOpen.restype = ctypes.c_int
        iokit.IOServiceOpen.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_uint)]
        iokit.IOServiceClose.restype = ctypes.c_int
        iokit.IOServiceClose.argtypes = [ctypes.c_uint]
        iokit.IOObjectRelease.restype = ctypes.c_int
        iokit.IOObjectRelease.argtypes = [ctypes.c_uint]
        iokit.IOConnectCallStructMethod.restype = ctypes.c_int
        iokit.IOConnectCallStructMethod.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_void_p, ctypes.c_size_t,
                                                    ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t)]
        _IOKIT = (iokit, system)
    return _IOKIT


def _smc_werte(namen):
    """{Schlüssel: Zahl oder None} aus dem AppleSMC, in einer einzigen SMC-Verbindung; Fehler werfen."""
    iokit, system = _iokit_laden()
    dienst = iokit.IOServiceGetMatchingService(0, iokit.IOServiceMatching(b"AppleSMC"))
    if not dienst:
        raise OSError("kein AppleSMC")
    verbindung = ctypes.c_uint()
    try:
        if iokit.IOServiceOpen(dienst, ctypes.c_uint.in_dll(system, "mach_task_self_").value, 0, ctypes.byref(verbindung)):
            raise OSError("AppleSMC nicht zu öffnen")
        try:
            def aufruf(ein):
                aus, groesse = _SMCKeyData(), ctypes.c_size_t(ctypes.sizeof(_SMCKeyData))
                if iokit.IOConnectCallStructMethod(verbindung, 2, ctypes.byref(ein), ctypes.sizeof(ein),
                                                   ctypes.byref(aus), ctypes.byref(groesse)) or aus.result:
                    return None
                return aus
            ergebnis = {}
            for name in namen:
                ein = _SMCKeyData()
                ein.key, ein.data8 = int.from_bytes(name.encode("ascii"), "big"), 9
                info = aufruf(ein)
                if info is None:
                    ergebnis[name] = None
                    continue
                ein.key_info.data_size, ein.data8 = info.key_info.data_size, 5
                gelesen = aufruf(ein)
                typ = info.key_info.data_type.to_bytes(4, "big")
                ergebnis[name] = None if gelesen is None else _smc_wert(typ, bytes(gelesen.bytes)[:info.key_info.data_size])
            return ergebnis
        finally:
            iokit.IOServiceClose(verbindung)
    finally:
        iokit.IOObjectRelease(dienst)


MAX_LUEFTER = 6      # so viele Lüfter fragt luefter_lesen höchstens ab (Macs haben 1–2)


def _endlich(wert):
    return isinstance(wert, (int, float)) and math.isfinite(wert)


def luefter_lesen(system=None):
    """(aktuelle Drehzahl, Maximum) des am höchsten belasteten Lüfters in U/min oder None (kein macOS/SMC,
    Intel-Format, Fehler). Je Lüfter gehören ``F{i}Ac`` und ``F{i}Mx`` zusammen; belastet = höchster Anteil am Maximum."""
    if (system or platform.system()) != "Darwin":
        return None
    try:
        werte = _smc_werte(["FNum"] + [f"F{i}{art}" for i in range(MAX_LUEFTER) for art in ("Ac", "Mx")])
        anzahl = min(MAX_LUEFTER, int(werte.get("FNum") or 0))
        paare = [(werte.get(f"F{i}Ac"), werte.get(f"F{i}Mx")) for i in range(anzahl)]
        paare = [(ac, mx) for ac, mx in paare if _endlich(ac) and _endlich(mx) and ac >= 0 and mx > 0]
        return max(paare, key=lambda p: p[0] / p[1]) if paare else None
    except Exception:       # IOKit fehlt, SMC gesperrt, anderes Format: dann eben fester Takt
        return None


# ------------------------------------------------------------------ Takt-Regler (leise): rechnen, anhalten, Lüfter beruhigen
LUEFTER_GRENZE = 1.0       # Anteil der Maximaldrehzahl, ab dem die Pause wächst; 1.0 = keine Grenze (luefter_grenze_setzen)
LUEFTER_GRENZE_MIN, LUEFTER_GRENZE_MAX = 0, 100      # in Prozent; 0: Lüfter soll aus bleiben, 100: keine Grenze
LUEFTER_GRENZE_STANDARD = 30                         # Standard bei Tempo „leise“ (CLI, alte Einstellungen)
AN_S = 6                   # so lange läuft Blender je Takt
AN_MIN_S = 2               # so kurz wird ein Takt höchstens, wenn die längste Pause nicht reicht
AN_SCHRITT_S = 2           # um so viel wird er je heißem Takt bei längster Pause kürzer
STOP_MAX_S = 10.0          # so lange hält ein Takt Blender höchstens an: ein minutenlang angehaltener GPU-Auftrag
                           # (Metal) kann den IOGPU-Watchdog auslösen
# Pause in s; AUS_FEST ohne Lüfterwerte. AUS_MAX = STOP_MAX_S: der Regler läuft nicht über die wirksame Pause hinaus,
# sonst hinge er nach Hitze 20 Takte lang bei 10 s, bis er von 30 s heruntergezählt hat
AUS_START, AUS_MIN, AUS_MAX, AUS_FEST = 3, 2, int(STOP_MAX_S), 6
TAKT_SCHEIBE_S = 0.25      # Wartezeit wird in Scheiben geprüft: Prozessende und Tempowechsel wirken sofort


def luefter_grenze_setzen(prozent):
    """Lüftergrenze in Prozent der Maximaldrehzahl (100: keine); gilt sofort, auch für einen laufenden Takt-Regler.
    ValueError außerhalb von LUEFTER_GRENZE_MIN…LUEFTER_GRENZE_MAX."""
    global LUEFTER_GRENZE
    if isinstance(prozent, bool) or not isinstance(prozent, (int, float)) or not (
            LUEFTER_GRENZE_MIN <= prozent <= LUEFTER_GRENZE_MAX):
        raise ValueError(f"Lüftergrenze „{prozent}“ ungültig (erlaubt: {LUEFTER_GRENZE_MIN}–{LUEFTER_GRENZE_MAX} %)")
    LUEFTER_GRENZE = prozent / 100


LUEFTER_ZULETZT = None     # (Drehzahl, Maximum, time.monotonic()) der letzten Messung des Reglers, für die Statuszeile
LUEFTER_FRISCH_S = 30.0    # so lange gilt eine Messung als aktuell


def luefter_zuletzt(jetzt=None):
    """(Drehzahl, Maximum) der letzten Reglermessung, wenn höchstens LUEFTER_FRISCH_S alt; sonst None. Liest selbst
    nichts aus dem SMC."""
    m = LUEFTER_ZULETZT
    if m is None or (jetzt if jetzt is not None else time.monotonic()) - m[2] > LUEFTER_FRISCH_S:
        return None
    return m[0], m[1]


def luefter_aktuell(max_alter_s=2.0, lesen=None):
    """(Drehzahl, Maximum) für die Anzeige: die letzte Messung, wenn höchstens ``max_alter_s`` alt, sonst neu aus dem
    SMC gelesen und gemerkt (``luefter_zuletzt``); None ohne Lüfterwerte (Windows, Linux, kein SMC)."""
    global LUEFTER_ZULETZT
    m = LUEFTER_ZULETZT
    if m is not None and time.monotonic() - m[2] <= max_alter_s:
        return m[0], m[1]
    werte = (lesen or luefter_lesen)()
    if werte:
        LUEFTER_ZULETZT = (werte[0], werte[1], time.monotonic())
    return werte


class LuefterRegler:
    """Pause nach jedem Rechentakt: über der Grenze +3 s (höchstens AUS_MAX = 10), unter 85 % der Grenze −1 s (mindestens 2).
    Reicht die längste Pause nicht, wird der Rechentakt je heißem Takt 2 s kürzer (``kuerzer``, Takt mindestens
    AN_MIN_S); unter 85 % (oder bei stehendem Lüfter) wird er wieder 1 s länger. Grenze: ``LUEFTER_GRENZE`` zum
    Zeitpunkt der Messung; 0 heißt: drosseln, sobald der Lüfter dreht. Hat sich die Grenze seit der letzten Messung
    geändert, springt der Regler sofort: darüber gleich längste Pause und kürzester Takt, deutlich darunter gleich frei.
    Ohne Lüfterwerte immer 6 s."""

    def __init__(self, luefter=None):
        self.luefter = luefter or luefter_lesen
        self.aus = AUS_START
        self.kuerzer = 0           # so viel kürzer als AN_S rechnet ein Takt gerade
        self.grenze = None         # Grenze der letzten Messung: ändert sie sich, springt der Regler

    def an(self):
        """Rechenzeit des nächsten Takts in s."""
        return AN_S - self.kuerzer

    def pause(self):
        global LUEFTER_ZULETZT
        werte = self.luefter()
        if not werte:
            self.kuerzer = 0
            return AUS_FEST if TEMPO == "leise" else 0      # ohne Lüfterwerte takten nur „leise“ (fest)
        LUEFTER_ZULETZT = (werte[0], werte[1], time.monotonic())
        sprung = self.grenze is not None and LUEFTER_GRENZE != self.grenze
        self.grenze = LUEFTER_GRENZE
        grenze = LUEFTER_GRENZE * werte[1]
        if werte[0] > grenze and sprung:
            self.aus, self.kuerzer = AUS_MAX, max(0, AN_S - AN_MIN_S)
        elif sprung and (werte[0] < 0.85 * grenze or werte[0] == 0):
            self.aus, self.kuerzer = AUS_MIN, 0
        elif werte[0] > grenze:
            if self.aus >= AUS_MAX:
                self.kuerzer = min(max(0, AN_S - AN_MIN_S), self.kuerzer + AN_SCHRITT_S)
            self.aus = min(AUS_MAX, self.aus + 3)
        elif werte[0] < 0.85 * grenze or werte[0] == 0:      # Grenze 0: steht der Lüfter, darf es wieder mehr sein
            self.kuerzer = max(0, self.kuerzer - 1)
            self.aus = max(AUS_MIN, self.aus - 1)
        return self.aus


def _fortsetzen(proc):
    try:
        if proc.poll() is None:
            proc.send_signal(signal.SIGCONT)
    except (OSError, ValueError):
        pass


def _warten(proc, sekunden, bedingung):
    """Bis ``sekunden`` warten; False, wenn der Prozess endet oder ``bedingung()`` falsch wird."""
    ende = time.monotonic() + sekunden
    while time.monotonic() < ende:
        if proc.poll() is not None or not bedingung():
            return False
        time.sleep(TAKT_SCHEIBE_S)
    return proc.poll() is None and bedingung()


_ANGEHALTEN = {"summe": 0.0, "laufend": {}}      # angehaltene Zeit aller Takte; laufend: id(Takt) -> Beginn
_ANGEHALTEN_LOCK = threading.Lock()


def angehalten_s():
    """Gesamte Zeit in s, die der Takt-Regler Blender bisher angehalten hat (laufende Pausen mitgezählt). Die
    Fortschrittsschätzung zieht die Differenz ab: ihre Uhr läuft nur, während Blender rechnet."""
    jetzt = time.monotonic()
    with _ANGEHALTEN_LOCK:
        return _ANGEHALTEN["summe"] + sum(jetzt - t for t in _ANGEHALTEN["laufend"].values())


def _pause_beginnt(schluessel):
    with _ANGEHALTEN_LOCK:
        _ANGEHALTEN["laufend"][schluessel] = time.monotonic()


def _pause_endet(schluessel):
    with _ANGEHALTEN_LOCK:
        beginn = _ANGEHALTEN["laufend"].pop(schluessel, None)
        if beginn is not None:
            _ANGEHALTEN["summe"] += time.monotonic() - beginn


def takt_aktiv():
    """Takt läuft bei Tempo „leise“ und bei jeder Lüftergrenze unter 100 %."""
    return TEMPO == "leise" or LUEFTER_GRENZE < 1.0


def takt_zyklus(proc, regler, warten=_warten):
    """Ein Takt: ``regler.an()`` (sonst AN_S) rechnen lassen, Pause nach Lüfter wählen (höchstens STOP_MAX_S), anhalten, warten, fortsetzen
    (immer, auch bei Fehlern). Wechselt das Tempo während der Lüfterabfrage, wird nicht mehr angehalten. Ändert sich
    die Lüftergrenze, endet die laufende Rechen- oder Pausenzeit sofort: der nächste Takt misst mit der neuen Grenze."""
    leise = takt_aktiv
    g = LUEFTER_GRENZE
    an = regler.an() if hasattr(regler, "an") else AN_S
    if not warten(proc, an, lambda: leise() and LUEFTER_GRENZE == g):
        if LUEFTER_GRENZE == g or not leise() or proc.poll() is not None:
            return                 # nur bei neuer Grenze gleich weiter: sofort messen und bremsen
    pause = min(regler.pause(), STOP_MAX_S)
    if pause <= 0 or not leise() or proc.poll() is not None:
        return
    g = LUEFTER_GRENZE
    schluessel = object()
    _pause_beginnt(schluessel)
    try:                       # Signal im try: scheitert es, endet die Pause trotzdem (sonst zählt angehalten_s ewig weiter)
        proc.send_signal(signal.SIGSTOP)
        warten(proc, pause, lambda: leise() and LUEFTER_GRENZE == g)
    finally:
        try:
            _fortsetzen(proc)
        finally:
            _pause_endet(schluessel)


_GETAKTET = set()       # Prozesse mit Takt-Thread: atexit/SIGTERM setzen sie fort, damit Blender nie angehalten zurückbleibt
_GETAKTET_LOCK = threading.Lock()


def _alle_fortsetzen():
    for proc in tuple(_GETAKTET):       # ohne Sperre: läuft auch im Signal-Handler, der die Sperre selbst halten könnte
        _fortsetzen(proc)


atexit.register(_alle_fortsetzen)


def _sigterm_fortsetzen(signum, frame):
    """SIGTERM beendet Python sonst ohne atexit: angehaltene Blender-Prozesse erst fortsetzen, dann über SystemExit
    beenden, damit ``finally`` und atexit (Blender beenden, Temp-Ordner löschen) laufen."""
    _alle_fortsetzen()
    raise SystemExit(128 + signum)


def _sigterm_einrichten():
    """Wird von ``tempo_setzen("leise")`` aufgerufen. Handler nur im Hauptthread und nur, wenn niemand sonst SIGTERM behandelt (Qt, pytest, Aufrufer behalten ihren)."""
    if os.name == "nt" or threading.current_thread() is not threading.main_thread():
        return
    try:
        if signal.getsignal(signal.SIGTERM) is signal.SIG_DFL:
            signal.signal(signal.SIGTERM, _sigterm_fortsetzen)
    except (ValueError, OSError):
        pass


def takt_starten(proc, system=None):
    """Thread, der ``proc`` bei „leise“ oder einer Lüftergrenze unter 100 % im Takt anhält und fortsetzt (sonst läuft er unberührt weiter);
    Tempowechsel gelten sofort. None unter Windows (kein SIGSTOP; dort nur Priorität und Threads)."""
    if (system or platform.system()) == "Windows":
        return None
    regler = LuefterRegler()
    with _GETAKTET_LOCK:
        _GETAKTET.add(proc)

    def lauf():
        try:
            while proc.poll() is None:
                if takt_aktiv():
                    takt_zyklus(proc, regler)
                else:
                    time.sleep(TAKT_SCHEIBE_S)
        except (OSError, ValueError):
            pass
        finally:
            _fortsetzen(proc)
            with _GETAKTET_LOCK:
                _GETAKTET.discard(proc)
    t = threading.Thread(target=lauf, daemon=True)
    t.start()
    return t


def blender_popen(blender, args, **kwargs):
    """Blender mit dem aktuellen Tempo starten (``subprocess.Popen``-Ersatz). ``args`` ohne Programmpfad; die
    Thread-Option kommt direkt nach ``-b``, bevor das Szenenskript läuft."""
    vor, extra, popen = tempo_start(TEMPO)
    kwargs["creationflags"] = (kwargs.get("creationflags", 0) | popen.get("creationflags", 0)
                               | (_OHNE_FENSTER if platform.system() == "Windows" else 0))
    args = list(args)
    i = args.index("-b") + 1 if "-b" in args else 0
    proc = subprocess.Popen([*vor, blender, *args[:i], *extra, *args[i:]], **kwargs)
    if platform.system() == "Darwin" and TEMPO != "leise":
        _vordergrund_qos(proc.pid)
    takt_starten(proc)
    return proc


def _vordergrund_qos(pid):
    """macOS: Hintergrund-Einstufung des neuen Blender-Prozesses aufheben (``taskpolicy -B -p``). Liegt Bindify im
    Hintergrund (App Nap), erbt Blender sonst dessen Einstufung und rechnet nur auf den Effizienzkernen. Fehler
    verschluckt: dann rechnet er eben wie bisher."""
    try:
        subprocess.run(["taskpolicy", "-B", "-p", str(pid)], capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        pass


def laufende_kommandozeilen(system=None):
    """Kommandozeilen aller laufenden Prozesse als Text; None, wenn sie sich nicht lesen lassen (Fehler, Zeitüberschreitung,
    Fehlercode): Wer daraus aufräumt, darf dann nichts löschen, denn ein laufender Render könnte dabei sein."""
    system = system or platform.system()
    if system == "Windows":
        cmd = ["powershell", "-NoProfile", "-Command", "Get-CimInstance Win32_Process | Select-Object -ExpandProperty CommandLine"]
        extra = {"creationflags": _OHNE_FENSTER}          # sonst blitzt vor jedem Render ein Konsolenfenster auf
    else:
        cmd, extra = ["ps", "-axo", "command"], {}
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=20, **extra)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 and r.stdout else None


def waehle_geraet(geraete_je_typ):
    """Erste verfügbare GPU-Art in der Reihenfolge METAL, OPTIX, CUDA, HIP, ONEAPI; keine = None (CPU)."""
    for art in GPU_REIHENFOLGE:
        if geraete_je_typ.get(art, 0) > 0:
            return art
    return None


def monospace_schrift(system=None):
    return {"Darwin": "Menlo", "Windows": "Consolas"}.get(system or platform.system(), "TkFixedFont")


def job_schreiben(job, pfad):
    """Job-JSON als UTF-8 ohne Maskierung (Pfade mit Umlauten und Leerzeichen)."""
    with open(pfad, "w", encoding="utf-8") as f:
        json.dump(job, f, ensure_ascii=False)


def config_datei(dateiname, name="Bindify", system=None, env=None, home=None):
    """Pfad einer Einstellungsdatei der App im Einstellungsordner des Systems."""
    system = system or platform.system()
    env = os.environ if env is None else env
    home = home or os.path.expanduser("~")

    def ordner(n):
        if system == "Darwin":
            return os.path.join(home, "Library", "Application Support", n)
        if system == "Windows":
            return os.path.join(env.get("APPDATA") or os.path.join(home, "AppData", "Roaming"), n)
        return os.path.join(env.get("XDG_CONFIG_HOME") or os.path.join(home, ".config"), n)
    return os.path.join(ordner(name), dateiname)
