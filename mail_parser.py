"""Liest die gespeicherten Jobalarm-Mails aus daten/mails/ (Indeed, StepStone, Jobware) und
schreibt alle darin genannten Stellen nach daten/mail_stellen.csv. Jede Stelle steht
genau einmal, auch wenn sie in vielen Mails vorkommt. Der Vorfilter aus vorfilter.py
und eine Liste fachfremder Begriffe sortieren Aushilfen, Fahrer und Co. aus.
Nur Stellen aus Alarmen, die in MEINE_ALARME stehen, werden übernommen (das Postfach kann auch
Alarme für andere Zwecke enthalten); die übrigen werden gezählt und gemeldet."""

import base64
import csv
import datetime
import gzip
import hashlib
import html
import json
import os
import re
import sys
from email import message_from_bytes
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

from abruf import CSV_DATEI as BA_DATEI
from firmen_check import firma_schluessel
from mail_abruf import ORDNER as MAIL_ORDNER
from mail_test import dekodiere
from vorfilter import REMOTE_ORT, ist_ki_stelle, pruefen

ZIEL_DATEI = BA_DATEI.parent / "mail_stellen.csv"
OFFLINE_DATEI = BA_DATEI.parent / "offline.csv"  # von details.py/online_pruefen.py
SPALTEN = ["kennung", "quelle", "alarm", "titel", "firma", "ort", "erstmals_gesehen",
           "zuletzt_gesehen", "anzahl_mails", "ba_refnr", "vorfilter", "grund", "link"]

# Alarme, die zu diesem Projekt gehören. Verglichen wird mit der Spalte "alarm", also
# "Indeed als <Suchbegriff> in <Ort>" bzw. "StepStone <Suchbegriffe> Positionen in <Ort>".
# Ein Eintrag ist ein regulärer Ausdruck, Groß-/Kleinschreibung egal. Stellen aus
# Alarmen, die hier nicht passen, werden übersprungen. Die Liste ist ein Beispiel-Zielprofil.
MEINE_ALARME = [
    r"Wirtschaftsinformatik", r"Business Analyst", r"Prozessautomatisierung",
    r"Prozessmanager", r"\bRPA\b", r"Low.?Code",
    r"Automatisierung, Optimierung, Prozesse optimieren",  # StepStone-Agent mit mehreren Stichwörtern
    r"^Jobware",  # Jobware-JobMails: "Prozess Automatisierung", "Prozess Optimierung", "Optimierung"
    r"^Privat",  # Stellen-Mails aus dem Bewerbungs-Postfach (privat_stellen.py)
    # Seit 19.11.2026 erweiterter Suchrahmen, neue Alarme bei Indeed und StepStone:
    r"Requirements Engineer", r"Data Analyst", r"Prozessmanagement", r"Junior Consultant",
    r"Trainee", r"Product Owner", r"Inhouse Consultant", r"Application Manager", r"IT.?Projektmanager",
    # Seit 02.12.2026: Indeed-Einzelvorschläge zum eigenen Börsen-Profil, siehe stellen_indeed_vorschlag()
    r"^Indeed Profil-Vorschlag",
]
ALARM_INDEED_VORSCHLAG = "Indeed Profil-Vorschlag"

# Seit 01.12.2026: eigene Alarme für Nebenjobs (Service/Gastronomie) bei Indeed und StepStone. Diese
# Stellen werden übernommen, kommen aber NICHT in die Vollzeit-Shortlist/-Bewertung, sondern in eine
# eigene Liste daten/mail_minijobs.csv (MINIJOB_DATEI).
MINIJOB_ALARME = [r"Kellner", r"Servicekraft", r"Servicemitarbeiter", r"Minijob", r"Aushilfe Gastronomie",
                  r"Bankett", r"Gastronomie Aushilfe"]
MINIJOB_DATEI = ZIEL_DATEI.parent / "mail_minijobs.csv"
MINIJOB_GRUND = "Minijob-Alarm (eigene Liste daten/mail_minijobs.csv)"

