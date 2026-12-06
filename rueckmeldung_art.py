"""Regelbasierte Einordnung von Arbeitgeber-Mails, genutzt von antworten_pruefen.py und privat_stellen.py.

art_der_mail(betreff, text) liefert "Absage", "Einladung", "Eingangsbestätigung" oder "Antwort".
Entschieden wird nach Betreff UND Inhalt (auch HTML-Mails). Reihenfolge: Absage vor Einladung vor
Eingangsbestätigung; ohne klares Signal "Antwort" (im Zweifel wichtig, lieber prüfen als falsch einsortieren).
ziel_art() entscheidet daraus das Gmail-Label (2 Rückmeldung, 4 Eingang, 5 Konto, 6 Absage).
mail_text(m) holt den lesbaren Text (text/plain, sonst HTML ohne Tags), ohne zitierte Vorgänger-Mail.

Lernverlauf (jeder Fehlgriff wurde ein Testfall in test_rueckmeldung_art.py):
- Link-Texte von Terminbestätigungen ("Besprechung verlegen oder absagen", "Termin stornieren") und bedingte
  Floskeln ("Sollten Sie Ihren Termin absagen müssen", "Sollten wir uns nicht melden ...") sind keine Absage.
- Überprüfungscode- und Konto-Mails der Portale sind Bestätigungen, keine Rückmeldung.
- Umlaute auch als ae/oe/ue/ss, Unicode wird normalisiert (zerlegte Umlaute), HTML-Entities werden aufgelöst.
- Hinweise der Jobbörsen ("Erhöhe deine Chancen", "deine Bewerbung ... ist raus") sind höchstens Eingangsbestätigung.
- Bei Antwort-Betreff ("AW:/Re:") zählt für die Einladung nur der Text; bedingte Ablauf-Sätze ("Wenn Sie für ein
  Vorstellungsgespräch ausgewählt werden ...") sind keine Einladung.
- Viele höfliche Absagen ohne Standardfloskel ("suche keine Verstärkung", "komplettes Team", "knapp verfehlt").
"""

import html
import re
import unicodedata  # 27.11.2026: eine Absage hatte zerlegtes ü (u + U+0308), Muster griffen nicht
from email.utils import parseaddr

