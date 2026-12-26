"""Tests ohne Netz: gesperrte Datei, zwei Läufe gleichzeitig, fehlender Zeilenumbruch, leere oder veränderte Antworten der
Arbeitsagentur. Alle Firmen sind erfunden. Aufruf: .venv/Scripts/python.exe test_robust.py"""
import contextlib
import csv
import io
import os
import sys
import tempfile
from pathlib import Path
from unittest import mock

import abruf
import antworten_pruefen
import details
import privat_stellen
import vorfilter
from sicher_schreiben import ersetzen

sys.stdout.reconfigure(encoding="utf-8")
vorfilter._SPERRE = (None, {}, set())  # echtes Bewerbungslog nicht lesen
fehler, zahl = [], 0


def pruefe(name, tun, soll):
    global zahl
    zahl += 1
    try:
        ist = tun()
    except Exception as e:
        ist = f"{type(e).__name__}: {e}"
    if ist != soll:
        fehler.append(f"{name}: soll {soll!r}, ist {ist!r}")


def still(tun):
    aus = io.StringIO()
    aus.reconfigure = lambda **k: None
    with contextlib.redirect_stdout(aus):
        tun()
    return aus.getvalue()


class Antwort:
    status_code = 200

    def __init__(self, daten):
        self.daten = daten

    def raise_for_status(self):
        pass

    def json(self):
        return self.daten


def ba(daten):
    return mock.patch("requests.get", lambda *a, **k: Antwort(daten))


def zwei_laeufe(ziel):
    """Lauf 2 schreibt, während Lauf 1 noch schreibt: Die Datei ist danach ganz von einem der beiden."""
    with contextlib.suppress(PermissionError), ersetzen(ziel) as a:
        a.write("eins;" * 5000)
        with mock.patch("os.getpid", lambda: 4711), ersetzen(ziel) as b:
            b.write("zwei;" * 9000)
    return ziel.read_text("utf-8-sig") in ("eins;" * 5000, "zwei;" * 9000), [p.name for p in ziel.parent.glob("*.tmp")]


def kurz_gesperrt(ziel, wie_oft):
    echt, rest = os.replace, [wie_oft]

    def replace(a, b):
        if rest[0]:
            rest[0] -= 1
            raise PermissionError(13, "gesperrt")
        echt(a, b)
    ziel.write_text("alt", encoding="utf-8")
    try:
        with mock.patch("os.replace", replace), mock.patch("time.sleep"), ersetzen(ziel, encoding="utf-8") as f:
            f.write("neu äöü\r\n")
    except PermissionError as e:
        return "Excel" in str(e), ziel.read_bytes(), list(ziel.parent.glob("*.tmp"))
    return ziel.read_bytes()


def angehaengt(modul, konstante, spalten, tun, ordner):
    datei = ordner / f"{konstante}.csv"
    datei.write_bytes((";".join(spalten) + "\r\n" + ";".join("ä" for _ in spalten)).encode("utf-8-sig"))
    with mock.patch.object(modul, konstante, datei):
        still(tun)
    with open(datei, encoding="utf-8-sig", newline="") as f:
        return [z[spalten[0]] for z in csv.DictReader(f, delimiter=";")]


def abruf_lauf(ordner, stellen, alt=""):
    datei = ordner / "stellen.csv"
    datei.write_bytes((";".join(abruf.SPALTEN) + "\r\n" + alt).encode("utf-8-sig"))
    with mock.patch.multiple(abruf, CSV_DATEI=datei, SUCHBEGRIFFE=["x"], DETAIL_ORDNER=ordner / "details"), \
            ba({"ergebnisliste": stellen, "maxErgebnisse": len(stellen or [])}):
        aus = still(abruf.main)
    with open(datei, encoding="utf-8-sig", newline="") as f:
        return [(z["refnr"], z["titel"], z["firma"], z["ort"]) for z in csv.DictReader(f, delimiter=";")], "Schnittstelle" in aus