# Jobware-Alarme haben keinen Ort (bundesweit). Behalten wird nur, was im Rhein-Main-Gebiet
# (etwa 50 km um den Suchort konfig.SUCHORT) liegt; der Rest gilt als "Ort zu weit (Jobware)".
# Die Liste ist eine Beispielkonfiguration für das Rhein-Main-Gebiet.
JOBWARE_ORTE = [
    r"Frankfurt", r"Oberursel", r"Bad Homburg", r"Eschborn", r"Offenbach", r"Friedrichsdorf",
    r"Kronberg", r"K(ö|oe)nigstein", r"Bad Vilbel", r"Neu-Isenburg", r"Dreieich", r"Langen",
    r"Kelkheim", r"Hofheim", r"Hattersheim", r"Sulzbach", r"Schwalbach", r"Steinbach",
    r"Karben", r"Friedberg", r"Usingen", r"Bad Soden", r"Liederbach", r"Kriftel", r"Maintal",
    r"Dietzenbach", r"Heusenstamm", r"Mörfelden", r"Walldorf", r"Egelsbach", r"Rodgau",
    r"Neu-Anspach", r"Wehrheim", r"Niddatal", r"Glashütten", r"Rhein-Main",
    r"Mainz", r"Wiesbaden", r"Darmstadt", r"Hanau", r"Gie(ß|ss)en", r"Aschaffenburg", r"R(ü|ue)sselsheim",
    r"Bad Nauheim", r"Butzbach", r"Idstein", r"Limburg", r"Offenbach", r"Seligenstadt", r"Weiterstadt",
    r"Hochheim", r"Eltville", r"Gro(ß|ss)-Gerau", r"Raunheim", r"Kelsterbach", r"Wetzlar",  # 50 km
    r"deutschlandweit", r"bundesweit",  # remote/Homeoffice zählt nicht als Ort (Arbeit vor Ort bevorzugt)
]

# Verglichen wird das ganze Wort ("Langen" traf Erlangen und Langenhagen); gleichnamige Orte woanders zählen nicht.
ORT_ANDERSWO = r"(?!\s*(\(|an der|bei|/)\s*(Oder|Bay|Baden|Schwaben|Augsburg|Queich|Heidelberg)\w*)"

