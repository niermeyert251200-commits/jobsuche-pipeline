# Jobsuche-Pipeline

Eine kleine Daten-Pipeline in Python, die bei der eigenen Jobsuche hilft: Stellen sammeln, bewerten, sortieren.
**Jede Bewerbung wird von Hand gelesen und freigegeben.** Die Pipeline nimmt das Sammeln und Sortieren ab,
nicht die Entscheidung.

## Was sie tut

1. **Sammeln:** Stellen über die öffentliche Jobsuche-Schnittstelle der Bundesagentur für Arbeit und aus
   Jobalarm-Mails (StepStone, Indeed, Jobware, LinkedIn) per IMAP mit gebündelten Abfragen.
2. **Bereinigen:** Dubletten über Plattformen hinweg zusammenführen, Vorfilter nach Ort, Titel und Pflichtberufen.
3. **Bewerten:** jede Stelle nach festen Kriterien mit Begründung (Plus/Minus, Punkte, Empfehlung); Ergebnis als CSV.
   Die Bewertungsvorgabe für einen KI-Agenten steht als Beispiel in `.claude/agents/stellen-bewerter.md`.
4. **Sortieren:** Shortlist als Excel (neueste zuerst, Tage online, Plattform, Status, KI-Bezug).
5. **Rückmeldungen erkennen:** Antworten von Arbeitgebern im Postfach finden, der richtigen Bewerbung zuordnen und
   einordnen (Eingangsbestätigung, Einladung, Absage, Handlung nötig) – regelbasiert, mit über 100 Testfällen.
6. **Aufräumen:** Gmail-Labels setzen, damit der Posteingang frei bleibt (nichts wird gelöscht).

## Ablauf

```mermaid
flowchart TD
    BA[BA-Jobsuche-API] -->|abruf.py| S[daten/stellen.csv]
    S -->|vorfilter.py| V[daten/vorfilter.csv]
    V -->|details.py| D[daten/details/*.md<br/>Anzeigentexte]
    G[Gmail-Label Jobalarm] -->|mail_abruf.py| M[daten/mails/*.eml]
    P[Bewerbungspostfach<br/>Jobabos] -->|privat_stellen.py| M
    M -->|mail_parser.py| MS[daten/mail_stellen.csv]
    D --> B{Bewertung<br/>stellen-bewerter.md}
    MS -->|mail_bewertung.py| B
    B --> BW[daten/bewertungen.csv]
    BW -->|online_pruefen.py| BW
    BW -->|shortlist.py| X[ausgabe/shortlist.xlsx]
    L[daten/bewerbungen_log.csv] -->|firmen_check.py| L
    L -->|antworten_pruefen.py<br/>rueckmeldung_art.py| R[daten/rueckmeldungen_arbeitgeber.csv<br/>+ Gmail-Labels]
    L -->|bounces_pruefen.py| W[Warnung bei unzustellbaren Mails]
    G -->|postfach_sortieren.py| GL[Gmail-Labels Jobalarm/...]
```

Die Bewertung selbst ist kein Skript: Ein KI-Agent bekommt die Stellen paketweise
(`mail_bewertung.py vorbereiten`) zusammen mit der Bewertungsvorgabe und liefert eine CSV zurück, die
`mail_bewertung.py uebernehmen` prüft und anhängt.

## Dateien

| Datei | Aufgabe |
|---|---|
| `konfig.py` | Suchort, Umkreis, Labelnamen (Standardwerte, überschreibbar in `.env`) |
| `abruf.py` | BA-Stellen je Suchbegriff abrufen (seitenweise), neue an `daten/stellen.csv` anhängen |
| `vorfilter.py` | eindeutig unpassende Stellen aussortieren (Titelmuster, Entfernung, Firmen-Grenze) |
| `details.py` | Anzeigentexte der übrig gebliebenen BA-Stellen holen |
| `online_pruefen.py` | prüfen, ob Shortlist-Stellen bei der BA noch online sind |
| `mail_test.py` | IMAP-Anmeldung testen; gemeinsame Hilfsfunktionen (gebündeltes FETCH/STORE) |
| `mail_abruf.py` | Jobalarm-Mails als `.eml` speichern (erst Kopfzeilen, volle Inhalte nur für Neues) |
| `mail_parser.py` | Stellen aus den Alarm-Mails der Portale ziehen, Vorfilter, BA-Dubletten erkennen |
| `mail_bewertung.py` | Mail-Stellen für die Bewertung vorbereiten und Ergebnisse übernehmen |
| `shortlist.py` | Excel-Shortlist mit mehreren Blättern bauen; Status/Notizen bleiben erhalten |
| `firmen_check.py` | höchstens eine Bewerbung je Firma (Firmenteile zählen als eine Firma) |
| `antworten_pruefen.py` | Antworten von Arbeitgebern finden und der Bewerbung zuordnen |
| `rueckmeldung_art.py` | Regeln: Absage / Einladung / Eingangsbestätigung / Antwort und Ziel-Label |
| `privat_stellen.py` | Jobabos und Rückmeldungen im Bewerbungspostfach einsortieren |
| `postfach_sortieren.py` | Jobalarm-Postfach aufräumen (Labels, gelesen, archiviert) |
| `bounces_pruefen.py` | unzustellbare Bewerbungs-Mails erkennen |
| `sicher_schreiben.py` | Dateien erst vollständig in eine Nebendatei schreiben, dann tauschen |
| `alle_tests.py` | alle Tests mit einem Befehl |
| `test_*.py` | Tests ohne Netz und ohne Postfach |

