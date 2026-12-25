"""Räumt den Gmail-Posteingang auf: Jobalarm-Mails, die schon in daten/mails/ gespeichert sind,
bekommen ein Label und verlassen den Posteingang (archiviert, NICHT gelöscht).

- Alarm steht in MEINE_ALARME (mail_parser.py) -> Label konfig.LABEL_JOBALARM_EIGEN
- Mail im Label "Jobalarm" ohne lesbare Stelle (Werbung, "Heißer Tipp" ...) -> konfig.LABEL_JOBALARM_SONSTIGES
- Frische Bestätigungsmails, noch nicht gespeicherte Mails, fremde Alarme: bleiben liegen
- Bewerbungsbestätigungen der Jobbörsen -> konfig.LABEL_EINGANG
- Alle anderen Mails (z. B. Antworten von Arbeitgebern) werden nicht angefasst.
Sortierte Mails werden als gelesen markiert. Rückgängig: in Gmail die Mail "In den Posteingang verschieben".

Aufruf: postfach_sortieren.py [--probe]   (--probe zeigt nur, was passieren würde)
"""

import imaplib
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import socket
import sys
from email import message_from_bytes
from pathlib import Path

from antworten_pruefen import imap_utf7
from konfig import LABEL_EINGANG, LABEL_JOBALARM as LABEL, LABEL_JOBALARM_EIGEN, LABEL_JOBALARM_SONSTIGES
from mail_abruf import ORDNER, SERVER, PORT, UEBERSPRINGEN, dateiname
from mail_parser import gehoert_hierher, stellen_aus_mail
from mail_test import dekodiere, hole_uid, lese_env, uid_befehl

BASIS = Path(__file__).parent
LABEL_MEIN = LABEL_JOBALARM_EIGEN
LABEL_SONSTIGES = LABEL_JOBALARM_SONSTIGES
# Absender, deren Mails mail_parser.py lesen kann. Nur bei denen heißt "keine Stelle
# gefunden" wirklich Werbung.
LESBAR = ["indeed", "stepstone", "jobware"]
BESTAETIGUNG_TAGE = 3  # so alte Bestätigungsmails sind erledigt und kommen nach "Sonstiges"
# Bewerbungsbestätigungen der Jobbörsen (21.11.2026: Indeed "Bewerbung über Indeed: ...", StepStone "deine Bewerbung als
# ... ist raus" bekommen per Gmail-Filter auch das Label "Jobalarm" und landeten in "Jobalarm/Sonstiges"). Sie gehören zu
# den eigenen Bewerbungen über das Börsen-Konto und kommen gelesen nach LABEL_BOERSEN_BEWERBUNG.
LABEL_BOERSEN_BEWERBUNG = LABEL_EINGANG


def ist_boersen_bewerbung(absender, betreff):
    a, b = absender.lower(), betreff.lower()
    return ("indeedapply" in a and "indeed.com" in a) or ("stepstone" in a and "deine bewerbung" in b and "ist raus" in b)


