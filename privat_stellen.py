"""Holt Stellen-Mails aus dem BEWERBUNGS-Postfach (BEWERBUNG_ADRESSE in .env, seit 12.11.2026).

Auf Firmenportalen wird die Bewerbungs-Adresse benutzt; deren Jobabos (z. B. SuccessFactors/
jobs2web "Neue ... veröffentlichte Stellen") und LinkedIn-Jobmails landen dort. Dieses Skript
- erkennt solche Mails im Posteingang (Absender/Betreff, LinkedIn nur mit Links auf /jobs/view/),
- speichert sie als .eml in daten/mails/ (mail_parser.py liest sie mit, Alarmname beginnt mit "Privat"),
- gibt ihnen das Label konfig.LABEL_STELLEN ("<Präfix>/3 Stellenanzeigen"), markiert sie als gelesen und nimmt sie
  aus dem Posteingang (archiviert, NIE gelöscht), genau wie postfach_sortieren.py beim Jobalarm-Postfach
  (der Posteingang soll frei von Stellenanzeigen-Mails bleiben). Rückgängig: in Gmail "In den Posteingang".
Alle anderen Mails werden nicht angefasst. Mails mit Bewerbungs-Labels (1/2) werden übersprungen.

Mit --rueckmeldungen (läuft im täglichen Lauf NACH antworten_pruefen.py): ALLE Mails mit
Label "<Präfix>/2 ..." verlassen den Posteingang (nie gelöscht):
- echte Rückmeldungen (Absage, Einladung/Termin, persönliche Antwort, Handlung nötig wie "Bitte bestätige ...")
  bleiben in "2 Rückmeldung Arbeitgeber" und werden UNGELESEN markiert -> alles Wichtige steht dort fett.
- reine Eingangsbestätigungen kommen gelesen nach "4 Eingangsbestätigungen" (Label 2 wird dort entfernt).
- Konto-/Passwort-/Registrierungs-Mails der Portale kommen seit 21.11.2026 gelesen nach "5 Konto-Bestätigungen".
- Absagen kommen gelesen nach "6 Absagen" (Label 2 wird entfernt, seit 15.11.2026).
Seit 18.11.2026 nach dem TEXT der Mail (Betreff + Inhalt, auch HTML; rueckmeldung_art.py), nicht mehr nach dem
Betreff allein: "Deine Bewerbung bei ..." war oft eine Einladung oder Absage. Im Zweifel Label 2.
Mit --nachpruefen [--probe]: prüft die Mails in "4 Eingangsbestätigungen" erneut und holt falsch einsortierte
Absagen (-> 6, gelesen), Rückmeldungen (-> 2, ungelesen) und Konto-Mails (-> 5, gelesen, seit 21.11.2026) heraus.

Aufruf: privat_stellen.py [--probe] [--rueckmeldungen | --nachpruefen]   (--probe zeigt nur, was passieren würde)
"""

import imaplib
import re
import socket
import sys
import time
from email import message_from_bytes
from pathlib import Path

from antworten_pruefen import imap_utf7
from konfig import LABEL_ABSAGE, LABEL_EINGANG, LABEL_KONTO, LABEL_PRAEFIX, LABEL_RUECKMELDUNG, LABEL_STELLEN
from mail_abruf import ORDNER, PORT, SERVER, dateiname
from mail_parser import Tokens, html_von
from mail_test import dekodiere, hole_uid, lese_env, uid_befehl
from rueckmeldung_art import mail_text, ziel_art
from sicher_schreiben import ersetzen

BASIS = Path(__file__).parent
BEFEHL_TIMEOUT = 20  # Sekunden je IMAP-Befehl (vorher 60: ein hängender Befehl fraß zwei Drittel des Zeitlimits)
WIEDERHOLEN_BIS = 40  # zweiter Versuch nur, wenn der erste nach höchstens so vielen Sekunden scheiterte (Limit: 90 s)
SEIT = "01-Nov-2026"  # ältere Mails sind vor der Umstellung gekommen
ABSENDER_MUSTER = r"jobabo|job-abo|jobalert|job-alert|jobs-noreply|jobs-listings|jobs2web|jobagent|jobmail"
BETREFF_MUSTER = (r"job.?abo|jobalarm|job.?alert|neue stellen|veröffentlichte stellen|stellenangebote für|"
                  r"neue jobs|jobs für (dich|sie)|passende (jobs|stellen)|job.?empfehlung|jobagent")