ABSAGE = [
    r"(?<!oder )\babsage\b", r"\babzusagen\b", r"\babsagen\b",
    r"nicht (mit )?in die (engere|nähere|weitere) (auswahl|wahl)", r"nicht (weiter |mehr |länger )?(zu )?berücksichtig",  # 20.11.: "nicht weiter zu berücksichtigen"
    r"\bandere(n)? (bewerber|kandidat|berater)", r"mit anderen (bewerbung|bewerber|kandidat)",
    # 23.11.2026 (galten als Eingangsbestätigung, weil kein Absage-Muster griff): "Ihr Profil ... nicht dem
    # Kunden vorstellen konnten ... andere Berater", "bedauern, dass wir Ihre Bewerbung nicht in die engere Wahl"
    r"nicht (dem|beim|an den|unserem) kunden (vorstellen|vorzustellen|präsentieren|zu präsentieren|vorschlagen)",
    r"bedauern,? (dass|ihnen mitteilen zu müssen)[^.!?]{0,80}\b(nicht|keine[nr]?)\b",
    r"nicht für (sie|dich|ihre bewerbung|deine bewerbung) entschieden",
    r"(für|zugunsten) (eine[nr]?|andere[nr]?) (andere[nr]? )?(bewerber|kandidat|person|profil)",
    r"uns (leider )?(gegen|anders) entschieden", r"gegen (ihre|deine) bewerbung entschieden",
    r"leider (können|konnten|müssen|mussten|werden) (wir|ich) (ihnen|dir|ihre|deine|keine|nicht)",
    r"leider (keine|nicht) (positive|berücksichtig|weiter)", r"keine positive (rückmeldung|nachricht)",
    r"nicht (weiter )?verfolgen", r"(kann|können) (ich|wir) (leider |derzeit |aktuell |momentan )?(keine|niemanden)",
    # 20.11.2026: "können wir Dir leider keine passende Position anbieten"
    r"(kann|können) (ich|wir) (ihnen|dir) (leider |derzeit |aktuell |momentan |zurzeit )+(keine|nicht)",
    r"entsprechen? (diese |sie |ihre |deine )?(leider )?nicht (in hinreichendem maße )?(den|unseren)\b[^.]{0,40}anforderungen",
    # 02.12.2026 (galt als Eingangsbestätigung): "Bewerbung, die uns leider zu spät erreicht hat.
    # Die Stelle ist derzeit besetzt."
    r"stelle (ist |wurde )?(bereits |inzwischen |derzeit |schon |leider |mittlerweile )*(anderweitig )?besetzt",
    r"(leider )?zu spät (erreicht|eingegangen|angekommen)",
    # 03.12.2026: "Nach Rücksprache mit allen Beteiligten ist jetzt die Wahl nicht auf dich gefallen."
    r"(wahl|entscheidung) [^.!?]{0,20}\bnicht auf (sie|dich|ihre bewerbung|deine bewerbung) gefallen",
    r"anderweitig (besetzt|vergeben|entschieden)", r"nicht (zu )?unseren anforderungen",
    r"unfortunately", r"not (to )?(move|moving) forward", r"other candidates", r"not been successful",
    r"decided to (pursue|proceed with) other",
    # 21.11.2026: "leider bin ich allerdings aktuell gut mit Freelancern im Background ausgestattet.
    # Angestellte möchte ich (derzeit) noch nicht."
    r"leider (bin|sind) (ich|wir)[^.!?]{0,60}\b(gut|ausreichend|bestens|voll) (mit [^.!?]{0,50})?(ausgestattet|aufgestellt|besetzt|versorgt)",
    r"(angestellte|mitarbeiter\w*|festanstellung\w*)[^.!?]{0,30}\b(möchte|möchten|wollen|will|suche|suchen|stelle|stellen) (ich|wir)\b[^.!?]{0,25}\b(noch )?(nicht|keine)\b",
    # 20.11.2026: "Leider ist das Auswahlverfahren bereits beendet, sodass wir Ihnen leider keinen Job anbieten können"
    r"(auswahlverfahren|auswahlprozess|bewerbungsverfahren|bewerbungsprozess|besetzungsverfahren) (ist |wurde )?(bereits |inzwischen |leider |jetzt |nun )*(beendet|abgeschlossen)",
    # 26.11.2026 (galt als Eingangsbestätigung, Betreff "Vielen Dank für Ihre Bewerbung"): "Wir haben den internen
    # Auswahlprozess jetzt beendet ... Leider konnten wir Sie nicht in den engeren Bewerberkreis einbeziehen."
    r"nicht in den (engeren|näheren|weiteren) (bewerber|kandidaten)?kreis",
    r"(ihnen|dir) (leider )?(keine[nr]?|nicht) [^.!?]{0,30}anbieten (können|kann)",
    # Zwei Fälle 30.11.2026 (galten als Antwort): "müssen dir leider mitteilen, dass wir dir die Position ...
    # derzeit nicht anbieten können" / "entschieden, mit anderen Personen in den weiteren Austausch zu gehen",
    # "bedauern Ihnen keine bessere Nachricht geben zu können"
    r"(ihnen|dir) die (position|stelle)\b[^.!?]{0,80}\bnicht (anbieten|zusagen|geben) (können|kann)",
    r"mit anderen (personen|profilen|interessent\w*) [^.!?]{0,40}\b(austausch|prozess|gespräch|auswahl)",
    r"keine bessere nachricht",
    # 28.11.2026 (galt als Eingangsbestätigung): "müssen wir dir jedoch leider mitteilen, dass wir dir zum
    # gegenwärtigen Zeitpunkt keinen Job, der deinen Wünschen und Qualifikationen entspricht, anbieten können."
    r"(ihnen|dir) [^.!?]{0,40}\bkeine[nr]? (job|stelle|position|anstellung|platz)\b[^.!?]{0,80}\banbieten (können|kann)",
    # 19.11.2026: "entschieden den Bewerberprozess in eine andere Richtung fortzusetzen"
    r"in eine andere richtung (fortzusetzen|fortsetzen|weiterzuführen|zu gehen)",
    # 13.11.2026 (lag ungelesen, galt als Eingangsbestätigung): "entschieden, den Bewerbungsprozess fuer
    # diese Position nicht weiterzufuehren"
    r"(bewerbungsprozess|bewerbungsverfahren|auswahlprozess|prozess|bewerbung)\w*\b[^.!?]{0,40}\bnicht (weiter|fort)zuführen",
    # 11.11.2026: "Leider sehen wir ... derzeit keine Möglichkeit, Sie ... einzusetzen" / "Bewerbungsvorgang
    # bei uns abschließen"
    # 12.11.2026: "einer der jetzt vorliegenden Kandidaten (m/w/d) dürfte es dann werden"
    r"\b(einer|eine|einen) der (jetzt |bereits |anderen )*(vorliegenden|vorgeschlagenen) (kandidat|bewerber)",
    r"leider sehen (wir|ich)\b[^.!?]{0,80}\bkeine möglichkeit",
    r"(bewerbungsvorgang|bewerbungsprozess|bewerbungsverfahren) (bei uns |hiermit |damit )*abschließen",
    # 23.11.2026 (galt als Eingangsbestätigung): "Leider bieten wir keine Minijobs mehr an. Wir wünschen ihnen
    # dennoch alles erdenkliche Gute auf der Suche." Nur MIT "leider" bzw. "dennoch/trotzdem" (Gegenbeispiel
    # "Wir bieten keine Minijobs an, sondern ... Midijob" ist eine Rückfrage, keine Absage)
    r"leider (bieten|vergeben|haben|suchen) (wir|ich) (derzeit |aktuell |momentan |zurzeit )?(keine?|nicht)\b[^.!?]{0,60}\b(mehr )?(an|zu vergeben)\b",
    r"wünschen (ihnen|dir|euch) (dennoch|trotzdem|jedoch|aber) [^.!?]{0,60}\b(gute|gutes|erfolg|glück)\w*[^.!?]{0,40}\b(suche|weg|zukunft)",
    # 02.12.2026 (galt als Einladung, weil "zu einem Vorstellungsgespräch eingeladenen Bewerbenden" im
    # Absagesatz steht): "Wir haben uns die Entscheidung nicht leicht gemacht, müssen Ihnen aber leider mitteilen, dass Sie
    # den Sprung in den kleinen Kreis ... nur knapp verfehlt haben." / "bedauern, Ihnen keinen günstigeren Bescheid geben"
    r"(müssen|muss) (wir |ich )?(ihnen|dir|euch) (\w+ )?leider mitteilen",
    r"entscheidung (uns )?nicht leicht gemacht[^.!?]{0,40}\b(müssen|muss|leider)\b",
    r"(sprung|einzug) in [^.!?]{0,100}\bverfehlt", r"\bknapp verfehlt",
    r"bedauern,? (ihnen|dir|euch) keine[nr]? (günstigeren|positiveren|besseren|anderen|erfreulicheren) (bescheid|nachricht|rückmeldung)",
    # 04.12.2026 (Antwort "Re:" galt als Eingangsbestätigung wegen "vielen Dank für Ihre Bewerbung"): "Aktuell
    # suche ich keine Verstärkung in diesem Bereich, auch nicht als Praktikum oder in freier Mitarbeit."
    r"(suche|suchen) (ich|wir) (derzeit |aktuell |momentan |zurzeit |leider )*keine (verstärkung|unterstützung|neuen? (mitarbeiter|kolleg)|mitarbeiter)",
    # 06.12.2026 (galt als Antwort): "Aktuell haben wir keine passende Position zu besetzen."
    r"(haben wir|wir haben|gibt es) (derzeit |aktuell |momentan |zurzeit |leider |bei uns )*keine (passende[n]? |offene[n]? |freie[n]? )?(position|stelle|vakanz)\w*\b[^.!?]{0,30}\b(zu besetzen|frei|offen|zu vergeben)",
    # 05.12.2026 (galt als Eingangsbestätigung): "Derzeit habe ich ein komplettes Team zusammen."
    r"(habe|haben) (ich|wir) (derzeit |aktuell |momentan |zurzeit |leider |bereits )*(ein )?(komplettes|vollständiges|volles|gut besetztes) team",
]
# Bedingte Floskel in Eingangsbestätigungen (12.11.2026, galt als Absage): "Sollten wir uns innerhalb
# der nächsten 4 Wochen nicht bei Ihnen gemeldet haben, gehen Sie bitte davon aus, dass Ihr Profil ... nicht weiter
# berücksichtigt werden konnte." -> der ganze Satz zählt nicht
BEDINGTE_ABSAGE = (r"\b(sollten|falls|wenn|sofern) (wir uns|wir|sie|du|ihr)\b[^.!?]{0,120}\b(nicht|nichts|keine)\b"
                   r"[^.!?]{0,60}\b(gemeldet|melden|hören|gehört|rückmeldung|nachricht)\b[^.!?]*")