# Keine Vollzeit-Einstiegsstelle oder Maschinen-/Anlagentechnik: fliegt immer raus.
HART = [
    r"Werkstudent", r"Werksstudent", r"Praktik", r"Ausbildung", r"Duales Studium",
    r"Student", r"\bPhD\b", r"Minijob", r"Aushilfe", r"Nachtschicht", r"Leitstand",
    r"Automatisierungstechn", r"Inbetriebnahme", r"Leittechnik", r"Anlagenbau", r"Maschinenbau",
    # seit 12.11.2026 (LinkedIn/Firmen-Jobabos im privaten Postfach):
    r"Internship", r"\bIntern\b", r"Working Student", r"§ ?84", r"Generalagentur", r"Agenturpartner",
    r"Außendienst", r"Quereinstieg", r"Versicherungen und Finanzen",
]
# Begriffe, die in den Mails häufig sind, aber nichts mit dem Zielprofil zu tun haben.
FACHFREMD = [
    r"Aushilfe", r"Minijob", r"Werkstudent", r"Werksstudent", r"Praktik", r"Ausbildung",
    r"Student", r"Fahrer", r"Kurier", r"Lager", r"Logistik", r"Verkäufer", r"Verkauf",
    r"\bKasse", r"Kassier", r"Warenverräum", r"Reinigung", r"Spül", r"Koch", r"Köchin",
    r"Küche", r"Gärtner", r"Haushälter", r"Haushalt", r"Nanny", r"Pflege", r"Sozialarbeit",
    r"Erzieher", r"Lehrkraft", r"Lehrer", r"Nachhilfe", r"Teacher", r"Arzt", r"Ärztin",
    r"Apotheker", r"Medizinisch", r"Zahn", r"Psycholog", r"Sicherheit", r"Objektschutz",
    r"Rezeption", r"Empfang", r"Service(kraft|mitarbeiter|fachkraft)", r"Kellner",
    r"Gastro", r"Hotel", r"Sandwich", r"Barista", r"Monteur", r"Mechaniker", r"Maschinen",
    r"Produktion", r"Techniker", r"Elektronik", r"Elektriker", r"Hausmeister",
    r"Marketing", r"Social Media", r"Event", r"Promotion", r"Mediengestalt",
    r"Immobilien", r"Property", r"Facility", r"Flugzeug", r"Luftsicherheit",
    r"Buchhalt", r"Steuer", r"Sekretär", r"Assisten[tz]", r"Büro(kraft|aushilfe|mitarbeiter)",
    r"Teilzeit", r"Honorar", r"Freiberuflich", r"Freelance", r"Chauffeur", r"Busfahrer",
    r"Schaffner", r"Sortier", r"Verpack", r"\bPost(?!bank)", r"Zoll", r"Speditio", r"Dispo",
    r"Facharbeiter", r"Housekeeping", r"Pharmakant", r"Bauüberwach", r"Wohnbereich",
    r"Autowäsch", r"Call Center", r"Wareneingang", r"Payroll", r"Entgelt", r"Billing",
    r"Originator", r"Stromsystem", r"Pädagogik", r"Ingenieur", r"Industrial Engineer",
    r"Kanal", r"Verstopfung", r"Automatenbefüll", r"Waiter", r"Chef de Rang", r"Dining",
    r"Kundenservice", r"Support Advisor", r"First Level", r"Hausnotruf", r"Bereitschaftsdienst",
    r"Kletterhalle", r"Quereinsteiger", r"Drittkraft", r"Führungskraft", r"Sachbearbeit",
    r"Kaufmännisch", r"Kauffrau", r"Bürokauf", r"Büromanagement", r"Office Manager",
    r"Verwaltung", r"Fuhrpark", r"Vandalismus", r"Transport", r"Computeraufbereitung",
    r"Japan Desk", r"Rechtsanw", r"Pädagog", r"Assist", r"Warranty", r"Presse", r"Einkauf",
    r"Schadenmanagement", r"Arbeitsvorbereit", r"Warehouse", r"Personalreferent",
    r"Executive", r"Membership", r"Metall", r"Nachmittags", r"Smalltalk", r"PHP",
    r"Web(entwickler|developer)", r"Frontend", r"Backend", r"Contract Manager",
    r"Account Manager", r"Investment", r"Kredit", r"Treasury", r"Tax", r"Compliance",
    r"Wertpapier", r"Meldewesen", r"Betrugsprävention", r"Zahlungsverkehr", r"Finanzexperte",
    r"Systemadministrator", r"System Administrator", r"Administrator", r"Cloud Engineer",
    r"Systems Engineer", r"Database", r"Infrastruktur", r"Infrastructure", r"Secure Messaging",
    r"Security", r"Scrum Master", r"Testautomatis", r"Softwaretest", r"Qualitätsingenieur",
    r"Gremien", r"PR-Referent", r"Stammdaten", r"Mobile-Banking", r"Performance Manager",
    r"Stromsystem", r"MES Project", r"Supply Chain", r"Manufacturing", r"Obst",
]
# Diese Begriffe schlagen FACHFREMD, damit z. B. "Business Analyst Logistik" bleibt.
FACHNAH = [r"Analyst", r"Automatis", r"\bRPA\b", r"Low.?Code", r"Power (Automate|Platform|Apps)",
           r"Prozess", r"Process", r"Digitalisierung", r"\bBI\b", r"\bData\b", r"\bKI\b", r"\bAI\b"]


class Tokens(HTMLParser):
    """Zerlegt HTML in eine Folge von Textstücken; jedes kennt den Link, in dem es steht."""

    def __init__(self):
        super().__init__()
        self.tokens = []   # (text, href oder None)
        self.href = None
        self.ignorieren = 0

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.href = dict(attrs).get("href")
        elif tag in ("style", "script"):
            self.ignorieren += 1

    def handle_endtag(self, tag):
        if tag == "a":
            self.href = None
        elif tag in ("style", "script"):
            self.ignorieren = max(0, self.ignorieren - 1)  # überzähliges </style> nicht negativ zählen

    def handle_data(self, data):
        text = " ".join(html.unescape(data).split())
        if text and not self.ignorieren:
            self.tokens.append((text, self.href))


def html_von(mail_obj):
    for teil in mail_obj.walk():
        if teil.get_content_type() == "text/html":
            roh = teil.get_payload(decode=True)
            if roh is None:
                continue
            try:
                return roh.decode(teil.get_content_charset() or "utf-8", "replace")
            except LookupError:  # unbekannter Zeichensatz im Mail-Kopf
                return roh.decode("utf-8", "replace")
    return ""


def kennung_aus(*teile):
    return hashlib.sha1("|".join(teile).lower().encode()).hexdigest()[:10]


def normalisiert(text):
    """Für den Vergleich: klein, ohne (m/w/d)-Zusätze, nur Buchstaben und Ziffern."""
    text = re.sub(r"\((?=[\s/|,]*[mwdfx])[\s/|,mwdfx]+\)|\(all genders?\)|\(gn\)", " ", text, flags=re.I)
    return re.sub(r"[^a-z0-9äöüß]+", " ", text.lower()).strip()


