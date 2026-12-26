"""Test ohne Netz: Bricht ein Lauf mitten im Schreiben ab, bleiben Bewerbungs-Log, Stellenliste und Mails heil."""
import contextlib
import csv
import io
import sys
import tempfile
from email.message import EmailMessage
from pathlib import Path
from unittest import mock

import abruf
import bounces_pruefen
import mail_abruf

sys.stdout.reconfigure(encoding="utf-8")
fehler, zahl = [], 0


def pruefe(bedingung, text):
    global zahl
    zahl += 1
    if not bedingung:
        fehler.append(text)


class Abbruch(BaseException):
    """Steht für den Wächter, der den Lauf beendet."""


def still(tun):
    aus = io.StringIO()
    aus.reconfigure = lambda **k: None
    with contextlib.redirect_stdout(aus):
        try:
            return tun()
        except (Abbruch, ValueError, SystemExit) as e:
            return e


def bounce():
    m = EmailMessage()
    m["X-Failed-Recipients"] = "a@a.de"
    m["Date"] = "Mon, 01 Dec 2026 10:00:00 +0100"
    m.set_content("unzustellbar")
    return m.as_bytes()


class Postfach:
    """Attrappe für imaplib: eine Mail, alles andere antwortet OK."""
    inhalt = b""

    def __init__(self, *a, **k):
        pass

    def uid(self, befehl, *a):
        return "OK", [b"1"] if befehl == "search" else [(b"1 (UID 1 BODY[] {9}", self.inhalt), b")"]

    def __getattr__(self, name):
        return lambda *a, **k: ("OK", [b"1"])


class Schreiber:
    """csv-Schreiber, der nach der ersten Zeile abbricht."""
    def __init__(self, f, *a, **k):
        self.f = f

    def writerows(self, zeilen):
        self.f.write("datum;firma\r\n")
        self.f.flush()
        raise Abbruch


ENV = {"BEWERBUNG_ADRESSE": "ich@x.de", "BEWERBUNG_APP_PASSWORT": "x", "GMAIL_ADRESSE": "ich@x.de", "GMAIL_APP_PASSWORT": "x"}
with tempfile.TemporaryDirectory() as o:
    o = Path(o)

    # 1. Bewerbungs-Log: Abbruch beim Eintragen einer unzustellbaren Mail
    log = o / "bewerbungen_log.csv"
    log.write_bytes(("datum;firma;an;status\r\n2026-12-01;A;a@a.de;gesendet 01.12.\r\n2026-12-01;B;b@b.de;gesendet 01.12.\r\n\r\n").encode("utf-8-sig"))
    vorher = log.read_bytes()
    Postfach.inhalt = bounce()
    with mock.patch.multiple(bounces_pruefen, LOG=log, lese_env=lambda p: ENV), mock.patch("imaplib.IMAP4_SSL", Postfach), \
            mock.patch.object(sys, "argv", ["x", "--eintragen"]):
        with mock.patch.object(csv, "writer", Schreiber):
            pruefe(isinstance(still(bounces_pruefen.main), Abbruch), "Bounce: der nachgestellte Abbruch kam nicht an")
        pruefe(log.read_bytes() == vorher, "Bewerbungs-Log nach Abbruch zerstört")
        still(bounces_pruefen.main)
        pruefe("UNZUSTELLBAR" in log.read_text("utf-8-sig") and "b@b.de" in log.read_text("utf-8-sig"), "Bounce wird normal eingetragen")

    # 2. Stellenliste: eine alte Zeile mit einem Feld zu viel darf nicht die ganze Liste kosten
    stellen = o / "stellen.csv"
    kopf = ";".join(abruf.SPALTEN)
    stellen.write_bytes((f"{kopf}\r\nr1;Titel{';' * (len(abruf.SPALTEN) - 1)}zu viel\r\nr2;Titel\r\n").encode("utf-8-sig"))
    vorher = stellen.read_bytes()
    with mock.patch.multiple(abruf, CSV_DATEI=stellen, SUCHBEGRIFFE=["x"], abrufen=lambda b: ([], 0),
                             titel_ergaenzen=lambda *a, **k: None):
        still(abruf.main)
    pruefe(stellen.read_bytes() == vorher or b"r2" in stellen.read_bytes(), "Stellenliste nach Schreibfehler zerstört")

    # 3. Mail: halb geschriebene Datei darf nicht als „schon vorhanden“ gelten
    m = EmailMessage()
    m["Subject"], m["Date"], m["Message-ID"], m["From"] = "Neue Stellen", "Mon, 01 Dec 2026 10:00:00 +0100", "<1@x>", "a@b.de"
    m.set_content("Text " * 200)
    Postfach.inhalt = m.as_bytes()
    echt = Path.write_bytes

    def halb(self, daten):
        echt(self, daten[:20])
        raise Abbruch

    def kein_tausch(*a):
        raise Abbruch
    with mock.patch.multiple(mail_abruf, ORDNER=o / "mails", lese_env=lambda *a: ENV, create=True), mock.patch("imaplib.IMAP4_SSL", Postfach), \
            mock.patch.object(sys, "argv", ["x"]):
        with mock.patch.object(Path, "write_bytes", halb), mock.patch("os.replace", kein_tausch):
            pruefe(isinstance(still(mail_abruf.main), Abbruch), "Mail: der nachgestellte Abbruch kam nicht an")
        still(mail_abruf.main)
        dateien = list((o / "mails").glob("*.eml"))
        pruefe(len(dateien) == 1 and dateien[0].read_bytes() == Postfach.inhalt, "abgeschnittene Mail bleibt für immer liegen")

print("FEHLER:\n  " + "\n  ".join(fehler) if fehler else f"{zahl}/{zahl} bestanden")
sys.exit(1 if fehler else 0)
