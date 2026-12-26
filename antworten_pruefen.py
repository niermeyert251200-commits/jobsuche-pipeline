"""Prüft das Gmail-Postfach auf Antworten von Firmen, bei denen eine Bewerbung verschickt wurde.

Grundlage ist daten/bewerbungen_log.csv (Spalte "an" = Empfängeradresse, Spalte "datum").
Für jede verschickte Bewerbung wird nach Mails gesucht, die seit dem Versanddatum von
derselben Adresse oder derselben Firmen-Domain kamen. Neue Treffer werden in
daten/rueckmeldungen_arbeitgeber.csv gespeichert (doppelte Sicherung neben Gmail) und
bekommen in Gmail das Label "<LABEL_RUECKMELDUNG>". Außerdem bekommen gesendete
Bewerbungen das Label "<LABEL_BEWORBEN>", falls es noch fehlt.

Zwei Postfächer: Bewerbungen gehen von BEWERBUNG_ADRESSE raus, Jobalarme kommen bei GMAIL_ADRESSE an (beide mit
App-Passwort in .env). Geprüft werden beide; fehlen die BEWERBUNG_-Einträge, wird nur GMAIL_ADRESSE geprüft.

Zuordnung einer Antwort zur Bewerbung:
- Absender gleich der Empfängeradresse bzw. gleiche Domain (Bindestrich trennt Domain-Teile: "beispiel.de" trifft
  "hr-beispiel.de"); zusätzlich das markante Wort des Firmennamens als ganzer Domain-Teil.
- Mails reiner Bewerbungsportale (Workday, SuccessFactors, softgarden ...) werden nach Firmenname/Stellentitel im
  Text zugeordnet, auch wenn ihr Absender nicht im Log steht (sonst nur mit "Bewerbung" im Betreff als "unklar (Portal)").
- Stellentitel im Betreff entscheidet zuerst über die Firma; dieselbe Mail zweimal (Absender, Betreff, Minute) gibt
  nur eine Zeile; Werbung der Jobbörsen wird übersprungen.
- Firmenwort ab 5 Buchstaben als ANFANG eines Domain-Teils zählt nur, wenn die Firma auch im Text steht.
Absender-Domains von Antworten, die nicht zur Bewerbungsadresse passen, gehören in die Log-Spalte antwort_von.

Aufruf:  .venv/Scripts/python.exe antworten_pruefen.py          (prüft und zeigt alles)
         .venv/Scripts/python.exe antworten_pruefen.py --kurz   (nur Zusammenfassung, für den täglichen Lauf)
         .venv/Scripts/python.exe antworten_pruefen.py --probe  (zeigt neue Treffer, schreibt nichts, setzt keine Labels)
"""

import csv
import imaplib
import re
import socket
import sys
import time
from email import message_from_bytes
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone
from pathlib import Path

from firmen_check import verschickt
from konfig import LABEL_ABSAGE, LABEL_BEWORBEN, LABEL_EINGANG, LABEL_KONTO, LABEL_RUECKMELDUNG, wert
from mail_test import dekodiere, lese_env
from rueckmeldung_art import absender_adresse, art_der_mail, ist_boersen_werbung, mail_text, ziel_art
from sicher_schreiben import zeile_abschliessen

BASIS = Path(__file__).parent
LOG = BASIS / "daten" / "bewerbungen_log.csv"
RUECK = BASIS / "daten" / "rueckmeldungen_arbeitgeber.csv"
ZIEL_LABEL = {"rueckmeldung": LABEL_RUECKMELDUNG, "eingang": LABEL_EINGANG, "konto": LABEL_KONTO,
              "absage": LABEL_ABSAGE}
# Domains, bei denen nur die genaue Adresse zählt (sonst käme jede Mail von dort)
ALLGEMEINE_DOMAINS = {"gmail.com", "googlemail.com", "web.de", "gmx.de", "gmx.net", "outlook.com",
                      "hotmail.com", "t-online.de", "yahoo.de", "yahoo.com", "icloud.com"}