## Einrichtung

Voraussetzung: Python 3 (entwickelt mit 3.14) und ein Gmail-Konto mit IMAP und App-Passwort.

```bash
python -m venv .venv
.venv/Scripts/python.exe -m pip install -r requirements.txt   # unter Linux/macOS: .venv/bin/python
cp .env.beispiel .env                                          # danach Adressen und App-Passwörter eintragen
```

In Gmail einen Filter anlegen, der die Jobalarm-Mails der Portale mit dem Label `Jobalarm` versieht.
Suchbegriffe stehen in `abruf.py` (`SUCHBEGRIFFE`), die zugehörigen Alarmnamen in `mail_parser.py`
(`MEINE_ALARME`); beides ist ein Beispiel-Zielprofil und an die eigene Suche anzupassen.

## Aufrufe

```bash
# Stellen sammeln und vorfiltern
.venv/Scripts/python.exe abruf.py
.venv/Scripts/python.exe vorfilter.py
.venv/Scripts/python.exe details.py
.venv/Scripts/python.exe mail_abruf.py
.venv/Scripts/python.exe mail_parser.py

# Mail-Stellen bewerten lassen (Agent mit .claude/agents/stellen-bewerter.md)
.venv/Scripts/python.exe mail_bewertung.py vorbereiten <ordner> 3
.venv/Scripts/python.exe mail_bewertung.py uebernehmen <ordner>/ausgabe_1.csv

# Shortlist bauen
.venv/Scripts/python.exe online_pruefen.py
.venv/Scripts/python.exe shortlist.py

# Vor einer Bewerbung
.venv/Scripts/python.exe firmen_check.py "Muster GmbH"

# Rückmeldungen und Postfach
.venv/Scripts/python.exe antworten_pruefen.py --probe      # zeigt nur, schreibt nichts
.venv/Scripts/python.exe antworten_pruefen.py --kurz
.venv/Scripts/python.exe privat_stellen.py --rueckmeldungen
.venv/Scripts/python.exe postfach_sortieren.py --probe
.venv/Scripts/python.exe bounces_pruefen.py
```

Alle Tabellen sind CSV mit Semikolon und Kodierung `utf-8-sig`, damit Excel sie direkt öffnet.
Alles Erzeugte liegt in `daten/` und `ausgabe/` und ist per `.gitignore` ausgeschlossen.

## Tests

```bash
.venv/Scripts/python.exe alle_tests.py                 # alle nacheinander
git config core.hooksPath .githooks                    # einmalig: Tests laufen vor jedem Commit mit Python-Dateien
.venv/Scripts/python.exe test_rueckmeldung_art.py      # Einordnung von Arbeitgeber-Mails
.venv/Scripts/python.exe test_antworten_zuordnung.py   # Zuordnung Absender -> Bewerbung
.venv/Scripts/python.exe test_firmen_check.py          # Firmen-Schlüssel und Sperre
.venv/Scripts/python.exe test_remote_ki.py             # Remote-Ausnahme für KI-Stellen
.venv/Scripts/python.exe test_titel.py                 # leere BA-Titel nachtragen
.venv/Scripts/python.exe test_dubletten.py             # gleiche Stellen, zweiter Ort, Filter, Versanddatum, Excel
.venv/Scripts/python.exe test_robust.py                # Abbruch, gesperrte Datei, leere Antworten der BA
.venv/Scripts/python.exe test_sicher_schreiben.py      # Abbruch mitten im Schreiben
.venv/Scripts/python.exe test_postfach.py              # nachgestelltes Postfach: Zeitzonen, Portale, Umlaute
```

GitHub führt alle `test_*.py` bei jedem Pull Request und jedem Push auf `main` selbst aus
(`.github/workflows/tests.yml`). Neue Testdateien laufen automatisch mit, wenn sie bei Fehlern mit einem
Rückgabewert ungleich 0 enden.

Die Tests brauchen weder Netz noch Postfach. Alle Firmen, Personen und Adressen in den Testdaten sind erfunden;
die Testfälle sind echten Fehlfällen nachgebaut (jeder Fehler wird ein Testfall).

## Technik

Gebaut habe ich die Pipeline zusammen mit KI: Code, Tests und Fehlersuche entstanden im Dialog mit Claude Code (Anthropic). Die Entscheidungen, Regeln und die Prüfung der Ergebnisse lagen bei mir.

Python 3, requests, openpyxl, imaplib; Tests mit eigenen Sonderfällen (`test_*.py`); Zugangsdaten nur in `.env`.

## Was ich daraus gelernt habe

- Regeln schlagen Raten: Lieber „zur Prüfung“ markieren als falsch einsortieren.
- Laufzeit messen: Ein Postfach-Limit (ca. 6 s je IMAP-Befehl) machte aus 2 Minuten 30 – gebündelte Abfragen lösten es.
- Jeder Fehler wird ein Testfall.

## Grenzen

Die Bewertung ist eine Vorauswahl, kein Urteil. Stellenportale werden nicht massenhaft ausgelesen; von Alarm-Mails
sind nur Titel, Firma und Ort bekannt. Die Gmail-spezifischen Teile (Labels, `X-GM-LABELS`) funktionieren nur mit Gmail.