EINLADUNG = [
    r"kennen ?(zu ?)?lernen", r"vorstellungsgespräch", r"\b(erst|bewerbungs|telefon|video|kennenlern|vor ort)?gespräch",
    # 22.11.2026: Stellentitel "Interviewer auf Minijob-Basis" ist keine Einladung -> interview(?!er)
    r"\btermin", r"\binterview(?!er)", r"\bcall\b(?! me)", r"\bkalender", r"\bslots?\b", r"\beinlad", r"\beinzuladen",
    r"wann passt (es|ihnen|dir)", r"terminvorschl", r"\bteams[- ](call|meeting|termin|link)", r"\bzoom\b",
    r"\btelefonat", r"calendly", r"\bverfügbarkeit",
    r"besprechung wurde .{0,80}geplant", r"buchungsseite", r"\bbookings?\b", r"\bgebucht",
]
# 02.12.2026 (galt als Einladung): "würde ich damit gerne warten, bis Sie Ihre Verfügbarkeit besser einschätzen
# können" ist keine Terminfrage -> Floskel wird vor der Einladungs-Prüfung entfernt
KEINE_EINLADUNG = [r"(ihre|deine) verfügbarkeit (\w+ )?(besser |genauer )?(einschätzen|absehen|abschätzen|feststeht)",
                   # 04.12.2026 (zwei Eingangsbestätigungen galten als Einladung): "Wenn Sie für ein
                   # Vorstellungsgespräch ausgewählt werden, können Sie ... mit einem Anruf rechnen" / "Sobald wir dein
                   # Profil geprüft haben und dich ... berücksichtigen können, folgt ... die Einladung zu einem Interview"
                   # -> bedingter Ablauf-Satz wird vor der Einladungs-Prüfung entfernt
                   r"\b(wenn|falls|sofern|sobald|sollten?) (sie|du|wir|ihre|deine|ihr|dein)\b[^.!?]{0,160}"
                   r"\b(ausgewählt|berücksichtig\w*|geprüft|gesichtet|engere[nr]? (auswahl|wahl))\b[^.!?]*"]