# Konzern-Domains, unter denen auch eigene private Post kommt (Versicherung, Bank, Vergleichsportal): Bewerbungen dort
# zählen nur mit der genauen Adresse, nicht über Domain oder Firmenwort. Kommagetrennt in .env (NUR_ADRESSE_DOMAINS).
NUR_ADRESSE_DOMAINS = {d.strip().lower() for d in wert("NUR_ADRESSE_DOMAINS", "").split(",") if d.strip()}
# Absender von Jobalarmen/Empfehlungen: nie eine Rückmeldung, auch wenn die Domain (z. B. indeed.com) passt
ALARM_ABSENDER = ("jobalert.indeed.com", "match.indeed.com", "jobagent.stepstone.de",
                  "jobs-noreply@linkedin.com", "jobalerts-noreply@linkedin.com", "jobagent@jobware.de",
                  "login@indeed.com")  # Anmeldecodes von Indeed
SPALTEN = ["gefunden_am", "mail_datum", "firma", "von", "betreff", "art", "gesehen", "message_id"]
MONATE = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def imap_utf7(text):
    """Ordner-/Labelnamen mit Umlauten in das IMAP-Format (modifiziertes UTF-7) umwandeln."""
    import base64
    aus, puffer = [], []

    def leeren():
        if puffer:
            b = base64.b64encode("".join(puffer).encode("utf-16-be")).decode().rstrip("=").replace("/", ",")
            aus.append("&" + b + "-")
            puffer.clear()
    for z in text:
        if 0x20 <= ord(z) <= 0x7E:
            leeren()
            aus.append("&-" if z == "&" else z)
        else:
            puffer.append(z)
    leeren()
    return "".join(aus)


def imap_datum(iso):
    d = datetime.strptime(iso[:10], "%Y-%m-%d")  # [:10]: verträgt auch "2026-11-16 13:14"
    return f"{d.day:02d}-{MONATE[d.month - 1]}-{d.year}"


def ordner_mit_flag(mail, flag):
    typ, daten = mail.list()
    for zeile in daten or []:
        text = zeile.decode(errors="replace")
        if flag in text:
            name = re.search(r'"([^"]+)"\s*$', text) or re.search(r"(\S+)\s*$", text)
            return name.group(1)
    return None


# art_der_mail/mail_text: gemeinsame Einordnung mit privat_stellen.py (rueckmeldung_art.py):
# "Absage", "Einladung", "Eingangsbestätigung" oder "Antwort", nach Betreff UND Inhalt (auch HTML-Mails).


def suchwerte(b):
    """Wonach im Absender gesucht wird: genaue Adresse bei Freemail, sonst die Domain (trifft auch Subdomains)."""
    werte = []
    adresse = (b.get("an") or "").strip().lower()
    if "@" in adresse:
        domain = adresse.split("@")[1]
        werte.append(adresse if domain in ALLGEMEINE_DOMAINS | NUR_ADRESSE_DOMAINS else domain)
    werte += [w.strip().lower() for w in (b.get("antwort_von") or "").split(",") if w.strip()]
    return [w for w in werte if w not in NUR_ADRESSE_DOMAINS]


