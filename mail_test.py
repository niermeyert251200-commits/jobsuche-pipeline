"""Testet die IMAP-Anmeldung bei Gmail. Nur lesend, keine Mailinhalte."""
import imaplib
import re
import socket
import sys
from email import message_from_bytes
from email.header import decode_header, make_header
from email.utils import parsedate_to_datetime
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

SERVER = "imap.gmail.com"
PORT = 993
TIMEOUT = 20
ANZAHL = 10


def lese_env(pfad):
    """Liest KEY=WERT-Zeilen; Leerzeilen, Kommentare und Anführungszeichen werden ignoriert."""
    werte = {}
    for zeile in Path(pfad).read_text(encoding="utf-8-sig").splitlines():
        zeile = zeile.strip()
        if not zeile or zeile.startswith("#") or "=" not in zeile:
            continue
        schluessel, wert = zeile.split("=", 1)
        werte[schluessel.strip()] = wert.strip().strip('"').strip("'")
    return werte


def dekodiere(kopf):
    """Dekodiert einen Mail-Kopf (z. B. Betreff) zu normalem Text."""
    if not kopf:
        return ""
    try:
        if not isinstance(kopf, str):  # Umlaute unkodiert im Kopf ("unknown-8bit"), sonst "Gespr��ch"
            roh = b"".join(t if isinstance(t, bytes) else t.encode("ascii", "surrogateescape") for t, _ in decode_header(kopf))
            try:
                kopf = roh.decode("utf-8")
            except UnicodeDecodeError:
                kopf = roh.decode("latin-1")
        text = str(make_header(decode_header(kopf)))
    except (LookupError, ValueError, UnicodeError):  # unbekannter Zeichensatz oder kaputter Kopf
        text = str(kopf)
    return text.replace("\r", " ").replace("\n", " ")


def hole_uid(mail, uids, was, paket=100):
    """UID FETCH für viele Mails gesammelt (16.11.2026: Gmail brauchte beim Jobalarm-Postfach ca. 6 s je Befehl).
    Liefert {uid: (antwortzeile, daten)}; daten ist der Literal-Teil (z. B. Kopf/Inhalt) oder b"".
    Ein Befehl mit Status ungleich OK löst imaplib.IMAP4.error aus."""
    erg = {}
    for i in range(0, len(uids), paket):
        typ, teile = mail.uid("fetch", b",".join(uids[i:i + paket]), f"(UID {was})")
        if typ != "OK":
            raise imaplib.IMAP4.error(f"FETCH {typ} {str(teile)[:120]}")  # 30.11.2026: mit Server-Text
        for teil in teile or []:
            zeile, daten = (teil[0], teil[1]) if isinstance(teil, tuple) else (teil, b"")
            treffer = re.search(rb"UID (\d+)", zeile) if isinstance(zeile, bytes) else None
            if treffer:
                erg[treffer.group(1)] = (zeile, daten or b"")
    return erg


def uid_befehl(mail, befehl, uids, *argumente, paket=200):
    """UID STORE/MOVE für viele Mails mit einem UID-Set je Paket statt einem Befehl je Mail."""
    for i in range(0, len(uids), paket):
        typ, antwort = mail.uid(befehl, b",".join(uids[i:i + paket]), *argumente)
        if typ != "OK":
            raise imaplib.IMAP4.error(f"{befehl.upper()} {typ} {str(antwort)[:120]}")


def main():
    env_pfad = Path(__file__).parent / ".env"
    try:
        env = lese_env(env_pfad)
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
            print("Anmeldung fehlgeschlagen. Prüfe GMAIL_ADRESSE und das App-Passwort:")
            print("Gmail erlaubt per IMAP nur ein 16-stelliges App-Passwort (nicht das")
            print("normale Kontopasswort). Es braucht die Bestätigung in zwei Schritten,")
            print("und IMAP muss in den Gmail-Einstellungen aktiviert sein.")
            return 1

        status, daten = mail.select("INBOX", readonly=True)
        if status != "OK":
            print("Fehler: Der Posteingang konnte nicht geöffnet werden.")
            return 1
        print(f"Mails im Posteingang: {int(daten[0])}")

        status, treffer = mail.search(None, "ALL")
        ids = treffer[0].split()[-ANZAHL:]
        print(f"Die letzten {len(ids)}:")
        koepfe = {}
        if ids:  # alle Kopfzeilen in EINEM Abruf statt einem je Mail
            status, teile = mail.fetch(b",".join(ids), "(BODY.PEEK[HEADER.FIELDS (DATE FROM SUBJECT)])")
            for teil in teile or []:
                if isinstance(teil, tuple):
                    koepfe[teil[0].split()[0]] = teil[1]
        for nummer in reversed(ids):
            kopf = message_from_bytes(koepfe.get(nummer, b""))
            try:
                datum = parsedate_to_datetime(kopf["Date"]).strftime("%Y-%m-%d %H:%M")
            except (TypeError, ValueError):
                datum = "unbekannt"
            print(f"- {datum} | {dekodiere(kopf['From'])} | {dekodiere(kopf['Subject'])}")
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