def alarm_indeed(betreff, tokens=()):
    # "29 weitere Jobs als X in Y", "1 weiterer Job als X in Y", bei nur einem Treffer "1 Job als X in Y".
    betreff = re.sub(r"\s+", " ", betreff)
    treffer = re.search(r"\d+ (?:weiterer? )?Jobs? (als .+?|in .+?)$", betreff)
    if treffer:
        return "Indeed " + treffer.group(1)
    # Seit 19.11.2026 neues Format: "<Suchbegriff> in <Ort>: <Titel> bei <Firma>" (Betreff oft gefaltet).
    # Ohne diese Erkennung hieß der Alarm nur "Indeed", passte nicht zu MEINE_ALARME:
    # Stellen fehlten in mail_stellen.csv und die Mails blieben im Posteingang liegen.
    treffer = re.match(r"([^:]+?) in ([^:]+?): .+ bei .+$", betreff)
    if treffer:
        return f"Indeed als {treffer.group(1)} in {treffer.group(2)}"
    # Seit 26.11.2026 noch ein Format: "<Titel> bei <Firma> und 18 weitere neue Jobs" (kein Suchbegriff im
    # Betreff). Dann steht im Mailtext z. B. "19 Wirtschaftsinformatik Jobs in <Ort>, Hessen".
    for text, _ in tokens:
        treffer = re.match(r"\d+ (.+?) Jobs? in (.+)$", re.sub(r"\s+", " ", text or "").strip())
        if treffer:
            return f"Indeed als {treffer.group(1)} in {treffer.group(2)}"
    return "Indeed"


def stellen_indeed(tokens, betreff):
    """Titel = Link auf eine Stelle, danach Firma und Ort als Text ohne Link.
    Normale Anzeigen tragen eine stabile jk-Kennung; gesponserte (pagead) nicht,
    dort bildet Firma + Titel die Kennung."""
    alarm = alarm_indeed(betreff, tokens)
    for i, (text, href) in enumerate(tokens):
        if not href or len(text) < 5 or not re.search(r"indeed\.com/(rc/clk|pagead/|viewjob)", href):
            continue
        folgend = [t for t, h in tokens[i + 1:i + 4] if h is None]
        firma = folgend[0] if folgend else ""
        jk = re.search(r"[?&]jk=([0-9a-f]+)", href)
        yield {
            "kennung": "indeed-" + (jk.group(1) if jk else kennung_aus(firma, text)),
            "quelle": "Indeed",
            "alarm": alarm,
            "titel": text,
            "firma": firma,
            "ort": folgend[1] if len(folgend) > 1 else "",
            "link": "https://de.indeed.com/viewjob?jk=" + jk.group(1) if jk else href,
        }


def indeed_ziel(href):
    """cts.indeed.com/v3/<gzip+base64> enthält das eigentliche Ziel als JSON {"u": ...}."""
    treffer = re.search(r"cts\.indeed\.com/v3/([A-Za-z0-9_-]+)", href or "")
    if treffer:
        try:
            roh = treffer.group(1)
            daten = json.loads(gzip.decompress(base64.urlsafe_b64decode(roh + "=" * (-len(roh) % 4))))
            return daten.get("u") or href
        except (ValueError, OSError, EOFError):
            pass
    return href


def stellen_indeed_vorschlag(tokens):
    """Indeed-Einzelvorschläge vom Absender match.indeed.com ("Ihr Profil könnte zu dieser Stelle passen",
    Betreff "<Titel> bei <Firma>"). Kein Suchbegriff, sondern Vorschlag zum eigenen Indeed-Profil.
    Der Titel ist der Link mit derselben Adresse wie "Job anzeigen" (cts.indeed.com). Danach steht entweder
    "Firma · Ort" (seit Ende 11.2026) oder Firma und Ort als zwei Texte ohne Link (ältere Mails).
    Bis 02.12.2026 fand der Parser hier keine Stelle, die Mails landeten in "Jobalarm/Sonstiges"."""
    ziel_href = next((h for t, h in tokens if t == "Job anzeigen" and h), None)
    if not ziel_href:
        return
    for i, (text, href) in enumerate(tokens):
        if href != ziel_href or text == "Job anzeigen" or len(text) < 5:
            continue
        folgend = [t for t, h in tokens[i + 1:i + 3] if h is None]
        if folgend and " · " in folgend[0]:
            firma, _, ort = folgend[0].partition(" · ")
        else:
            firma = folgend[0] if folgend else ""
            ort = folgend[1] if len(folgend) > 1 else ""
        ziel = indeed_ziel(href)
        jk = re.search(r"[?&]jk=([0-9a-f]+)", ziel)
        yield {
            "kennung": "indeed-" + (jk.group(1) if jk else kennung_aus(firma.strip(), text)),
            "quelle": "Indeed",
            "alarm": ALARM_INDEED_VORSCHLAG,
            "titel": text,
            "firma": firma.strip(),
            "ort": ort.strip(),
            "link": "https://de.indeed.com/viewjob?jk=" + jk.group(1) if jk else ziel,
        }
        return  # eine Stelle je Mail