def lese_csv(pfad):
    if not pfad.exists():
        return []
    with open(pfad, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    kurz = "--kurz" in sys.argv
    probe = "--probe" in sys.argv
    bewerbungen = [b for b in lese_csv(LOG) if verschickt(b)]
    bekannt = lese_csv(RUECK)
    bekannte_ids = {r["message_id"] for r in bekannt} | {dublettenschluessel(r["von"], r["betreff"], r["mail_datum"], r["firma"])
                                                        for r in bekannt}

    env = lese_env(BASIS / ".env")
    konten = [("GMAIL_ADRESSE", "GMAIL_APP_PASSWORT")]
    if env.get("BEWERBUNG_ADRESSE") and env.get("BEWERBUNG_APP_PASSWORT"):
        konten.append(("BEWERBUNG_ADRESSE", "BEWERBUNG_APP_PASSWORT"))
    neu, erreicht = [], 0
    for adr_key, pw_key in konten:
        # Ein hängender Gmail-Befehl ließ früher den ganzen Lauf ohne Ausgabe abbrechen, gespeichert wurde nichts.
        # Jetzt: 30 s je IMAP-Befehl, ein hängendes Postfach
        # wird übersprungen (das andere läuft weiter, Ergebnisse werden gespeichert), Fortschritt sofort ausgeben.
        start = time.time()
        try:
            mail = imaplib.IMAP4_SSL("imap.gmail.com", 993, timeout=30)
            mail.login(env.get(adr_key, ""), env.get(pw_key, "").replace(" ", ""))
        except (socket.timeout, OSError, imaplib.IMAP4.error) as fehler:
            print(f"Rückmeldungen: Postfach {adr_key} nicht erreichbar ({type(fehler).__name__}).", flush=True)
            continue
        try:
            pruefe_postfach(mail, bewerbungen, bekannte_ids, neu, probe=probe, privat=adr_key == "BEWERBUNG_ADRESSE")
            erreicht += 1
            print(f"Rückmeldungen: Postfach {adr_key} geprüft ({time.time() - start:.0f} s).", flush=True)
        except (socket.timeout, OSError, imaplib.IMAP4.error) as fehler:  # error: sonst gingen die Funde des anderen verloren
            print(f"Rückmeldungen: Postfach {adr_key} Zeitüberschreitung/Abbruch nach {time.time() - start:.0f} s "
                  f"({type(fehler).__name__}), übersprungen; beim nächsten Lauf wieder.", flush=True)
    if not erreicht:
        return 1
    if probe:
        print(f"PROBE: {len(neu)} neue Rückmeldungen (nichts gespeichert, keine Labels gesetzt):")
        for r in neu:
            print(f"  {r['mail_datum']}  {r['firma']}: {r['art']} | {r['betreff'][:70]} ({r['von']})  {r['message_id']}")
        return 0
    return abschluss(neu, bewerbungen, kurz)


# Bewerbungsportale, deren Absender sich viele Firmen teilen: Hier entscheidet nicht der Absender, sondern
# Firmenname bzw. Stellentitel in Betreff UND Inhalt (eine Absage über ein Portal landete bei einer anderen Firma,
# weil ein allgemeines Wort ihres Namens im Stellentitel des Betreffs stand).
PORTAL_DOMAINS = ("successfactors", "sapsf", "softgarden", "dvinci-hr", "personio", "rexx-systems", "smartrecruiters",
                  "teamtailor", "join.com", "stepstone.de", "indeed.com", "helixjobs", "avature", "talentsconnect",
                  "beesite", "coveto", "regrooter", "concludis", "hrworks", "bewerbung.jobs", "workday", "greenhouse",
                  "recruitee", "lever.co", "hey-career", "scope-recruiting")
UNKLAR = "unklar (Portal)"
# Reine Bewerbungs-/Interview-Portale (keine Jobbörsen, keine Jobabos): Ihre Mails werden auch dann geprüft, wenn der
# Absender in keiner Zeile von bewerbungen_log.csv steht; die Firma kommt dann aus Betreff + Inhalt (eine
# Videointerview-Einladung und eine Konto-Mail solcher Portale blieben sonst liegen).
BEWERBER_PORTALE = ("visiotalent", "finest-jobs", "myworkday", "workday", "successfactors", "sapsf", "personio",
                    "softgarden", "smartrecruiters", "rexx-systems", "rexx-hr", "dvinci", "coveto", "concludis",
                    "teamtailor", "recruitee", "greenhouse", "lever.co", "workable", "avature", "beesite", "hrworks",
                    "talentsconnect", "umantis", "onlyfy", "jobylon", "taleo", "oraclecloud", "icims",
                    "cornerstoneondemand", "hirevue", "cammio", "viasto", "talentlink", "jobvite",
                    "hey-career", "scope-recruiting")
# hey-career/scope-recruiting: Firmenwort steht dort nur im lokalen Teil der Absenderadresse -> als Portal behandeln
# Wörter, die viele Firmennamen teilen und darum keine Firma erkennen lassen
FIRMA_ALLGEMEIN = {
    "die", "der", "das", "und", "the", "of", "für", "gmbh", "mbh", "ag", "kg", "ohg", "co", "se", "ug", "e.v", "ev",
    "haftungsbeschränkt", "gesellschaft", "verwaltungsgesellschaft", "deutsche", "deutschland", "germany",
    "international", "group", "gruppe", "holding", "consulting", "solutions", "services", "service", "business",
    "it", "tech", "technology", "technologies", "innovative", "software", "systems", "digital", "partner", "beratung",
    "personalberatung", "unternehmensberatung", "landesverband", "hessen", "frankfurt", "magistrat", "stadt",
    "insurance", "engineering", "professional", "dienstleistungsholding", "laboratorium", "touristik", "remote"}


def firmenschluessel(firma):
    """Erstes markantes Wort des Firmennamens, z. B. 'muster' aus 'Muster Consulting GmbH', '1&1'."""
    for wort in re.findall(r"[a-zäöüß0-9&]+(?:[.-][a-zäöüß0-9&]+)*", (firma or "").lower()):
        if wort not in FIRMA_ALLGEMEIN and (len(wort) >= 3 or wort in KURZE_FIRMENWOERTER or "&" in wort):
            return wort
    return ""


def _norm(text):
    """Für den Titelvergleich: klein, ohne (m/w/d), nur Buchstaben/Ziffern, einfache Leerzeichen."""
    text = re.sub(r"\b[mwdfx]\s*[/|*,]\s*[mwdfx](\s*[/|*,]\s*[a-z]+)?\b", " ", text.lower())
    return " " + re.sub(r"[^a-z0-9äöüß&]+", " ", text).strip() + " "


def titelkern(stelle):
    """Stellentitel ohne Klammerzusätze (Ort, Req, Wunschort), höchstens die ersten 5 Wörter."""
    worte = _norm(re.sub(r"\([^)]*\)", " ", stelle or "")).split()
    return " ".join(worte[:5]) if len(worte) >= 3 else ""


def firmennamen(b):
    """Woran die Firma im Text zu erkennen ist: markantes Wort des Namens plus eigene Domains aus an/antwort_von
    (z. B. 'mutter-konzern.de' -> 'mutter konzern' für eine Tochterfirma), normalisiert wie _norm."""
    namen = {_norm(firmenschluessel(b["firma"])).strip()}
    for wert in suchwerte(b):
        domain = wert.rpartition("@")[2]
        if "." not in domain or ist_portal("@" + domain) or domain in ALLGEMEINE_DOMAINS | NUR_ADRESSE_DOMAINS:
            continue
        teile = domain.split(".")
        haupt = teile[-2] if len(teile) >= 2 else teile[0]
        if len(haupt) >= 3 and haupt not in FIRMA_ALLGEMEIN:
            namen.add(_norm(haupt).strip())
    # auch SCHLUESSEL_ZU_ALLGEMEIN ("team" aus "XY TEAM GmbH" traf "Ihr Muster-Team" im Mailtext einer anderen Firma)
    zu_allgemein = {d.split(".")[0] for d in NUR_ADRESSE_DOMAINS} | SCHLUESSEL_ZU_ALLGEMEIN
    return {n for n in namen if n and n not in zu_allgemein}


def ist_portal(absender):
    domain = absender.rpartition("@")[2]
    return any(p in domain for p in PORTAL_DOMAINS + BEWERBER_PORTALE)


def ist_bewerber_portal(absender):
    domain = absender.rpartition("@")[2]
    return any(p in domain for p in BEWERBER_PORTALE)


# Firmenwörter mit 4 Buchstaben, die als Domain-Teil zu oft fremd vorkommen (team.linkedin.com, bank..., euro...)
SCHLUESSEL_ZU_ALLGEMEIN = {"team", "bank", "euro", "nice", "info", "mail", "jobs", "data", "work", "next",
                           "plus", "home", "post", "news", "care"}
# Firmennamen mit nur 2 Buchstaben, die trotzdem als Firmenwort zählen sollen (kommagetrennt in .env)
KURZE_FIRMENWOERTER = {w.strip().lower() for w in wert("KURZE_FIRMENWOERTER", "").split(",") if w.strip()}


def schluessel_suche(b):
    """Markantes Wort des Firmennamens als Absender-Suchwert (z. B. 'muster'); Wörter unter 4 Buchstaben nicht, die
    kämen als Teil anderer Domains vor. 4 Buchstaben zählen (eine Einladung von der Firmendomain blieb liegen, weil im
    Log nur das Portal stand), außer SCHLUESSEL_ZU_ALLGEMEIN. Die Zuordnung verlangt weiter einen ganzen Domain-Teil
    (absender_passt: 'abcd' trifft abcd.de, nicht xabcd.de)."""
    s = firmenschluessel(b.get("firma"))
    if any(d.split(".")[0] == s for d in NUR_ADRESSE_DOMAINS):
        return ""
    if len(s) == 4 and s in SCHLUESSEL_ZU_ALLGEMEIN:
        return ""
    return s if len(s) >= 4 and re.fullmatch(r"[a-z0-9-]+", s) else ""


def firma_aus_text(betreff, text, kandidaten, bevorzugt=()):
    """Bewerbung, deren Firma (sonst Stellentitel) eindeutig in Betreff + Inhalt steht; sonst None.
    kandidaten: Bewerbungen vor dem Maildatum; bevorzugt: die, deren Absender passt (bei Gleichstand zuerst)."""
    t = _norm(f"{betreff} {text}")
    firma_treffer = [b for b in kandidaten if any(f" {n} " in t for n in firmennamen(b))]
    titel_treffer = [b for b in kandidaten if titelkern(b.get("stelle")) and f" {titelkern(b['stelle'])} " in t]
    ids_bevorzugt = {id(b) for b in bevorzugt}
    # Stellentitel im BETREFF zuerst (StepStone "deine Bewerbung als <Titel> ist raus" landete bei einer anderen
    # Firma, weil deren Firmenwort irgendwo im Werbetext stand)
    tb = _norm(betreff)
    titel_betreff = [b for b in kandidaten if titelkern(b.get("stelle")) and f" {titelkern(b['stelle'])} " in tb]
    for gruppe in (titel_betreff, [b for b in firma_treffer if id(b) in ids_bevorzugt], firma_treffer, titel_treffer,
                   [b for b in firma_treffer if b in titel_treffer]):
        firmen = {firmenschluessel(b["firma"]) for b in gruppe}
        if len(firmen) == 1:
            # gleiche Firma mehrfach im Log: die Bewerbung mit passendem Titel, sonst die erste
            return next((b for b in gruppe if b in titel_treffer), gruppe[0])
    return None


def oder_suche(schluessel, werte):
    """IMAP-Suchausdruck "irgendeiner der Werte" (OR ist zweistellig und wird vorangestellt)."""
    teile = [f'{schluessel} "{w}"' for w in werte]
    return "OR " * (len(teile) - 1) + " ".join(teile)


def suchbar(wert):
    """Nur Werte, die wie Adresse/Domain aussehen: keine Notizen mit Leerzeichen (stehen teils in antwort_von),
    keine Anführungszeichen/Backslashes (zerbrechen den IMAP-Befehl), nur ASCII (sonst bräuchte SEARCH CHARSET)."""
    return bool(wert) and wert.isascii() and not re.search(r'[\s"\\()]', wert)


def suche_gesammelt(mail, schluessel, werte, seit, paket=50):
    """OR-Suche in Paketen (hält die Befehlszeile und die OR-Verschachtelung klein). Liefert sortierte IDs."""
    ids = set()
    for i in range(0, len(werte), paket):
        typ, erg = mail.search(None, f"({oder_suche(schluessel, werte[i:i + paket])}) SINCE {seit}")
        if typ != "OK":  # sonst gälte der Fehlertext als Liste von Nummern
            raise imaplib.IMAP4.error(f"SEARCH {typ} {str(erg)[:120]}")
        ids.update(erg[0].split() if erg and erg[0] else [])
    return sorted(ids, key=int)


def absender_passt(wert, adresse):
    """Wie IMAP FROM, aber ohne Teilstring-Fehltreffer: "xy.com" trifft nicht "survey.com".
    Adresse: genau gleich. Domain (auch ohne Endung wie "personio"): ganze Domain-Teile, Subdomains zählen.
    Bindestrich trennt ebenfalls ("beispiel.com" trifft "hr-beispiel.com", "muster" trifft
    "career.muster-jobs.com", "hrworks.de" trifft "communication.private-hrworks.de")."""
    if "@" in wert:
        return wert == adresse
    domain = adresse.rpartition("@")[2]
    return f".{wert.replace('-', '.')}." in f".{domain.replace('-', '.')}."


def bewerbung_passt(b, absender):
    """Absender passt zur Bewerbung: Adresse/Domain aus an/antwort_von oder markantes Wort des Firmennamens als
    ganzer Domain-Teil."""
    if any(absender_passt(w, absender) for w in suchwerte(b) if suchbar(w)):
        return True
    s = schluessel_suche(b)
    return bool(s) and absender_passt(s, absender)


def bewerbung_passt_schwach(b, absender):
    """Markantes Firmenwort (ab 5 Buchstaben) als ANFANG eines Domain-Teils (eine Eingangsbestätigung von
    ...@beispieltech.de blieb liegen, im Log stand beispieltech.com, 'beispiel' traf 'beispieltech' nicht als ganzer
    Teil). Schwacher Treffer: zählt nur, wenn die Firma zusätzlich in Betreff/Inhalt steht (firma_aus_text)."""
    s = schluessel_suche(b)
    if len(s) < 5:
        return False
    teile = absender.rpartition("@")[2].replace("-", ".").split(".")
    return any(t.startswith(s) for t in teile[:-1])


def mail_tag(kopf):
    """Tag der Mail in Ortszeit. In der Zeitzone des Absenders (USA, UTC) läge eine Antwort oft am Vortag der Bewerbung
    und würde nie zugeordnet."""
    try:
        zeit = parsedate_to_datetime(kopf["Date"])
        if zeit.tzinfo is None:  # "-0000" heißt UTC
            zeit = zeit.replace(tzinfo=timezone.utc)
        return zeit.astimezone().strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError, OSError):
        return "9999-99-99"