def ist_stellenmail(absender, betreff, mail_obj):
    a, b = absender.lower(), betreff.lower()
    if "linkedin" in a:
        # Nachrichten von Recruitern und Neues zur eigenen Bewerbung verlinken auch eine Stelle, sind aber keine Alarme
        if re.search(r"inmail|messag", a) or re.search(r"\b(ihrer?|deiner?) bewerbung|your application|nachricht|message", b):
            return False
        return "linkedin.com/comm/jobs/view/" in html_von(mail_obj)
    return bool(re.search(ABSENDER_MUSTER, a) or re.search(BETREFF_MUSTER, b))


def art_privat(absender, betreff, text):
    """'absage' (gelesen in Label 6), 'rueckmeldung' (ungelesen in Label 2), 'konto' (gelesen in Label 5, seit
    21.11.2026; vorher landeten Konto-/Passwort-Mails in 4 oder 2) oder 'eingang' (gelesen in Label 4).
    Entschieden nach Betreff + Inhalt (rueckmeldung_art.ziel_art, dort auch ERLEDIGT); im Zweifel 'rueckmeldung'."""
    return ziel_art(absender, betreff, text)


def rueckmeldungen_sortieren(mail, probe, nachpruefen=False):
    """Alle Mails mit Label 2 aus dem Posteingang: wichtige ungelesen in Label 2, Absagen gelesen in Label 6,
    Bestätigungen gelesen in Label 4. nachpruefen=True: stattdessen die Mails in Label 4 erneut prüfen und nur
    Absagen (-> 6) und Rückmeldungen (-> 2, ungelesen) dort herausholen."""
    if not probe:
        for label in (LABEL_EINGANG, LABEL_ABSAGE, LABEL_KONTO):
            mail.create(f'"{imap_utf7(label)}"')  # existiert es schon, kommt ein harmloser Fehler
    ordner = f'"{imap_utf7(LABEL_EINGANG)}"' if nachpruefen else "INBOX"
    if mail.select(ordner, readonly=probe)[0] != "OK":
        raise imaplib.IMAP4.error(f"SELECT {ordner}")
    _, treffer = mail.uid("search", None, "SINCE", SEIT)
    uids = treffer[0].split() if treffer and treffer[0] else []
    if nachpruefen:
        kandidaten = uids
    else:
        # 16.11.2026 gesammelt: ein FETCH für alle Labels, Inhalte nur der Label-2-Mails in Paketen, STORE/MOVE je Gruppe
        labels = hole_uid(mail, uids, "X-GM-LABELS")
        kandidaten = [u for u in uids if u in labels
                      and f"{LABEL_PRAEFIX}/2" in (labels[u][0] + labels[u][1]).decode("utf-8", "replace")]
    inhalte = hole_uid(mail, kandidaten, "BODY.PEEK[]", paket=20)
    gruppen = {"rueckmeldung": [], "absage": [], "eingang": [], "konto": []}
    for uid in kandidaten:
        if uid not in inhalte:
            continue  # Inhalt nicht geliefert: nicht anfassen
        m = message_from_bytes(inhalte[uid][1])
        betreff, absender = dekodiere(m["Subject"] or ""), dekodiere(m["From"] or "")
        art = art_privat(absender, betreff, mail_text(m))
        gruppen[art].append(uid)
        if probe and not (nachpruefen and art == "eingang"):
            print(f"  {art:<12} {absender[-38:]:<38} | {betreff[:70]}")
    if not probe:
        if gruppen["rueckmeldung"]:
            uid_befehl(mail, "store", gruppen["rueckmeldung"], "-FLAGS", r"(\Seen)")
            uid_befehl(mail, "move", gruppen["rueckmeldung"], f'"{imap_utf7(LABEL_RUECKMELDUNG)}"')
        if gruppen["absage"]:
            uid_befehl(mail, "store", gruppen["absage"], "+FLAGS", r"(\Seen)")
            if not nachpruefen:
                uid_befehl(mail, "store", gruppen["absage"], "-X-GM-LABELS", f'"{imap_utf7(LABEL_RUECKMELDUNG)}"')
            uid_befehl(mail, "move", gruppen["absage"], f'"{imap_utf7(LABEL_ABSAGE)}"')
        if gruppen["eingang"] and not nachpruefen:
            uid_befehl(mail, "store", gruppen["eingang"], "+FLAGS", r"(\Seen)")
            uid_befehl(mail, "store", gruppen["eingang"], "-X-GM-LABELS", f'"{imap_utf7(LABEL_RUECKMELDUNG)}"')
            uid_befehl(mail, "move", gruppen["eingang"], f'"{imap_utf7(LABEL_EINGANG)}"')
        if gruppen["konto"]:  # 21.11.2026: Konto-/Passwort-Mails nach 5 (bei --nachpruefen aus 4 heraus)
            uid_befehl(mail, "store", gruppen["konto"], "+FLAGS", r"(\Seen)")
            if not nachpruefen:
                uid_befehl(mail, "store", gruppen["konto"], "-X-GM-LABELS", f'"{imap_utf7(LABEL_RUECKMELDUNG)}"')
            uid_befehl(mail, "move", gruppen["konto"], f'"{imap_utf7(LABEL_KONTO)}"')
    z = {k: len(v) for k, v in gruppen.items()}
    if nachpruefen:
        print(f"Bewerbungs-Postfach (Nachprüfung Label 4{', nur Probe' if probe else ''}): {z['absage']} Absagen nach "
              f"'6 Absagen', {z['rueckmeldung']} Rückmeldungen ungelesen nach '2 Rückmeldung Arbeitgeber', "
              f"{z['konto']} Konto-Mails nach '5 Konto-Bestätigungen', {z['eingang']} bleiben in '4 Eingangsbestätigungen'.")
        return
    print(f"Bewerbungs-Postfach: {z['rueckmeldung']} Rückmeldungen ungelesen nach '2 Rückmeldung Arbeitgeber', "
          f"{z['absage']} Absagen gelesen nach '6 Absagen', "
          f"{z['eingang']} Eingangsbestätigungen gelesen nach '4 Eingangsbestätigungen', "
          f"{z['konto']} Konto-/Passwort-Mails gelesen nach '5 Konto-Bestätigungen' (raus aus dem Posteingang).")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    probe = "--probe" in sys.argv
    try:
        env = lese_env(BASIS / ".env")
    except FileNotFoundError:
        print("Bewerbungs-Postfach: .env fehlt, übersprungen.")
        return 0
    adresse = env.get("BEWERBUNG_ADRESSE", "")
    passwort = env.get("BEWERBUNG_APP_PASSWORT", "").replace(" ", "")
    if not adresse or not passwort:
        print("Bewerbungs-Postfach: BEWERBUNG_ADRESSE/BEWERBUNG_APP_PASSWORT fehlt in .env, übersprungen.")
        return 0
    # 30.11.2026: Im täglichen Lauf lief privat_stellen.py 90 s in die ZEITÜBERSCHREITUNG und --rueckmeldungen brach nach
    # 65 s mit "Fehler (error)" ab (Gmail antwortete auf das Bewerbungs-Postfach minutenlang kaum bzw. mit NO); einzeln
    # danach je 2-8 s. Darum: kürzeres Limit je IMAP-Befehl, Fehlermeldung mit Text, bei Fehler EIN neuer Versuch mit
    # frischer Verbindung (alles ist wiederholbar: es wird nur sortiert, was noch im Posteingang liegt), Gesamtbudget
    # unter dem Zeitlimit des täglichen Laufs (90 s).
    start = time.monotonic()
    for versuch in (1, 2):
        code, fehler = lauf(adresse, passwort, probe)
        if fehler is None:
            return code
        dauer = time.monotonic() - start
        print(f"Bewerbungs-Postfach: Fehler ({fehler}) nach {dauer:.0f} s, Versuch {versuch}.")
        if versuch == 2 or dauer > WIEDERHOLEN_BIS:
            return 1
    return 1


