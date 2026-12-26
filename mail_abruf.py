"""Holt Jobalarm-Mails aus dem Gmail-Label "Jobalarm" (nur lesend) und speichert
jede neue Mail unverändert als .eml in daten/mails/."""

import hashlib
import imaplib
import socket
import sys
from email import message_from_bytes
from email.utils import parsedate_to_datetime
from pathlib import Path

from konfig import LABEL_JOBALARM
from mail_test import dekodiere, lese_env
from sicher_schreiben import ersetzen

SERVER = "imap.gmail.com"
PORT = 993
TIMEOUT = 60  # Gmail antwortete am 16.11. teils erst nach 5 s
# Gmail-Label, in das die Filter die Jobalarme einsortieren
LABEL = LABEL_JOBALARM
# Bestätigungsmails sind keine Jobalarme
UEBERSPRINGEN = ["bestätigen"]
ORDNER = Path(__file__).parent / "daten" / "mails"


def dateiname(mail_obj, roh):
    """Datum plus Kurzkennung aus der Message-ID, damit jede Mail genau eine Datei hat.
    Fehlt die Message-ID, wird die Kennung aus dem Mailinhalt gebildet."""
    try:
        datum = parsedate_to_datetime(mail_obj["Date"]).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        datum = "ohne-datum"
    quelle = (mail_obj["Message-ID"] or "").strip().encode() or roh
    kennung = hashlib.sha1(quelle).hexdigest()[:8]
    return f"{datum}_{kennung}.eml"


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        env = lese_env(Path(__file__).parent / ".env")
    except FileNotFoundError:
        print("Fehler: Die Datei .env fehlt im Projektordner.")
        return 1
    adresse = env.get("GMAIL_ADRESSE", "")
    passwort = env.get("GMAIL_APP_PASSWORT", "").replace(" ", "")
    if not adresse or not passwort:
        print("Fehler: GMAIL_ADRESSE oder GMAIL_APP_PASSWORT fehlt in der .env.")
        return 1

    try:
        mail = imaplib.IMAP4_SSL(SERVER, PORT, timeout=TIMEOUT)
    except (socket.timeout, OSError) as fehler:
        print(f"Fehler: Keine Verbindung zu {SERVER}:{PORT} ({type(fehler).__name__}).")
        return 1

    try:
        try:
            mail.login(adresse, passwort)
        except imaplib.IMAP4.error:
            print("Anmeldung fehlgeschlagen: App-Passwort ungültig (Google löscht es bei Kontowiederherstellung/"
                  "Passwortwechsel). Neu anlegen unter myaccount.google.com/apppasswords und in .env eintragen.")
            return 1
        status, _ = mail.select(f'"{LABEL}"', readonly=True)
        if status != "OK":
            print(f'Fehler: Das Gmail-Label "{LABEL}" wurde nicht gefunden.')
            return 1

        # UIDs aller Mails im Label
        _, treffer = mail.uid("search", None, "ALL")
        uids = treffer[0].split()

        ORDNER.mkdir(parents=True, exist_ok=True)
        neu = bekannt = uebersprungen = 0
        # Erst nur die Kopfzeilen aller Mails in EINEM Abruf holen (16.11.2026): Der Dateiname hängt nur
        # an Date und Message-ID. Vorher wurde jede Mail komplett geladen (286 Mails, 36 MB, ca. 4 s je
        # Mail), der Abruf lief in den Timeout und brach ab.
        kopf = {}
        if uids:
            _, teile = mail.uid("fetch", b",".join(uids),
                                "(UID BODY.PEEK[HEADER.FIELDS (DATE MESSAGE-ID SUBJECT)])")
            for teil in teile:
                if isinstance(teil, tuple) and b"UID " in teil[0]:
                    uid = teil[0].split(b"UID ")[1].split()[0].rstrip(b")")
                    kopf[uid] = message_from_bytes(teil[1])
        offen = []
        for uid in sorted(uids, key=int):
            mail_obj = kopf.get(uid)
            if mail_obj is not None:
                betreff = dekodiere(mail_obj["Subject"])
                if any(wort in betreff.lower() for wort in UEBERSPRINGEN):
                    uebersprungen += 1
                    continue
                if mail_obj["Message-ID"] and (ORDNER / dateiname(mail_obj, b"")).exists():
                    bekannt += 1
                    continue
            offen.append(uid)  # neue Mail (oder Kopfzeilen fehlen)
        # volle Inhalte der neuen Mails gesammelt laden (je 25), einzeln dauerte es ca. 5 s je Mail
        for i in range(0, len(offen), 25):
            _, teile = mail.uid("fetch", b",".join(offen[i:i + 25]), "(BODY.PEEK[])")
            for teil in teile:
                if not isinstance(teil, tuple):
                    continue
                roh = teil[1]
                mail_obj = message_from_bytes(roh)
                betreff = dekodiere(mail_obj["Subject"])
                if any(wort in betreff.lower() for wort in UEBERSPRINGEN):
                    uebersprungen += 1
                    continue
                ziel = ORDNER / dateiname(mail_obj, roh)
                if ziel.exists():
                    bekannt += 1
                    continue
                with ersetzen(ziel, "wb") as f:      # halbe Datei gälte sonst für immer als vorhanden
                    f.write(roh)
                neu += 1
                print(f"neu: {ziel.name} | {dekodiere(mail_obj['From'])} | {betreff}")

        print(f"Gefunden: {len(uids)}, neu gespeichert: {neu}, "
              f"schon vorhanden: {bekannt}, Bestätigungsmails übersprungen: {uebersprungen}")
        return 0
    except (socket.timeout, OSError, imaplib.IMAP4.error) as fehler:
        print(f"Fehler bei der Mail-Abfrage ({type(fehler).__name__}).")
        return 1
    finally:
        try:
            mail.logout()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