def dublettenschluessel(von, betreff, mail_datum, firma=""):
    """Erkennt dieselbe Mail mit anderer Message-ID (Absender + Betreff + Minute). Auch die Firma muss gleich sein: Portale
    verschicken in einer Minute Mails mehrerer Firmen mit demselben Betreff."""
    if not (mail_datum or "").strip():
        return "dublette|ohne-datum|" + (betreff or "")  # ohne Datum nie zusammenfassen (außer exakt gleich)
    teile = ((von or "").lower().strip(), re.sub(r"\s+", " ", betreff or "").strip(), mail_datum.strip(), firma or "")
    return "dublette|" + "|".join(teile)


def mail_kennung(kopf):
    """Message-ID; fehlt sie, eine feste Ersatzkennung aus Datum/Absender/Betreff (sonst käme die Mail bei jedem Lauf neu)."""
    mid = (kopf["Message-ID"] or "").strip()
    if mid:
        return mid
    import hashlib
    roh = "|".join(str(kopf[k] or "") for k in ("Date", "From", "Subject")).encode("utf-8", "replace")
    return "ohne-id-" + hashlib.sha1(roh).hexdigest()[:16]


def hole_teile(mail, ids, was, paket=50):
    """FETCH für viele Nachrichten gesammelt (Gmail antwortete zeitweise mit ca. 6 s je Befehl,
    einzelne Befehle je Bewerbung dauerten deshalb über 15 Minuten). Liefert {id: rohdaten}."""
    erg = {}
    for i in range(0, len(ids), paket):
        typ, teile = mail.fetch(",".join(x.decode() for x in ids[i:i + paket]), was)
        for teil in teile or []:
            if isinstance(teil, tuple):
                erg[teil[0].split()[0]] = teil[1]
    return erg