def alter_tage(mail_obj):
    try:
        zeit = parsedate_to_datetime(mail_obj["Date"])
        if zeit.tzinfo is None:  # "-0000" heißt UTC; ohne diese Zeile galt die Mail immer als neu
            zeit = zeit.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - zeit).days
    except (TypeError, ValueError):
        return 0


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    probe = "--probe" in sys.argv
    try:
        env = lese_env(BASIS / ".env")
    except FileNotFoundError:
        print("Postfach sortieren: .env fehlt, übersprungen.")
        return 1
    adresse = env.get("GMAIL_ADRESSE", "")
    passwort = env.get("GMAIL_APP_PASSWORT", "").replace(" ", "")
    try:
        mail = imaplib.IMAP4_SSL(SERVER, PORT, timeout=60)
        mail.login(adresse, passwort)
    except (socket.timeout, OSError, imaplib.IMAP4.error) as fehler:
        print(f"Postfach sortieren: keine Verbindung/Anmeldung ({type(fehler).__name__}).")
        return 1
    try:
        if not probe:
            for label in (LABEL_MEIN, LABEL_SONSTIGES):
                mail.create(f'"{imap_utf7(label)}"')  # existiert es schon, kommt ein harmloser Fehler
        if mail.select(f'"{LABEL}"', readonly=probe)[0] != "OK":
            print(f'Postfach sortieren: Label "{LABEL}" nicht gefunden.')
            return 1
        # nur Mails, die noch im Posteingang liegen
        _, treffer = mail.uid("search", None, "X-GM-RAW", '"in:inbox"')
        uids = treffer[0].split() if treffer and treffer[0] else []

        # 16.11.2026 gesammelt (Gmail brauchte beim Jobalarm-Postfach ca. 6 s je Befehl): Kopfzeilen aller Mails in
        # einem FETCH je Paket, volle Inhalte nur für Mails ohne Message-ID, STORE je Label mit einem UID-Set.
        # Kopfzeilen reichen: daraus folgt der Dateiname, den Inhalt liest der Parser lokal
        koepfe = {u: d for u, (_, d) in hole_uid(mail, uids, "BODY.PEEK[HEADER]").items()}
        ohne_id = [u for u in uids if u in koepfe and not (message_from_bytes(koepfe[u])["Message-ID"] or "").strip()]
        inhalte = {u: d for u, (_, d) in hole_uid(mail, ohne_id, "BODY.PEEK[]", paket=20).items()}

        mein, sonstiges, liegen, bewerbung = [], [], 0, []
        for uid in uids:
            if uid not in koepfe:
                liegen += 1  # Kopfzeilen nicht geliefert: nicht anfassen
                continue
            mail_obj = message_from_bytes(koepfe[uid])
            roh = inhalte.get(uid, koepfe[uid])
            betreff = dekodiere(mail_obj["Subject"])
            absender = dekodiere(mail_obj["From"]).lower()
            pfad = ORDNER / dateiname(mail_obj, roh)
            if ist_boersen_bewerbung(absender, betreff):
                bewerbung.append(uid)
                continue
            if any(w in betreff.lower() for w in UEBERSPRINGEN):
                if alter_tage(mail_obj) >= BESTAETIGUNG_TAGE:
                    sonstiges.append(uid)
                else:
                    liegen += 1
                continue
            if not pfad.exists():
                liegen += 1
                continue
            try:
                alarme = {s["alarm"] for s in stellen_aus_mail(pfad)}
            except Exception as fehler:  # kaputte .eml: liegen lassen statt den ganzen Lauf abzubrechen
                print(f"  {pfad.name} nicht lesbar ({type(fehler).__name__}), bleibt liegen.")
                liegen += 1
                continue
            if not alarme:
                if any(q in absender for q in LESBAR):
                    sonstiges.append(uid)
                else:
                    liegen += 1
            elif any(gehoert_hierher(a) for a in alarme):
                mein.append(uid)
            else:
                liegen += 1  # Alarm steht nicht in MEINE_ALARME

        if not probe:
            for liste, label in ((mein, LABEL_MEIN), (sonstiges, LABEL_SONSTIGES), (bewerbung, LABEL_BOERSEN_BEWERBUNG)):
                if liste:
                    uid_befehl(mail, "store", liste, "+X-GM-LABELS", f'"{imap_utf7(label)}"')
                    uid_befehl(mail, "store", liste, "+FLAGS", "(\\Seen)")
                    uid_befehl(mail, "store", liste, "-X-GM-LABELS", "\\Inbox")
        wort = "würden verschoben" if probe else "aus dem Posteingang einsortiert"
        print(f"Postfach sortieren: {len(mein)} nach '{LABEL_MEIN}', "
              f"{len(sonstiges)} nach '{LABEL_SONSTIGES}', {len(bewerbung)} Börsen-Bewerbungsbestätigungen nach "
              f"'{LABEL_BOERSEN_BEWERBUNG}' {wort}; "
              f"{liegen} Alarm-Mails bleiben (fremder Alarm, Bestätigung oder noch nicht gespeichert).")
        return 0
    except (socket.timeout, OSError, imaplib.IMAP4.error) as fehler:
        print(f"Postfach sortieren: Fehler ({type(fehler).__name__}).")
        return 1
    finally:
        try:
            mail.logout()
        except Exception:
            pass


if __name__ == "__main__":
    sys.exit(main())