def stellen_stepstone(tokens):
    """Firma = Text ohne Link direkt vor dem Titel; Titel = Link auf click.stepstone.de;
    danach Ort und eine Zeile mit Vollzeit/Teilzeit/Homeoffice."""
    alarm = "StepStone"
    for i, (text, _) in enumerate(tokens):
        # "gefunden, die zu deiner Suche nach", bei nur einem Treffer "gefunden, der zu ..."
        if re.match(r"gefunden, d(ie|er) zu deiner Suche nach", text) and i + 3 < len(tokens):
            alarm = "StepStone " + " ".join(t for t, _ in tokens[i + 1:i + 4])
            break
    for i, (text, href) in enumerate(tokens):
        if i == 0 or not href or "click.stepstone.de" not in href or len(text) < 5:
            continue
        firma, firma_href = tokens[i - 1]
        if firma_href is not None:
            continue
        folgend = [t for t, h in tokens[i + 1:i + 3] if h is None]
        arbeitszeit = r"Vollzeit|Teilzeit|Homeoffice|Minijob|Aushilfe|geringfügig"  # Minijob seit 01.12.2026
        if not re.search(arbeitszeit, " ".join(folgend)):
            continue  # kein Stellenkärtchen, sondern z. B. ein Menüpunkt
        # Fehlt der Ort, steht die Arbeitszeit-Zeile direkt nach dem Titel.
        ort = folgend[0] if folgend and not re.search(arbeitszeit, folgend[0]) else ""
        yield {
            "kennung": "stepstone-" + kennung_aus(firma, text),
            "quelle": "StepStone",
            "alarm": alarm,
            "titel": text,
            "firma": firma,
            "ort": ort,
            "link": href,
        }


def stellen_jobware(tokens):
    """Titel und Firma sind zwei Links mit derselben Adresse, danach optional "Gehalt: ..."
    und der Ort als Text ohne Link. Alarm = Suchbegriff nach "Stellenangebote für deine Suche"."""
    alarm = "Jobware"
    for i, (text, _) in enumerate(tokens):
        if text == "Stellenangebote für deine Suche" and i + 2 < len(tokens):
            alarm = "Jobware " + tokens[i + 2][0].strip('"')
            break
    for i, (text, href) in enumerate(tokens[:-1]):
        if not href or "jobmailer.jobware.de" not in href or len(text) < 5:
            continue
        firma, firma_href = tokens[i + 1]
        if firma_href != href or (i > 0 and tokens[i - 1][1] == href):
            continue  # nur der erste von zwei gleichen Links ist der Titel
        folgend = [t for t, h in tokens[i + 2:i + 4] if h is None and not t.startswith("Gehalt")]
        yield {
            "kennung": "jobware-" + kennung_aus(re.sub(r"^über ", "", firma), text),
            "quelle": "Jobware",
            "alarm": alarm,
            "titel": text,
            "firma": re.sub(r"^über ", "", firma),
            "ort": folgend[0] if folgend else "",
            "link": href,
        }


def stellen_linkedin(tokens):
    """LinkedIn-Jobmails (privates Postfach): Titel = Link auf /jobs/view/<id>, danach derselbe Link
    mit "Firma · Ort"."""
    gesehen = set()
    for i, (text, href) in enumerate(tokens[:-1]):
        jid = re.search(r"linkedin\.com/comm/jobs/view/(\d+)", href or "")
        if not jid or jid.group(1) in gesehen or tokens[i + 1][1] != href or " · " not in tokens[i + 1][0]:
            continue
        gesehen.add(jid.group(1))
        firma, _, ort = tokens[i + 1][0].partition(" · ")
        yield {"kennung": "linkedin-" + jid.group(1), "quelle": "LinkedIn", "alarm": "Privat LinkedIn",
               "titel": text, "firma": firma.strip(), "ort": re.sub(r"\s*\(.*?\)$", "", ort).strip(),
               "link": "https://www.linkedin.com/jobs/view/" + jid.group(1)}