def pruefe_postfach(mail, bewerbungen, bekannte_ids, neu, probe=False, privat=False):
    """Gesammelt: wenige IMAP-Befehle je Postfach statt mehrerer je Bewerbung.
    Jede Mail bekommt das Label nach ihrer Art (rueckmeldung_art.ziel_art): Absage -> 6, Eingang -> 4,
    Konto -> 5 (gelesen, aus dem Posteingang), echte Rückmeldung -> 2. Ausnahme Bewerbungspostfach: Mails im
    Posteingang bekommen Label 2, privat_stellen.py --rueckmeldungen sortiert sie danach.
    Im Jobalarm-Postfach verlässt auch eine echte Rückmeldung (Label 2) den Posteingang (bleibt ungelesen), und schon
    bekannte Mails (in rueckmeldungen_arbeitgeber.csv), die noch im Posteingang liegen, werden nachträglich einsortiert."""
    try:
        for label in () if probe else (LABEL_BEWORBEN, *ZIEL_LABEL.values()):
            mail.create(f'"{imap_utf7(label)}"')  # legt das Label an, falls es fehlt (sonst harmloser Fehler)
        mit_datum = [b for b in bewerbungen if b.get("datum")]
        if not mit_datum:
            return
        seit = imap_datum(min(b["datum"] for b in mit_datum))

        # 1. Gesendete Bewerbungen bekommen das Label "Beworben" (eine Suche, ein STORE)
        empfaenger = sorted({b["an"].strip().lower() for b in mit_datum
                             if "@" in (b.get("an") or "") and suchbar(b["an"].strip().lower())})
        gesendet = ordner_mit_flag(mail, "\\Sent")
        if gesendet and empfaenger:
            mail.select(f'"{gesendet}"')
            ids = suche_gesammelt(mail, "TO", empfaenger, seit)
            if ids and not probe:
                mail.store(",".join(i.decode() for i in ids), "+X-GM-LABELS", f'"{imap_utf7(LABEL_BEWORBEN)}"')

        # 2. Antworten: EINE Suche nach allen Absendern (Adresse/Domain aus "an", Portale aus "antwort_von")
        #    in "Alle Nachrichten" (auch archivierte), danach Zuordnung zur Bewerbung hier in Python.
        #    Zusätzlich: markante Firmenwörter und reine Bewerbungsportale (BEWERBER_PORTALE).
        werte = sorted({w for b in mit_datum for w in suchwerte(b) if suchbar(w)}
                       | {s for b in mit_datum if (s := schluessel_suche(b))} | set(BEWERBER_PORTALE))
        if not werte:
            return
        alle_mails = ordner_mit_flag(mail, "\\All")
        mail.select(f'"{alle_mails}"' if alle_mails else "INBOX", readonly=probe)
        ids = suche_gesammelt(mail, "FROM", werte, seit)
        typ, erg = mail.search(None, "X-GM-RAW", '"in:inbox"')  # ein Befehl: was liegt noch im Posteingang?
        im_posteingang = set(erg[0].split() if typ == "OK" and erg and erg[0] else [])
        koepfe = hole_teile(mail, ids, "(BODY.PEEK[HEADER.FIELDS (MESSAGE-ID FROM DATE SUBJECT)])")
        kandidaten = []  # (id, bewerbung)
        for i in ids:
            if i not in koepfe:
                continue  # Kopf nicht geliefert: lieber im nächsten Lauf als mit leerer Kennung anlegen
            kopf = message_from_bytes(koepfe[i])
            nachzuegler = mail_kennung(kopf) in bekannte_ids  # schon erfasst, liegt aber noch im Posteingang
            if nachzuegler and i not in im_posteingang:
                continue
            von = dekodiere(kopf["From"] or "").lower()
            absender = absender_adresse(von)
            if any(a.rstrip(">") in absender for a in ALARM_ABSENDER if not a.endswith(">")):
                continue
            if ist_boersen_werbung(von, dekodiere(kopf["Subject"] or "")):
                continue  # StepStone "Erhöhe deine Chancen aufs Job-Interview ..." ist keine Rückmeldung
            tag = mail_tag(kopf)
            # erste Bewerbung (Reihenfolge im Log), deren Absender passt und die vor der Mail verschickt wurde
            vorher = [b for b in mit_datum if b["datum"][:10] <= tag]  # [:10]: "2026-12-10 08:30" ist derselbe Tag
            passend = [b for b in vorher if bewerbung_passt(b, absender)]
            if not passend and not ist_bewerber_portal(absender):
                schwach = [b for b in vorher if bewerbung_passt_schwach(b, absender)]
                if schwach:
                    kandidaten.append((i, None, schwach, schwach, nachzuegler, True))
                continue
            # Geteilter Portal-Absender (bekanntes Portal oder mehrere Firmen passen): Firma erst nach dem Inhalt
            # bestimmen, sonst die erste passende Bewerbung im Log.
            portal = ist_portal(absender) or len({firmenschluessel(b["firma"]) for b in passend}) > 1
            kandidaten.append((i, None if portal or not passend else passend[0], passend, vorher, nachzuegler, False))
        inhalte = hole_teile(mail, [i for i, *_ in kandidaten], "(BODY.PEEK[])", paket=20)
        treffer = []
        for i, b, passend, vorher, nachzuegler, schwach in kandidaten:
            if i not in inhalte:
                continue
            m = message_from_bytes(inhalte[i])
            mid = mail_kennung(m)
            if mid in bekannte_ids and not nachzuegler:
                continue
            betreff = dekodiere(m["Subject"] or "")
            text = mail_text(m)  # text/plain, sonst HTML ohne Tags; ohne zitierte Vorgänger-Mail
            if b is None:
                b = firma_aus_text(betreff, text, vorher, bevorzugt=passend)
                if b is None and not schwach:  # Firma nur im Absendernamen: "Muster GmbH <noreply@portal>"
                    b = firma_aus_text("", dekodiere(m["From"] or "").rpartition("<")[0], vorher, bevorzugt=passend)
            if schwach and b is None:
                continue  # Firmenwort nur als Anfang der Domain und Firma nicht im Text: keine Rückmeldung
            if b is None and passend and len({firmenschluessel(x["firma"]) for x in passend}) == 1 \
                    and all(x["datum"][:10] == mail_tag(m) for x in passend):
                # Portal-Absender steht nur bei EINER Firma im Log und die Mail kam am Versandtag (Konto-Mail eines
                # Portals ohne Firmennamen im Text). Ältere Bewerbungen nicht, sonst landen Portal-Absagen bei der
                # falschen Firma
                b = passend[0]
            # Portal-Mail ohne passenden Log-Eintrag und ohne erkennbare Firma: nur behalten, wenn es um eine
            # Bewerbung geht (Jobabos/Newsletter der Portale sind keine Rückmeldung)
            if b is None and not passend and not re.search(r"bewerbung|application|interview|bewerber", betreff.lower()):
                continue
            firma = b["firma"] if b else UNKLAR
            try:
                mdatum = parsedate_to_datetime(m["Date"]).strftime("%Y-%m-%d %H:%M")
            except (TypeError, ValueError):
                mdatum = ""
            von_adr = absender_adresse(dekodiere(m["From"] or ""))
            # Gleiche Mail zweimal (selber Absender, Betreff und Minute, einmal mit Anhang)
            # -> nur EINE Zeile; die Kennung merken, damit sie nicht bei jedem Lauf neu auftaucht
            doppelt = dublettenschluessel(von_adr, betreff, mdatum, firma)
            ziel = ziel_art(von_adr, betreff, text)
            if nachzuegler:  # schon in der CSV: nur noch einsortieren
                treffer.append((i, ziel))
                continue
            if doppelt in bekannte_ids:
                bekannte_ids.add(mid)
                treffer.append((i, ziel))
                continue
            bekannte_ids.update({mid, doppelt})
            neu.append({
                "gefunden_am": datetime.now().strftime("%Y-%m-%d %H:%M"),
                "mail_datum": mdatum,
                "firma": firma,
                "von": von_adr,
                "betreff": betreff,
                "art": art_der_mail(betreff, text),
                "gesehen": "nein",
                "message_id": mid,
            })
            bekannte_ids.add(mid)
            treffer.append((i, ziel))
        if treffer and not probe:
            labels_setzen(mail, treffer, privat, im_posteingang)
    finally:
        try:
            mail.logout()
        except Exception:
            pass