def lauf(adresse, passwort, probe):
    """Ein Durchgang mit eigener Verbindung. Liefert (code, None) oder (1, 'Typ: Text') bei IMAP-/Netzfehler."""
    try:
        mail = imaplib.IMAP4_SSL(SERVER, PORT, timeout=BEFEHL_TIMEOUT)
        mail.login(adresse, passwort)
    except (socket.timeout, OSError, imaplib.IMAP4.error) as fehler:
        return 1, f"keine Verbindung/Anmeldung, {fehler_text(fehler)}"
    try:
        if "--rueckmeldungen" in sys.argv or "--nachpruefen" in sys.argv:
            rueckmeldungen_sortieren(mail, probe, nachpruefen="--nachpruefen" in sys.argv)
            return 0, None
        stellen_sortieren(mail, probe)
        return 0, None
    except (socket.timeout, OSError, imaplib.IMAP4.error) as fehler:
        return 1, fehler_text(fehler)
    finally:
        try:
            mail.logout()
        except Exception:
            pass


def fehler_text(fehler):
    """Fehlerart plus Text der Server-Antwort (z. B. 'FETCH NO'), gekürzt; enthält keine Zugangsdaten."""
    text = " ".join(str(fehler).split())
    return f"{type(fehler).__name__}: {text[:160]}" if text else type(fehler).__name__


