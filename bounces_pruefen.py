"""Findet Bewerbungs-Mails, die nie angekommen sind (Bounce "Delivery Status Notification (Failure)").

Anlass: Eine Initiativbewerbung kam als unzustellbar zurück, im Log stand aber "gesendet" und niemand hat es
gemerkt. Kein Skript las bisher Bounces.

Sucht im Bewerbungspostfach (BEWERBUNG_ADRESSE, von dort gehen die Bewerbungen raus) in "Alle
Nachrichten" nach Mails von mailer-daemon der letzten TAGE Tage, liest die nicht zugestellte Adresse (Kopf
X-Failed-Recipients, sonst Text "nicht an <adresse> zugestellt" / "wasn't delivered to <adresse>") und gleicht sie mit
daten/bewerbungen_log.csv ab (Spalte "an", Status "gesendet ...", noch nicht "UNZUSTELLBAR").
Für jeden Treffer eine Zeile "WARNUNG Bounce: ...". Die Warnung kommt bei jedem Lauf wieder, bis der Status im Log
mit "UNZUSTELLBAR" beginnt (--eintragen setzt das, oder von Hand, sobald die Bewerbung an eine richtige Adresse ging).

Aufruf:  .venv/Scripts/python.exe bounces_pruefen.py              (nur melden)
         .venv/Scripts/python.exe bounces_pruefen.py --eintragen  (Status im Log auf UNZUSTELLBAR setzen)
"""

import csv
import imaplib
import re
import socket
import sys
from datetime import datetime, timedelta
from email import message_from_bytes
from pathlib import Path

from antworten_pruefen import imap_datum, ordner_mit_flag
from firmen_check import verschickt
from mail_test import dekodiere, lese_env
from rueckmeldung_art import mail_text
from sicher_schreiben import ersetzen

BASIS = Path(__file__).parent
LOG = BASIS / "daten" / "bewerbungen_log.csv"
TAGE = 14
ADRESSE = r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
TEXT_MUSTER = [r"nicht an (" + ADRESSE + r") zugestellt", r"(?:wasn't|was not) delivered to (" + ADRESSE + r")",
               r"delivery to the following recipients? failed[^@]{0,40}(" + ADRESSE + r")"]


def fehlgeschlagene_adressen(roh):
    """Nicht zugestellte Empfänger einer Bounce-Mail (klein geschrieben)."""
    m = message_from_bytes(roh)
    adressen = set()
    # Nur verzögert: Gmail versucht es weiter, die Mail ist nicht verloren
    if re.search(r"\(delay\)|delivery delayed|verzögert|\(verzögerung\)", dekodiere(m["Subject"]).lower()):
        return adressen, (m.get("Date") or "")[:31]
    for kopf in m.get_all("X-Failed-Recipients") or []:
        adressen |= {a.lower() for a in re.findall(ADRESSE, kopf)}
    if not adressen:
        text = mail_text(m)
        for muster in TEXT_MUSTER:
            adressen |= {a.lower() for a in re.findall(muster, text, re.I)}
    return adressen, (m.get("Date") or "")[:31]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    eintragen = "--eintragen" in sys.argv
    env = lese_env(BASIS / ".env")
    if not (env.get("BEWERBUNG_ADRESSE") and env.get("BEWERBUNG_APP_PASSWORT")):
        print("Bounces: kein Bewerbungspostfach in .env, nichts geprüft.")
        return 0
    try:
        mail = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=30)
        mail.login(env["BEWERBUNG_ADRESSE"], env["BEWERBUNG_APP_PASSWORT"].replace(" ", ""))
        mail.select(f'"{ordner_mit_flag(mail, chr(92) + "All") or "INBOX"}"', readonly=True)
        seit = imap_datum((datetime.now() - timedelta(days=TAGE)).strftime("%Y-%m-%d"))
        typ, daten = mail.uid("search", None, "SINCE", seit, "FROM", "mailer-daemon")
        uids = (daten[0] or b"").split()
        bounces = []
        if uids:  # eine FETCH für alle (IMAP-Befehle bündeln)
            typ, teile = mail.uid("fetch", b",".join(uids), "(BODY.PEEK[])")
            bounces = [fehlgeschlagene_adressen(t[1]) for t in teile if isinstance(t, tuple)]
        mail.logout()
    except (socket.timeout, OSError, imaplib.IMAP4.error) as fehler:
        print(f"Bounces: Bewerbungspostfach nicht erreichbar ({type(fehler).__name__}).")
        return 1

    with open(LOG, encoding="utf-8-sig", newline="") as f:
        zeilen = [z for z in csv.reader(f, delimiter=";") if any(z)]
    kopf = zeilen[0]
    i_an, i_status, i_firma, i_datum = kopf.index("an"), kopf.index("status"), kopf.index("firma"), kopf.index("datum")
    warnungen, geaendert = 0, 0
    for adressen, wann in bounces:
        for z in zeilen[1:]:
            status = z[i_status]
            if z[i_an].strip().lower() in adressen and verschickt({"status": status}) and not status.startswith("UNZUSTELLBAR"):
                warnungen += 1
                print(f"WARNUNG Bounce: Bewerbung an {z[i_firma]} ({z[i_an]}, {z[i_datum]}) NICHT ZUGESTELLT "
                      f"(Bounce {wann}) -> richtige Adresse suchen, Log anpassen")
                if eintragen:
                    z[i_status] = f"UNZUSTELLBAR (Bounce {wann[:16]}, Adresse existiert nicht), " + status
                    geaendert += 1
    if geaendert:
        with ersetzen(LOG) as f:
            csv.writer(f, delimiter=";").writerows(zeilen)
    print(f"Bounces: {len(bounces)} Bounce-Mails der letzten {TAGE} Tage geprüft, {warnungen} offene unzustellbare "
          f"Bewerbungen" + (f", {geaendert} im Log markiert." if eintragen else "."))
    return 0


if __name__ == "__main__":
    sys.exit(main())