def labels_setzen(mail, treffer, privat, im_posteingang):
    """treffer: [(id, ziel)] in "Alle Nachrichten". Label nach Art, siehe pruefe_postfach."""
    gruppen = {}
    for i, ziel in treffer:
        if privat and i in im_posteingang:
            ziel = "rueckmeldung"  # privat_stellen.py --rueckmeldungen sortiert den Posteingang danach
        gruppen.setdefault(ziel, []).append(i)
    for ziel, ids in gruppen.items():
        menge = ",".join(i.decode() for i in ids)
        mail.store(menge, "+X-GM-LABELS", f'"{imap_utf7(ZIEL_LABEL[ziel])}"')
        if ziel != "rueckmeldung":
            mail.store(menge, "+FLAGS", r"(\Seen)")
            mail.store(menge, "-X-GM-LABELS", "\\Inbox")  # wirkt, weil "Alle Nachrichten" ausgewählt ist
        elif not privat and any(i in im_posteingang for i in ids):
            # Jobalarm-Postfach: Rückmeldung bleibt ungelesen, nur raus aus dem Posteingang; Label 2 dient als
            # Posteingang für Rückmeldungen (im Bewerbungspostfach erledigt das privat_stellen.py --rueckmeldungen)
            mail.store(menge, "-X-GM-LABELS", "\\Inbox")


def abschluss(neu, bewerbungen, kurz):
    if neu:
        schreibe_kopf = not RUECK.exists()
        zeile_abschliessen(RUECK)
        with open(RUECK, "a", encoding="utf-8-sig" if schreibe_kopf else "utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=SPALTEN, delimiter=";")
            if schreibe_kopf:
                w.writeheader()
            w.writerows(neu)
    elif not RUECK.exists():
        with open(RUECK, "w", encoding="utf-8-sig", newline="") as f:
            csv.DictWriter(f, fieldnames=SPALTEN, delimiter=";").writeheader()

    alle = lese_csv(RUECK)
    ungesehen = [r for r in alle if r["gesehen"] != "ja"]
    print(f"Rückmeldungen: {len(bewerbungen)} Bewerbungen verschickt, {len(alle)} Antworten insgesamt, "
          f"{len(neu)} neu, {len(ungesehen)} noch nicht besprochen.")
    for r in (ungesehen if kurz else alle):
        print(f"  {r['mail_datum']}  {r['firma']}: {r['art']} | {r['betreff']} ({r['von']})"
              + ("" if r["gesehen"] == "ja" else "  [NEU]"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