# 04.12.2026 (Bestätigung galt als Handlung): "vielen Dank fürs ausfüllen des Fragebogens" ist erledigt,
# keine Aufforderung -> Dank-Floskel wird vor der Handlungs-Prüfung entfernt
KEINE_HANDLUNG = [r"dank\w* (\w+ )?(fürs|für das|für die) (ausfüllen|bearbeiten|beantworten|beantwortung|bearbeitung)\b[^.!?]*"]
# Terminbestätigung (Microsoft Bookings, Calendly, Kalendereinladung, 18.11.2026): deren Link-Text
# "um diese Besprechung zu verlegen oder abzusagen" / "Termin stornieren" ist KEINE Absage -> wird vor der Prüfung
# durch "terminlink" ersetzt (zählt damit über "termin" als Einladung, also Label 2 statt 6)
TERMIN_VERWALTEN = [
    r"\b(verlegen|verschieben|umbuchen|ändern|neu planen|bearbeiten) ?(oder|und|/|bzw\.?) ?(abzusagen|absagen|stornieren|zu stornieren|zu storniere?n)\b",
    r"\b(abzusagen|absagen|stornieren) ?(oder|und|/|bzw\.?) ?(zu )?(verlegen|verschieben|umbuchen|ändern|neu planen)\b",
    r"\b(termin|besprechung|buchung|meeting|gespräch|call|event|einladung)\w* (absagen|stornieren|abzusagen|verwalten)\b",
    r"\b(absagen|stornieren|abzusagen)\b[^.!?\n]{0,40}\b(termin|besprechung|buchung|meeting)",
    r"\b(cancel|reschedule)\b[^.!?\n]{0,40}\b(meeting|booking|appointment|event|invitation)",
    r"\b(meeting|booking|appointment|event)\b[^.!?\n]{0,20}\b(cancel|reschedule)",
    # 20.11.2026 (Terminbestätigung): "Sollten Sie Ihren Termin kurzfristig absagen müssen, ..."
    r"\b(sollten|falls|wenn|sofern) (sie|du)\b[^.!?\n]{0,60}\b(absagen|abzusagen|verschieben|stornieren)\b",
]
# Hinweise der Jobbörsen (StepStone "Erhöhe deine Chancen aufs Job-Interview", "deine Bewerbung ... ist raus",
# 21.11.2026: zählten als Einladung bzw. Antwort): keine Rückmeldung eines Arbeitgebers, höchstens Eingangsbestätigung
BOERSEN_HINWEIS = [r"erhöhe deine chancen", r"deine bewerbung (als [^.!?]{0,150})?ist raus",
                   r"ihre bewerbung wurde weitergeleitet"]  # Indeed "Bewerbung über Indeed: ..." (21.11.2026)
BOERSEN_ABSENDER = ("stepstone.de", "stepstone.com", "indeed.com", "indeedemail.com", "linkedin.com", "xing.com",
                    "jobware.de", "monster.de")
# Reine Werbung der Jobbörsen (Betreff): wird von antworten_pruefen.py gar nicht als Rückmeldung erfasst
BOERSEN_WERBUNG = [r"erhöhe deine chancen", r"passt auch gut zu", r"ähnliche jobs", r"jobs für dich", r"profil vervollständig"]
# Job-Empfehlungen der Karriereportale von Firmen, egal welcher Absender ("<Vorname>, this job is a match!"
# stand am 06.12.2026 als Antwort in Label 2)
PORTAL_WERBUNG = [r"this job is a match", r"jobs? (that )?match(es)? (your|you)", r"new jobs? for you", r"jobempfehlung",
                  r"passende jobs für (sie|dich)", r"neue stellen für (sie|dich)"]