def stellen_jobabo(tokens, absender):
    """Jobabos von Firmen-Karriereseiten (z. B. SuccessFactors/jobs2web): Titel-Link, danach derselbe
    Link mit "(Ort, DE, PLZ)". Firma aus dem Pfad (/<Firma>/job/...) oder dem Seitennamen."""
    for i, (text, href) in enumerate(tokens[:-1]):
        folge = tokens[i + 1][0]
        if not href or tokens[i + 1][1] != href or not re.match(r"\(.+\)$", folge) or len(text) < 5:
            continue
        host = re.search(r"https?://([^/]+)/(?:([A-Za-z0-9-]+)/job/)?", href)
        firma = (host.group(2) if host and host.group(2) else
                 re.sub(r"^(www|jobs|karriere|career)\.", "", host.group(1)) if host else absender)
        yield {"kennung": "jobabo-" + kennung_aus(firma, text, folge), "quelle": "Firmen-Jobabo",
               "alarm": "Privat Jobabo " + firma, "titel": text, "firma": firma,
               "ort": folge.strip("()").split(", DE")[0], "link": href}


def stellen_aus_mail(pfad):
    mail_obj = message_from_bytes(pfad.read_bytes())
    absender = dekodiere(mail_obj["From"]).lower()
    betreff = dekodiere(mail_obj["Subject"])
    try:
        datum = parsedate_to_datetime(mail_obj["Date"]).date().isoformat()
    except (TypeError, ValueError, IndexError):
        # Dateiname "2026-11-10_..." oder "privat_2026-11-10_..."; sonst Änderungsdatum der Datei
        treffer = re.search(r"\d{4}-\d{2}-\d{2}", pfad.name)
        datum = treffer.group(0) if treffer else \
            datetime.date.fromtimestamp(pfad.stat().st_mtime).isoformat()
    p = Tokens()
    p.feed(html_von(mail_obj))
    if "match.indeed" in absender:  # Einzelvorschlag zum Profil (seit 02.12.2026 gelesen)
        stellen = stellen_indeed_vorschlag(p.tokens)
    elif "indeed" in absender:
        stellen = stellen_indeed(p.tokens, betreff)
    elif "stepstone" in absender:
        stellen = stellen_stepstone(p.tokens)
    elif "jobware" in absender:
        stellen = stellen_jobware(p.tokens)
    elif pfad.name.startswith("privat_") and "linkedin" in absender:
        stellen = stellen_linkedin(p.tokens)
    elif pfad.name.startswith("privat_"):
        stellen = stellen_jobabo(p.tokens, absender)
    else:
        stellen = []
    for stelle in stellen:
        stelle["datum"] = datum
        yield stelle


def gehoert_hierher(alarm):
    """Wahr, wenn der Alarm in MEINE_ALARME oder MINIJOB_ALARME steht."""
    return any(re.search(m, alarm, re.I) for m in MEINE_ALARME + MINIJOB_ALARME)


def ist_minijob_alarm(alarm):
    return any(re.search(m, alarm, re.I) for m in MINIJOB_ALARME)


def vorfiltern(stelle):
    """Erst die harten Ausschlüsse, dann die Regeln aus vorfilter.py, dann die
    fachfremden Begriffe der Mails (die ein fachnaher Begriff im Titel aufhebt)."""
    titel = stelle["titel"]
    if ist_minijob_alarm(stelle.get("alarm", "")):
        return MINIJOB_GRUND
    ort = stelle.get("ort", "") or ""
    # Seit 02.12.2026: Remote/Homeoffice mit KI-Bezug im Titel zählt auch ohne Rhein-Main-Ort.
    ki_remote = ist_ki_stelle(titel) and any(re.search(m, f"{ort} {titel}", re.I) for m in REMOTE_ORT)
    if stelle.get("quelle") == "Jobware" and not ki_remote and \
            not any(re.search(rf"\b{m}(er)?\b{ORT_ANDERSWO}", ort, re.I) for m in JOBWARE_ORTE):
        return "Ort zu weit (Jobware)"
    if any(re.search(m, titel, re.I) for m in HART):
        return "kein Vollzeit-Einstieg oder Anlagentechnik"
    grund = pruefen({"titel": titel, "entfernung_km": ""})
    if grund:
        return grund
    if any(re.search(m, titel, re.I) for m in FACHFREMD) and \
            not any(re.search(m, titel, re.I) for m in FACHNAH):
        return "fachfremd (Mail)"
    return ""


