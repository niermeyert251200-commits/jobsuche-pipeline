"""Tests mit nachgestelltem Postfach, ohne Netz: Zuordnung über Zeitzonen, gleiche Portal-Mails mehrerer Firmen, Fehlermeldung
des Servers, Verzögerungs-Hinweise, unkodierte Umlaute, LinkedIn-Nachrichten. Alle Firmen und Adressen sind erfunden.
Aufruf: .venv/Scripts/python.exe test_postfach.py"""
import contextlib
import imaplib
import io
import sys
from datetime import datetime, timedelta, timezone
from email import message_from_bytes
from unittest import mock

import antworten_pruefen as ap
import bounces_pruefen
import postfach_sortieren
import privat_stellen
from mail_test import dekodiere

sys.stdout.reconfigure(encoding="utf-8")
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


def roh(von, betreff, datum="Thu, 10 Dec 2026 10:00:00 +0100", text="Guten Tag", nr="1"):
    kopf = f"From: {von}\r\nSubject: {betreff}\r\nDate: {datum}\r\n" + (f"Message-ID: <{nr}@x>\r\n" if nr else "")
    return (kopf + f"Content-Type: text/plain; charset=utf-8\r\n\r\n{text}\r\n").encode()


class Postfach:
    def __init__(self, mails, antwort="OK"):
        self.mails, self.antwort = mails, antwort

    def list(self):
        return "OK", []

    def search(self, *a):
        if self.antwort != "OK":
            return self.antwort, [b"System Error"]
        return "OK", [b" ".join(str(i + 1).encode() for i in range(len(self.mails)))]

    def fetch(self, ids, was):
        return "OK", [(f"{i} (BODY[] {{1}}".encode(), self.mails[int(i) - 1]) for i in ids.split(",")]

    def __getattr__(self, name):
        return lambda *a, **k: ("OK", [b""])


NORD = {"datum": "2026-12-10", "firma": "Nordlicht GmbH", "an": "jobs@nordlicht.example.org", "antwort_von": "", "stelle": ""}
SUED = {"datum": "2026-12-10", "firma": "Südwind AG", "an": "jobs@suedwind.example.org", "antwort_von": "", "stelle": ""}


def funde(mails, bewerbungen=(NORD, SUED)):
    neu = []
    ap.pruefe_postfach(Postfach(mails), list(bewerbungen), set(), neu, probe=True)
    return [r["firma"] for r in neu]


von = "jobs@nordlicht.example.org"
abends = datetime(2026, 12, 10, 0, 30).astimezone().astimezone(timezone(timedelta(hours=-8)))  # hier 10.12., dort noch 9.12.
pruefe("Antwort aus anderer Zeitzone am Versandtag", lambda: funde([roh(von, "Re", abends.strftime("%a, %d %b %Y %H:%M:%S %z"))]), ["Nordlicht GmbH"])
pruefe("Antwort vor der Bewerbung zählt nicht", lambda: funde([roh(von, "Re", "Tue, 01 Dec 2026 10:00:00 +0100")]), [])
pruefe("Log-Datum mit Uhrzeit", lambda: funde([roh(von, "Re")], [{**NORD, "datum": "2026-12-10 08:30"}]), ["Nordlicht GmbH"])
portal = "noreply@m.personio.de"
pruefe("Portal: zwei Firmen, gleiche Minute, gleicher Betreff", lambda: funde(
    [roh(portal, "Ihre Bewerbung", text="Ihr Nordlicht Team", nr="1"), roh(portal, "Ihre Bewerbung", text="Ihr Südwind Team", nr="2")]),
    ["Nordlicht GmbH", "Südwind AG"])
pruefe("Portal: dieselbe Mail zweimal", lambda: funde(
    [roh(portal, "Ihre Bewerbung", text="Ihr Nordlicht Team", nr=n) for n in "12"]), ["Nordlicht GmbH"])
pruefe("Portal: Firma nur im Absendernamen", lambda: funde([roh(f"Nordlicht GmbH <{portal}>", "Nächste Schritte")]), ["Nordlicht GmbH"])
pruefe("unkodierte Umlaute ohne Message-ID", lambda: funde([roh(von, "Gespräch", nr="")]), ["Nordlicht GmbH"])
for art in ("utf-8", "latin-1"):
    pruefe(f"unkodierter Betreff {art}", lambda: dekodiere(message_from_bytes("Subject: Gespräch\r\n\r\n".encode(art))["Subject"]), "Gespräch")
pruefe("kodierter Betreff", lambda: dekodiere("=?utf-8?q?Gespr=C3=A4ch?= morgen"), "Gespräch morgen")


def server_fehler():
    """Das zweite Postfach antwortet mit einem Fehler: Die Funde des ersten werden trotzdem gespeichert."""
    postfaecher = [Postfach([roh(von, "Re")]), Postfach([], "NO")]
    env = {k: "x" for k in ("GMAIL_ADRESSE", "GMAIL_APP_PASSWORT", "BEWERBUNG_ADRESSE", "BEWERBUNG_APP_PASSWORT")}
    gespeichert, aus = [], io.StringIO()
    aus.reconfigure = lambda **k: None
    log = [{**NORD, "status": "gesendet 10.12."}, {**SUED, "status": "verworfen, nicht gesendet"}]
    with mock.patch.multiple(ap, lese_env=lambda p: env, lese_csv=lambda p: log if p == ap.LOG else [],
                             abschluss=lambda neu, b, kurz: gespeichert.extend([len(neu), len(b)])), \
            mock.patch("imaplib.IMAP4_SSL", lambda *a, **k: postfaecher.pop(0)), mock.patch.object(sys, "argv", ["x"]), \
            contextlib.redirect_stdout(aus):
        ap.main()
    return gespeichert


pruefe("Fehlermeldung eines Postfachs, „nicht gesendet“ im Log", server_fehler, [1, 1])
pruefe("Suche mit Fehler ist keine Nummernliste", lambda: isinstance(imaplib.IMAP4.error(), Exception) and funde([]), [])

for betreff, soll in (("Delivery Status Notification (Failure)", {"a@b.example.org"}), ("Delivery Status Notification (Delay)", set()),
                      ("Benachrichtigung zum Zustellungsstatus (Verzögerung)", set())):
    pruefe(f"Bounce {betreff}", lambda: bounces_pruefen.fehlgeschlagene_adressen(
        b"X-Failed-Recipients: a@b.example.org\r\n" + roh("mailer-daemon@x", betreff))[0], soll)
for zone in ("-0000", "+0000"):
    alt = (datetime.now(timezone.utc) - timedelta(days=5, hours=1)).strftime("%a, %d %b %Y %H:%M:%S ") + zone
    pruefe(f"Alter einer Mail mit {zone}", lambda: postfach_sortieren.alter_tage({"Date": alt}), 5)
html = message_from_bytes(b'Content-Type: text/html\r\n\r\n<a href="https://www.linkedin.com/comm/jobs/view/1">x</a>')
for absender, betreff, soll in (("jobs-listings@linkedin.com", "Analyst bei Nordlicht", True), ("inmail-hit-reply@linkedin.com", "Analyst", False),
                                ("jobs-noreply@linkedin.com", "Ihre Bewerbung wurde angesehen", False)):
    pruefe(f"LinkedIn {betreff} von {absender}", lambda: privat_stellen.ist_stellenmail(absender, betreff, html), soll)

print("FEHLER:\n  " + "\n  ".join(fehler) if fehler else f"{zahl}/{zahl} bestanden")
sys.exit(1 if fehler else 0)