# Betreff, der klar eine Eingangsbestätigung ist (20.11.: Text beschreibt den Ablauf mit "kennenlernen",
# "Videointerview"): zählt vor der Einladung, aber nach der Absage
# 22.11.2026: Betreff "Auto-Reply Ticketnr. ...: Bewerbung als Interviewer" galt als Einladung
EINGANG_BETREFF = (r"eingangsbestätigung|\beingang (ihrer|deiner) bewerbung|zusammenfassung (ihrer|deiner) bewerbung|"
                   r"\bauto-?reply\b|^automatische antwort|^abwesenheitsnotiz|"
                   # 05.12.2026: "Eingang bestätigt: Deine Bewerbung ..." galt als Einladung (Ablauf "Kennenlernen")
                   r"\beingang (\w+ )?bestätigt\b|^bewerbung erhalten\b")
# Überprüfungs-/Anmeldecode (Bookings "Überprüfen Ihrer E-Mail-Adresse", Portale): zählt als Eingangsbestätigung
VERIFIZIERUNG = [
    r"überprüfungscode", r"verifizierungscode", r"bestätigungscode", r"sicherheitscode", r"einmalcode",
    r"einmal-code", r"anmeldecode", r"verification code", r"security code", r"one-time (pass)?code",
    r"überprüfen (sie )?ihrer? e-mail-adresse", r"e-mail-adresse (zu )?(überprüfen|verifizieren|bestätigen)",
    r"kandidatenkonto", r"\bkonto (zu )?(verifizieren|aktivieren|bestätigen)", r"bestätigen sie ihr konto",  # Portal-Konten 20.11.
    r"verify your (e-?mail|email address)", r"ihr (überprüfungs|verifizierungs|bestätigungs)?code lautet",
    # softgarden "Passwort erstellen" 04.12.2026 (art galt als Antwort): Konto-Mail, kein Arbeitgeber-Text
    r"passwort für (den|ihr|dein|das) (neuen? )?(account|konto|benutzerkonto|profil) zu erstellen",
    r"passworterstellung", r"define-password",
]
# Handlung nötig (Unterlagen fehlen o. ä.): zählt als "Antwort", nie als Eingangsbestätigung
HANDLUNG = [
    r"bitte (ergänze|ergänzen sie|vervollständige|reiche|reichen sie|sende|senden sie|schicke|schicken sie|lade|laden sie)",
    r"(fehlen|fehlende|fehlenden) (noch )?(einige |weitere )?(informationen|unterlagen|angaben|dokumente)",
    r"noch (folgende|weitere|fehlende) (unterlagen|dokumente|angaben)",
    # 23.11.2026 (galt als Eingangsbestätigung): "Wenn das für Sie infrage kommt, freuen wir uns über eine
    # kurze Rückmeldung." -> Rückfrage des Arbeitgebers, Bewerber muss antworten
    r"freuen (wir|ich) (uns|mich) über (eine |ihre |deine )?(kurze |baldige )?(rückmeldung|antwort|nachricht)",
    r"(wenn|falls|sofern) (das|dies) für (sie|dich) (infrage|in frage) kommt",
    # 01.12.2026 (galt als Eingangsbestätigung): Infovideo ansehen + Fragebogen mit Zugangscode ausfüllen,
    # "Wir bitten um eine zeitnahe Rückmeldung beziehungsweise um die zeitnahe Bearbeitung"
    r"bitten (wir |ich )?(sie |dich )?um (eine |die |ihre |deine )?(zeitnahe|baldige|kurze) (rückmeldung|bearbeitung)",
    # 04.12.2026 (galt wegen "erhalten" als Eingangsbestätigung): Testauswertung "Ihr Testbogen ... ist bei uns
    # eingetroffen und korrigiert worden", "In dieser erhalten Sie einen Vertragslink zum Bestätigen"
    r"vertrags?link", r"vertrag\w* (zum |zu )?(bestätigen|unterschreiben|unterzeichnen)",
    r"(test|testbogen|prüfung|fragebogen)\w* [^.!?]{0,60}\bkorrigiert",
    r"(ausfüllen|bearbeitung|beantwortung) (des|eines) (\w+ )?fragebogens", r"fragebogen [^.!?]{0,60}ausfüllen",
]
EINGANG = [
    r"eingangsbestätigung", r"\beingegangen", r"\bangekommen", r"\berhalten\b", r"\bempfangen",
    r"(vielen )?danke? (dir |ihnen |euch )?(schön |sehr )?für (ihre|deine|dein|ihr) (bewerbung|interesse)",
    # 20.11.2026: mehrere Bestätigungen und eine Abwesenheitsnotiz blieben "Antwort"
    r"dank,? dass (sie|du) (uns )?(ihre|deine) bewerbung", r"für (ihre|deine) bewerbung [^.!?]{0,60}bedanken",
    r"(ihre|deine) (bewerbung|unterlagen) (zu |umgehend |sorgfältig |gründlich )*(prüfen|sichten)",
    r"(uns|sich) [^.!?]{0,40}in verbindung (setzen|treten)", r"(uns|sich) [^.!?]{0,40}zurück ?melden",
    r"was passiert jetzt", r"datenschutz im bewerbungsverfahren", r"bewerbung (erfolgreich )?abgesendet",
    r"link, mit (dem|welchem) (die|ihre|deine) bewerbung", r"automatisch (\w+ )?generierte nachricht",
    r"automatic reply", r"erfolgreich zugestellt", r"received your (message|mail)",
    r"melden uns", r"(prüfen|sichten) (ihre|deine) (bewerbung|unterlagen)", r"automatische antwort", r"abwesen",
    r"bedanken uns (\w+ )?für (ihre|deine|die)", r"dank (\w+ )?für die zusendung", r"eingang .{0,60}bestätig",
    r"erfolgreich .{0,50}(übermittelt|versendet|eingereicht|abgeschickt)", r"(wird|werden) sich .{0,40}melden",
    r"(setzen|setzt) (uns|sich) .{0,40}in verbindung", r"auf dem laufenden", r"received your (job )?application",  # 20.11.
    r"thank you for (your )?appl", r"validation request", r"bestätigen sie ihre e-mail",
    # d.vinci-Portal 10.11.2026 galt als Antwort: "vielen Dank für das Interesse an der Position ... Eine Rückmeldung
    # erfolgt so bald wie möglich ... melden sich zeitnah zurück"
    r"danke? (\w+ )?für das interesse an", r"rückmeldung erfolgt", r"melden (uns|sich) [^.!?]{0,30}zurück",
    # 22.11.2026: Portal "für Deine Bewerbung ... danken wir Dir ... bitten wir Dich um etwas Geduld",
    # "Wir bestätigen den Eingang Ihrer Unterlagen" (Betreff "Re: ...") blieben in Label 2
    r"für (ihre|deine) bewerbung [^.!?]{0,150}danken (wir|ich)", r"bitten (wir|ich) (sie|dich) um (etwas )?geduld",
    r"bestätigen (\w+ )?(den )?eingang", r"dies ist eine automatische (e-?mail|nachricht|antwort)",
    # 04.12.2026 (galt als Antwort): "Ihre Bewerbung ist bei uns eingetroffen. ... bitten Sie daher, sich etwas
    # zu gedulden und werden uns bei Ihnen melden."
    r"(bewerbung|unterlagen) (ist|sind) (\w+ )?(bei uns |gut )*eingetroffen", r"sich (\w+ )?zu gedulden",
    r"werden uns [^.!?]{0,30}\bmelden",
    # Zwei Fälle 04.12.2026 (galten als Antwort): "Deine Unterlagen sind sicher bei uns gelandet ... und
    # uns dann bei dir melden" / "Ihre Antworten wurden bei uns gespeichert. Wir werden uns in kürze bei Ihnen ... melden"
    r"(bewerbung|unterlagen) (ist|sind) [^.!?]{0,30}\bgelandet",
    r"(antworten|angaben|daten|unterlagen) wurden (\w+ )?(bei uns |erfolgreich )*gespeichert",
    r"\buns (\w+ ){0,3}bei (ihnen|dir|euch) (zurück)?melden",
]
# Eindeutige Eingangsbestätigung: zählt auch bei Betreff "Re:/AW:" (Autoreply auf die Bewerbungsmail, 22.11.2026)
EINGANG_STARK = [r"eingangsbestätigung", r"eingang .{0,60}bestätig", r"bestätigen (\w+ )?(den )?eingang",
                 r"automatische antwort", r"automatic reply", r"automatisch (\w+ )?generierte nachricht",
                 r"dies ist eine automatische (e-?mail|nachricht|antwort)", r"abwesen", "Betreff"]