ZEILE = {"refnr": "1-2-S", "titel": "T", "firma": "Nordlicht", "ort": "O", "entfernung_km": "1", "veroeffentlicht": "", "link": "l"}
STELLE = {"referenznummer": "1-2-S", "stellenangebotsTitel": "Prüfer; „Süd“ (m/w/d)", "firma": "Öko;Nord"}
with tempfile.TemporaryDirectory() as o:
    o = Path(o)
    pruefe("zwei Läufe gleichzeitig", lambda: zwei_laeufe(o / "a.csv"), (True, []))
    pruefe("kurz gesperrt: neuer Versuch", lambda: kurz_gesperrt(o / "b.csv", 2), "neu äöü\r\n".encode())
    pruefe("dauerhaft gesperrt", lambda: kurz_gesperrt(o / "b.csv", 99), (True, b"alt", []))
    pruefe("offline.csv ohne Zeilenumbruch am Ende", lambda: angehaengt(
        details, "OFFLINE_DATEI", details.OFFLINE_SPALTEN, lambda: details.offline_merken([ZEILE]), o), ["ä", "1-2-S"])
    neu = [dict.fromkeys(antworten_pruefen.SPALTEN, "neu")]
    pruefe("Rückmeldungen ohne Zeilenumbruch am Ende", lambda: angehaengt(
        antworten_pruefen, "RUECK", antworten_pruefen.SPALTEN, lambda: antworten_pruefen.abschluss(neu, [], True), o), ["ä", "neu"])

    # Antworten der BA: null statt Wert, leere Liste, geänderter Aufbau
    for name, orte in (("ohne Ort", None), ("Ort null", [None]), ("Adresse null", [{"adresse": None}]),
                       ("Ortsname null", [{"adresse": {"ort": None}}])):
        pruefe(name, lambda: abruf_lauf(o, [None, {**STELLE, "stellenlokationen": orte}]),
               ([("1-2-S", STELLE["stellenangebotsTitel"], "Öko;Nord", "")], False))
    pruefe("Trefferliste null", lambda: abruf_lauf(o, None), ([], True))
    pruefe("alte Zeile mit Feld zu viel hält den Abruf nicht für immer auf", lambda: len(
        abruf_lauf(o, [STELLE], "9-9-S" + ";" * len(abruf.SPALTEN) + "zu viel\r\n")[0]), 2)
    leer = dict.fromkeys(("firma", "eintrittszeitraum", "vertragsdauer", "stellenangebotsBeschreibung", "stellenangebotsTitel"))
    pruefe("Details mit null", lambda: ("None" in details.als_text(ZEILE, {**leer, "eintrittszeitraum": {"von": None}}),
                                        "Firma: Nordlicht" in details.als_text(ZEILE, leer)), (False, True))
    for inhalt in (None, {}, []):
        with ba(inhalt):
            pruefe(f"Detailantwort {inhalt!r} ist nicht „offline“", lambda: details.abrufen("1-2-S"),
                   "ValueError: leere oder unerwartete Antwort der BA")
    weit = vorfilter.MAX_ENTFERNUNG_KM + 1
    for km, soll in ((f"{weit},5", True), (f"{weit}.5", True), ("1,5", False), ("", False), (None, False)):
        pruefe(f"Entfernung {km!r}", lambda: vorfilter.pruefen({"titel": "Analyst", "entfernung_km": km}) != "", soll)

    # Abbruch mitten im Schreiben: keine halbe Datei, die danach als "schon vorhanden" gilt
    class HalbeDatei:
        def __init__(self, f):
            self.f = f

        def __getattr__(self, name):
            return getattr(self.f, name)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            self.f.close()

        def write(self, inhalt):
            self.f.write(inhalt[:5])
            raise KeyboardInterrupt

    def halb(tun, ordner, muster):
        echt = io.open

        def oeffnen(datei, art="r", *a, **k):
            f = echt(datei, art, *a, **k)
            return HalbeDatei(f) if "w" in art else f
        with mock.patch("builtins.open", oeffnen), mock.patch("io.open", oeffnen):
            try:
                still(tun)
                return "kein Abbruch"
            except KeyboardInterrupt:
                return [p.name for p in ordner.glob(muster)]

    alt = (";".join(abruf.SPALTEN) + "\r\n1-2-S;alt\r\n").encode("utf-8-sig")
    (o / "ab").mkdir()
    (o / "ab" / "stellen.csv").write_bytes(alt)
    with mock.patch.multiple(abruf, CSV_DATEI=o / "ab" / "stellen.csv", SUCHBEGRIFFE=["x"], DETAIL_ORDNER=o / "ab"), \
            ba({"ergebnisliste": [STELLE], "maxErgebnisse": 1}):
        pruefe("Stellenliste: Abbruch beim Schreiben", lambda: (halb(abruf.main, o / "ab", "*"), (o / "ab" / "stellen.csv").read_bytes()),
               (["stellen.csv"], alt))

    vorgefiltert = o / "vorfilter.csv"
    with open(vorgefiltert, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=[*ZEILE, "vorfilter"], delimiter=";")
        w.writeheader()
        w.writerow({**ZEILE, "vorfilter": "behalten"})
    with mock.patch.multiple(details, VORFILTER_DATEI=vorgefiltert, DETAIL_ORDNER=o / "det", OFFLINE_DATEI=o / "off.csv",
                             abrufen=lambda r: {"firma": "Nordlicht"}):
        pruefe("Details: Abbruch beim Schreiben", lambda: halb(details.main, o / "det", "*"), [])
        still(details.main)
        pruefe("Details: nächster Lauf holt sie nach", lambda: len(list((o / "det").glob("*.md"))), 1)

    inhalt = b"From: jobabo@nordlicht.example.org\r\nSubject: Neue Stellen\r\nMessage-ID: <1@x>\r\n\r\nText"

    class Postfach:
        def uid(self, befehl, *a):
            return "OK", [b"1"] if befehl == "search" else [(b"1 (UID 1 BODY[] {9}", inhalt), b")"]

        def __getattr__(self, name):
            return lambda *a, **k: ("OK", [b"1"])
    with mock.patch.object(privat_stellen, "ORDNER", o / "mails"):
        pruefe("Stellen-Mail: Abbruch beim Schreiben", lambda: halb(
            lambda: privat_stellen.stellen_sortieren(Postfach(), False), o / "mails", "*"), [])
        still(lambda: privat_stellen.stellen_sortieren(Postfach(), False))
        pruefe("Stellen-Mail: nächster Lauf speichert sie ganz", lambda: [p.read_bytes() for p in (o / "mails").glob("*.eml")], [inhalt])

print("FEHLER:\n  " + "\n  ".join(fehler) if fehler else f"{zahl}/{zahl} bestanden")
sys.exit(1 if fehler else 0)