def stellen_sortieren(mail, probe):
    """Stellen-Mails aus dem Posteingang des Bewerbungs-Postfachs nach Label 3 (Ablauf siehe Kopf der Datei)."""
    if not probe:
        mail.create(f'"{imap_utf7(LABEL_STELLEN)}"')  # existiert es schon, kommt ein harmloser Fehler
    if mail.select("INBOX", readonly=probe)[0] != "OK":
        raise imaplib.IMAP4.error("SELECT INBOX")
    _, treffer = mail.uid("search", None, "SINCE", SEIT)
    uids = treffer[0].split() if treffer and treffer[0] else []
    ORDNER.mkdir(parents=True, exist_ok=True)
    gefunden = neu = 0
    # 16.11.2026 gesammelt: Labels + Kopfzeilen aller Mails in einem FETCH je Paket, Inhalte nur für
    # Kandidaten, deren Datei noch fehlt; STORE/MOVE am Ende mit einem UID-Set.
    koepfe = hole_uid(mail, uids, "X-GM-LABELS BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID)]")
    verschieben, offen = [], []  # offen: (uid, absender, betreff), Inhalt muss noch geladen werden
    for uid in uids:
        if uid not in koepfe:
            continue
        labels = koepfe[uid][0].decode("utf-8", "replace")
        if f"{LABEL_PRAEFIX}/1" in labels or f"{LABEL_PRAEFIX}/2" in labels:
            continue
        h = message_from_bytes(koepfe[uid][1])
        absender, betreff = dekodiere(h["From"]), dekodiere(h["Subject"])
        if "linkedin" not in absender.lower() and not (
                re.search(ABSENDER_MUSTER, absender.lower()) or re.search(BETREFF_MUSTER, betreff.lower())):
            continue
        # schon gespeichert (also schon als Stellen-Mail erkannt): Inhalt nicht erneut laden
        if (h["Message-ID"] or "").strip() and (ORDNER / ("privat_" + dateiname(h, b""))).exists():
            gefunden += 1
            verschieben.append(uid)
            continue
        offen.append((uid, absender, betreff))
    inhalte = hole_uid(mail, [u for u, _, _ in offen], "BODY.PEEK[]", paket=20)
    for uid, absender, betreff in offen:
        if uid not in inhalte:
            continue
        roh = inhalte[uid][1]
        mail_obj = message_from_bytes(roh)
        if not ist_stellenmail(absender, betreff, mail_obj):
            continue
        gefunden += 1
        ziel = ORDNER / ("privat_" + dateiname(mail_obj, roh))
        if not ziel.exists():
            neu += 1
            print(f"neu: {absender[:40]} | {betreff[:70]}")
            if not probe:
                with ersetzen(ziel, "wb") as f:      # gleich danach wird die Mail verschoben
                    f.write(roh)
        verschieben.append(uid)
    if not probe and verschieben:
        uid_befehl(mail, "store", verschieben, "+FLAGS", r"(\Seen)")
        # MOVE aus INBOX in das Label = Gmail entfernt "Posteingang" und setzt das Label (nichts wird gelöscht).
        # -X-GM-LABELS \Inbox wirkt nicht, solange INBOX ausgewählt ist (getestet 12.11.2026).
        uid_befehl(mail, "move", verschieben, f'"{imap_utf7(LABEL_STELLEN)}"')
    print(f"Bewerbungs-Postfach: {gefunden} Stellen-Mails aus dem Posteingang nach '{LABEL_STELLEN}' verschoben (gelesen), davon neu gespeichert: {neu}")

if __name__ == "__main__":
    sys.exit(main())