# Konto-/Registrierungs-/Passwort-Mails der Bewerbungsportale (21.11.2026): eigenes Label "5 Konto-Bestätigungen"
# (vorher in 4 oder sogar 2: Passwort-Mails, "We have created an account", "Dein Bewerberkonto",
# "Bewerbungsprofil aktiviert", "database entry"). Entschieden nach dem BETREFF.
KONTO_BETREFF = (r"passwort|password|kennwort|willkommen|welcome|registrier|benutzerkonto|bewerberkonto|kandidatenkonto|"
                 r"karriere-?profil|bewerbungsprofil|\bzugang (zum|zur|für)\b|anmeldedaten|\baccount\b|\bkonto\b|"
                 r"e-mail-adresse|daten wurden aktualisiert|bewerbung bestätigen|bestätige deine bewerbung|"
                 r"bewerbung abschließen|database entry|profilname")


def _umlaut(muster):
    """Umlaute im Muster auch als ae/oe/ue/ss zulassen (Mails ohne Umlaute, z. B. concludis-Portal 20.11.2026:
    "Leider muessen wir Ihnen mitteilen ... nicht weiter beruecksichtigen koennen")."""
    for u, e in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        muster = muster.replace(u, f"(?:{u}|{e})")
    return muster


def _treffer(muster, t):
    return next((m for m in muster if re.search(_umlaut(m), t)), None)