def ba_schluessel(titel, firma):
    """Titel und Firmenschlüssel aus firmen_check.py: Das erste Wort allein machte "Deutsche A" und "Deutsche B" gleich."""
    schluessel = firma_schluessel(firma)
    return normalisiert(titel), schluessel if " " in schluessel else normalisiert(schluessel).split(" ")[0]


def ba_abgleich(stellen):
    """Trägt die BA-Referenznummer ein, wenn Titel und Firma in stellen.csv stehen (dann wird die Mail-Stelle nicht
    eigens bewertet). Steht die Stelle dort mehrfach, zählt die am selben Ort. Ist die BA-Anzeige offline und die
    Stelle kam danach noch per Mail, ist sie keine Dublette."""
    if not BA_DATEI.exists():
        return
    with open(BA_DATEI, encoding="utf-8-sig", newline="") as f:
        ba = {}
        for z in csv.DictReader(f, delimiter=";", restval=""):
            ba.setdefault(ba_schluessel(z["titel"], z["firma"]), []).append((z.get("ort") or "", z["refnr"]))
    offline = {}
    if OFFLINE_DATEI.exists():
        with open(OFFLINE_DATEI, encoding="utf-8-sig", newline="") as f:
            offline = {z["refnr"]: (z.get("offline_seit") or "")[:10] for z in csv.DictReader(f, delimiter=";")}
    for s in stellen.values():
        schluessel = ba_schluessel(s["titel"], s["firma"])
        treffer = [(ort, refnr) for ort, refnr in (ba.get(schluessel, []) if schluessel[1] else [])
                   if not (offline.get(refnr) and s["zuletzt_gesehen"] > offline[refnr])]
        gleicher_ort = [r for ort, r in treffer if ort and ort.lower() in (s.get("ort") or "").lower()]
        s["ba_refnr"] = (gleicher_ort or [r for _, r in treffer] or [""])[-1]