def absender_adresse(von):
    """Mail-Adresse aus einer (dekodierten) From-Zeile. 04.12.2026: Absage von "Muster, Erika
    <erika.muster@beispiel-gmbh.de>" blieb liegen: nach dem Dekodieren steht das Komma ungeschützt im Namen, parseaddr liefert
    dann ('', '') und die Mail passte zu keiner Bewerbung. Darum Rückfall auf <...> bzw. die erste Adresse im Text."""
    adr = parseaddr(von or "")[1]
    if "@" in adr:
        return adr
    m = re.search(r"<\s*([^<>\s@]+@[^<>\s@]+)\s*>", von or "") or re.search(r"[\w.+'-]+@[\w-]+(?:\.[\w-]+)+", von or "")
    return (m.group(1) if m.groups() else m.group(0)) if m else ""


def ist_boersen_werbung(absender, betreff):
    """Werbung/Hinweis einer Jobbörse (StepStone "Erhöhe deine Chancen aufs Job-Interview ...") statt Antwort eines
    Arbeitgebers (21.11.2026: ein solcher Hinweis stand als Einladung in der Liste)."""
    if _treffer(PORTAL_WERBUNG, (betreff or "").lower()):
        return True
    domain = absender_adresse(absender).lower().rpartition("@")[2]
    if not any(domain == d or domain.endswith("." + d) for d in BOERSEN_ABSENDER):
        return False
    return bool(_treffer(BOERSEN_WERBUNG, (betreff or "").lower()))


def _vorbereiten(roh):
    t = re.sub(r"\s+", " ", unicodedata.normalize("NFC", html.unescape(roh)).lower())
    # Portal-Floskel "Termine für ein Vorstellungsgespräch zu- oder abzusagen" ist weder Absage noch Einladung
    t = re.sub(r"\btermine?\b[^.!?]{0,80}?\b(zu-|zusage) ?(oder|und|/) ?ab\w*", " ", t)
    t = re.sub(r"\b(zu-|zusage) ?(oder|und|/) ?ab\w*", " ", t)  # "wir melden uns mit einer Zu- oder Absage"
    return t


def _ohne_terminlinks(t):
    for muster in TERMIN_VERWALTEN:  # Link-Texte "Besprechung verlegen oder absagen" usw. sind keine Absage
        t = re.sub(_umlaut(muster), " terminlink ", t)
    return re.sub(_umlaut(BEDINGTE_ABSAGE), " ", t)  # "Sollten wir uns nicht melden, ... nicht berücksichtigt"


def art_der_mail(betreff, text, grund=False):
    """Absage > Einladung > Eingangsbestätigung > Antwort. Mit grund=True: (art, gefundenes Muster)."""
    t = _vorbereiten(f"{betreff} {text}")
    # Verifizierungsmail (Code, "wird nicht geplant", Signatur "call me!") ist keine Rückmeldung, nur Bestätigung
    # Ebenso Hinweise der Jobbörsen ("Erhöhe deine Chancen", "deine Bewerbung ist raus", 21.11.2026)
    m = _treffer(VERIFIZIERUNG, t) or _treffer(BOERSEN_HINWEIS, t)
    if m:
        return ("Eingangsbestätigung", m) if grund else "Eingangsbestätigung"
    t = _ohne_terminlinks(t)
    m = _treffer(ABSAGE, t)
    if m:
        return ("Absage", m) if grund else "Absage"
    if re.search(_umlaut(EINGANG_BETREFF), (betreff or "").lower()):
        return ("Eingangsbestätigung", "Betreff") if grund else "Eingangsbestätigung"
    # 02.12.2026: Bei Antwort-Betreff ("AW:/Re: 1. Kennenlernen ...") zählt für die Einladung nur der Text, sonst
    # wird jede Antwort im Thread eines früheren Gesprächs zur Einladung
    t_einl = _ohne_terminlinks(_vorbereiten(text or "")) if re.match(r"\s*(aw|re)\s*:", (betreff or "").lower()) else t
    for muster in KEINE_EINLADUNG:
        t_einl = re.sub(_umlaut(muster), " ", t_einl)
    t_handl = t
    for muster in KEINE_HANDLUNG:
        t_handl = re.sub(_umlaut(muster), " ", t_handl)
    for art, muster, tt in (("Einladung", EINLADUNG, t_einl), ("Antwort", HANDLUNG, t_handl),
                            ("Eingangsbestätigung", EINGANG, t)):
        m = _treffer(muster, tt)
        if m:
            return (art, m) if grund else art
    return ("Antwort", "") if grund else "Antwort"