def bestehende_lesen():
    if not ZIEL_DATEI.exists():
        return {}
    with open(ZIEL_DATEI, encoding="utf-8-sig", newline="") as f:
        return {z["kennung"]: z for z in csv.DictReader(f, delimiter=";")}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    dateien = sorted(MAIL_ORDNER.glob("*.eml")) if MAIL_ORDNER.exists() else []
    if not dateien:
        print("Keine Mails in daten/mails. Zuerst mail_abruf.py ausführen.")
        return 1

    # Alle Mails jedes Mal komplett lesen: Zählung und Datumsspanne entstehen daraus neu.
    # Aus der alten Datei bleibt nur, welche Kennungen schon bekannt waren.
    vorher = set(bestehende_lesen())
    stellen = {}
    je_quelle = {}
    fremd = {}  # Alarmname -> Anzahl Stellen aus Alarmen, die nicht in MEINE_ALARME stehen
    for pfad in dateien:
        for s in stellen_aus_mail(pfad):
            if not gehoert_hierher(s["alarm"]):
                fremd[s["alarm"]] = fremd.get(s["alarm"], 0) + 1
                continue
            je_quelle[s["quelle"]] = je_quelle.get(s["quelle"], 0) + 1
            alt = stellen.get(s["kennung"])
            if alt is None:
                stellen[s["kennung"]] = {
                    **{k: s[k] for k in ("kennung", "quelle", "alarm", "titel", "firma", "ort", "link")},
                    "erstmals_gesehen": s["datum"], "zuletzt_gesehen": s["datum"],
                    "anzahl_mails": 1, "ba_refnr": "", "vorfilter": "", "grund": "",
                }
            else:
                alt["anzahl_mails"] += 1
                # StepStone/Jobware: gleicher Titel und gleiche Firma an zwei Orten haben dieselbe Kennung. Beide Orte
                # merken, sonst entscheidet der zuerst gesehene und die nahe Stelle fällt als "Ort zu weit" weg
                if (s["ort"] or "").lower() not in (alt["ort"] or "").lower():
                    alt["ort"] = ", ".join(o for o in (alt["ort"], s["ort"]) if o)
                alt["erstmals_gesehen"] = min(alt["erstmals_gesehen"], s["datum"])
                alt["zuletzt_gesehen"] = max(alt["zuletzt_gesehen"], s["datum"])

    for s in stellen.values():
        grund = vorfiltern(s)
        s["vorfilter"] = "aussortiert" if grund else "behalten"
        s["grund"] = grund
    ba_abgleich(stellen)

    ZIEL_DATEI.parent.mkdir(exist_ok=True)
    # Erst in eine Nebendatei schreiben, dann tauschen: bei einem Abbruch bleibt die alte Datei heil.
    temp = ZIEL_DATEI.with_name(ZIEL_DATEI.name + ".tmp")
    with open(temp, "w", encoding="utf-8-sig", newline="") as f:
        schreiber = csv.DictWriter(f, fieldnames=SPALTEN, delimiter=";")
        schreiber.writeheader()
        schreiber.writerows(sorted(stellen.values(), key=lambda z: z["zuletzt_gesehen"], reverse=True))
    try:
        os.replace(temp, ZIEL_DATEI)
    except PermissionError:
        temp.unlink(missing_ok=True)
        print(f"Abbruch: {ZIEL_DATEI.name} ist gesperrt (in Excel geöffnet?). Nichts überschrieben.")
        return 1

    minijobs = [s for s in stellen.values() if s["grund"] == MINIJOB_GRUND]
    if minijobs:
        MINIJOB_DATEI.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(MINIJOB_DATEI, encoding="utf-8-sig", newline="") as f:
                mj_vorher = {z["kennung"] for z in csv.DictReader(f, delimiter=";")}
        except FileNotFoundError:
            mj_vorher = set()
        mj_temp = MINIJOB_DATEI.with_name(MINIJOB_DATEI.name + ".tmp")
        with open(mj_temp, "w", encoding="utf-8-sig", newline="") as f:
            schreiber = csv.DictWriter(f, fieldnames=SPALTEN, delimiter=";")
            schreiber.writeheader()
            schreiber.writerows(sorted(minijobs, key=lambda z: z["zuletzt_gesehen"], reverse=True))
        try:
            os.replace(mj_temp, MINIJOB_DATEI)
        except PermissionError:
            mj_temp.unlink(missing_ok=True)
            print(f"Hinweis: {MINIJOB_DATEI.name} ist gesperrt (Excel?), Minijob-Liste nicht aktualisiert.")
        mj_neu = [s for s in minijobs if s["kennung"] not in mj_vorher]
        print(f"Minijob-Alarme (Kellner/Service): {len(minijobs)} Stellen, neu: {len(mj_neu)}")
        for s in sorted(mj_neu, key=lambda z: (z["quelle"], z["firma"].lower())):
            print(f"  MINIJOB {s['quelle']:<9} {s['firma'][:32]:<32} {s['titel'][:60]}  ({s['ort'][:20]})")

    behalten = [s for s in stellen.values() if s["vorfilter"] == "behalten"]
    neu = [s for s in behalten if s["kennung"] not in vorher]
    print(f"Mails gelesen: {len(dateien)}, Stellen darin: "
          + ", ".join(f"{q} {n}" for q, n in sorted(je_quelle.items())))
    if fremd:
        print("Übersprungen, weil der Alarm nicht in MEINE_ALARME steht "
              "(anderer Zweck oder neuer Alarm):")
        for alarm, n in sorted(fremd.items(), key=lambda a: -a[1]):
            print(f"  {n:>4}  {alarm}")
    if not MEINE_ALARME:
        print("Hinweis: MEINE_ALARME in mail_parser.py ist leer, es wird nichts übernommen.")
    print(f"Eindeutige Stellen: {len(stellen)}, behalten: {len(behalten)}, "
          f"aussortiert: {len(stellen) - len(behalten)}, "
          f"davon schon bei der BA: {sum(1 for s in behalten if s['ba_refnr'])}")
    print(f"\nNeu behalten seit dem letzten Lauf: {len(neu)}")
    for s in sorted(neu, key=lambda z: (z["quelle"], z["firma"].lower())):
        ba = f"  [BA {s['ba_refnr']}]" if s["ba_refnr"] else ""
        print(f"  {s['quelle']:<9} {s['firma'][:32]:<32} {s['titel'][:60]}  ({s['ort'][:20]}){ba}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