# Handlungs-Mails, die nachweislich erledigt sind: (Teil der Absenderadresse, Teil des Betreffs), klein geschrieben.
# Sie werden wie Eingangsbestätigung bzw. Konto-Mail einsortiert statt als offene Rückmeldung.
# Beispiel: ERLEDIGT = [("beispiel-portal.de", "bitte bestätige deine bewerbung")]
ERLEDIGT = []
# Antwort-Betreff, Handlung nötig: immer Label 2 (außer Absage oder ERLEDIGT)
HANDLUNG_BETREFF = r"bitte bestätige|bewerbung bestätigen|passwort erstellen|bestätigen sie|confirm|bitte aktualisiere"


def ziel_art(absender, betreff, text, erledigt=None):
    """Wohin eine Arbeitgeber-/Portal-Mail gehört (21.11.2026, gemeinsam für privat_stellen.py und antworten_pruefen.py):
    'absage' (Label 6, gelesen), 'rueckmeldung' (Label 2, ungelesen), 'konto' (Label 5, gelesen) oder 'eingang'
    (Label 4, gelesen). Reihenfolge: erledigt > Absage > Einladung/Handlung/AW > Konto > Eingang; im Zweifel 'rueckmeldung'."""
    a, b = (absender or "").lower(), (betreff or "").lower()
    konto_betreff = bool(re.search(_umlaut(KONTO_BETREFF), b))
    if any(x in a and y in b for x, y in (ERLEDIGT if erledigt is None else erledigt)):
        return "konto" if konto_betreff else "eingang"
    art, muster = art_der_mail(betreff, text, grund=True)
    if art == "Absage":
        return "absage"
    # Re:/AW: mit klarer Bestätigung (Autoreply, 22.11.2026)
    autoreply = art == "Eingangsbestätigung" and (muster == "Betreff" or bool(
        _treffer(EINGANG_STARK[:-1], re.sub(r"\s+", " ", unicodedata.normalize("NFC", html.unescape(f"{betreff} {text}")).lower()))))
    if art == "Einladung" or re.search(_umlaut(HANDLUNG_BETREFF), b) or (b.startswith(("aw:", "re:", "wg:"))
                                                                       and not autoreply):
        return "rueckmeldung"
    if art == "Antwort" and muster:  # Handlung nötig ("bitte reichen Sie ... ein")
        return "rueckmeldung"
    if konto_betreff or muster in VERIFIZIERUNG:
        return "konto"
    if art == "Eingangsbestätigung":
        return "eingang"
    return "rueckmeldung"


def _html_zu_text(roh):
    roh = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", roh)
    roh = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", roh)
    roh = re.sub(r"(?i)<blockquote\b.*", " ", roh, flags=re.S)  # zitierte Vorgänger-Mail
    return html.unescape(re.sub(r"<[^>]+>", " ", roh))


def _teil(m, typ):
    for teil in m.walk():
        if teil.get_content_type() == typ:
            roh = teil.get_payload(decode=True)
            if not roh:
                continue
            try:
                return roh.decode(teil.get_content_charset() or "utf-8", "replace")
            except LookupError:
                return roh.decode("utf-8", "replace")
    return ""


def ohne_zitat(text):
    """Schneidet die zitierte eigene Mail ab (sonst zählten Wörter aus dem eigenen Anschreiben wie 'Gespräch')."""
    zeilen = []
    for z in text.splitlines():
        s = z.strip()
        if re.match(r"(-{2,} ?(original|ursprüngliche)|_{5,}|(am|on) .{5,80}(schrieb|wrote)|von: |from: )", s, re.I):
            break
        if not s.startswith(">"):
            zeilen.append(z)
    return "\n".join(zeilen)


def mail_text(m, laenge=4000):
    """Lesbarer Text einer Mail: text/plain, bei fehlendem/kurzem Text das HTML ohne Tags; ohne Zitat."""
    text = _teil(m, "text/plain")
    if len(text.strip()) < 80:
        text = (text + "\n" + _html_zu_text(_teil(m, "text/html"))).strip()
    # html.unescape: manche text/plain-Teile enthalten Entities ("f&uuml;r", 20.11.2026)
    return html.unescape(ohne_zitat(text))[:laenge]
