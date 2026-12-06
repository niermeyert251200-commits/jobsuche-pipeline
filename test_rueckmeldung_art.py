"""Kleine Tests für rueckmeldung_art.art_der_mail (18.11.2026). Aufruf: .venv/Scripts/python.exe test_rueckmeldung_art.py
Beispieltexte frei nachgebildet und anonymisiert (erfundene Firmen und Adressen)."""

import sys

from rueckmeldung_art import absender_adresse, art_der_mail, ist_boersen_werbung, ziel_art

FAELLE = [
    # Microsoft-Bookings-Bestätigung (Fall 18.11.): Link "verlegen oder abzusagen" ist keine Absage
    ("Bewerber - 30 Minuten Videocall",
     "Diese Besprechung wurde über die Buchungsseite von Recruiterin geplant. Verwenden Sie den folgenden Link, "
     "um diese Besprechung zu verlegen oder abzusagen: Besprechung verwalten<https://bookings.cloud.microsoft/x>",
     "Einladung"),
    # Bookings-Verifizierung (Fall 18.11.): Code + Signatur "call me!" -> Eingangsbestätigung
    ("Überprüfen Ihrer E-Mail-Adresse",
     "Ihr Überprüfungscode lautet 123456. Dies ist eine automatisch generierte Nachricht von der Buchungsseite. "
     "Wenn Sie diese Anforderung nicht gestellt haben, ignorieren Sie sie – diese Besprechung wird nicht geplant. "
     "Senior Talent Acquisition Partner call me! mobile",
     "Eingangsbestätigung"),
    ("Your booking is confirmed", "Interview with Recruiter. Need to make changes? Reschedule or cancel this meeting.",
     "Einladung"),
    ("Terminbestätigung", "Ihr Termin für das Kennenlerngespräch ist gebucht. Termin stornieren: https://x", "Einladung"),
    # Absage 18.11. bleibt Absage
    ("Deine Bewerbung [ID: abc]",
     "Diese Entscheidung haben wir uns nicht leicht gemacht, aber leider können wir dir die gewünschte Position "
     "nicht anbieten.", "Absage"),
    ("Ihre Bewerbung", "Wir haben uns für einen anderen Bewerber entschieden.", "Absage"),
    # Fall 30.11.2026 (galt als Eingangsbestätigung)
    ("Ihre Bewerbung auf unsere Stellenanzeige \"123/B - Einführungsmanager\"",
     "Nach detaillierter Prüfung Ihrer Unterlagen müssen wir Ihnen mitteilen, dass wir Sie bei der Besetzung der "
     "ausgeschriebenen Position nicht mit in die engere Wahl einbeziehen konnten.", "Absage"),
    # Zwei Fälle 30.11.2026 (galten als Antwort)
    ("Deine Bewerbung als Junior IT-Management Process Advisory (m/w/d)",
     "Wir haben deine Unterlagen sorgfältig geprüft und müssen dir leider mitteilen, dass wir dir die Position als "
     "Junior IT-Management Process Advisory (m/w/d) derzeit nicht anbieten können.", "Absage"),
    ("Ihre Bewerbung bei der Muster GmbH",
     "Es ist uns nicht leicht gefallen eine Entscheidung zu treffen. Wir haben uns entschieden, mit anderen Personen "
     "in den weiteren Austausch zu gehen. Wir bedauern Ihnen keine bessere Nachricht geben zu können.", "Absage"),
    # Fall 26.11.2026 (galt als Eingangsbestätigung)
    ("Vielen Dank für Ihre Bewerbung bei Beispiel Consulting [BWID:2026_000001]",
     "heute möchten wir uns noch einmal für die Zusendung Ihrer Bewerbungsunterlagen bedanken. Wir haben den internen "
     "Auswahlprozess jetzt beendet und unsere Vorauswahl ist abgeschlossen. Leider konnten wir Sie nicht in den engeren "
     "Bewerberkreis einbeziehen.", "Absage"),
    ("Ihre Bewerbung", "Leider müssen wir Ihnen mitteilen, dass wir Sie nicht weiter berücksichtigen.", "Absage"),
    ("Einladung zum Vorstellungsgespräch", "Wir möchten Sie gerne kennenlernen. Wann passt es Ihnen?", "Einladung"),
    ("Eingangsbestätigung", "Vielen Dank für Ihre Bewerbung. Wir melden uns mit einer Zu- oder Absage.",
     "Eingangsbestätigung"),
    ("Deine Bewerbung", "Danke für deine Bewerbung, sie ist bei uns eingegangen.", "Eingangsbestätigung"),
    ("Bitte bestätige deine E-Mail-Adresse", "Dein Bestätigungscode: 4711", "Eingangsbestätigung"),
    ("Rückfrage", "Hallo, könnten Sie uns noch sagen, ab wann Sie verfügbar wären?", "Antwort"),
    # Absage 20.11.: "nicht weiter zu berücksichtigen" (enthält auch "eingegangenen Bewerbungen")
    ("Deine Bewerbung bei der Muster Software GmbH",
     "Aufgrund der Vielzahl an eingegangenen Bewerbungen und nach sorgfältiger Prüfung der Unterlagen haben wir uns "
     "entschieden, deine Bewerbung im weiteren Auswahlprozess nicht weiter zu berücksichtigen.", "Absage"),
    # Oracle Recruiting 20.11.: englische Eingangsbestätigung
    ("Your recent job application for Business Analyst (m/w/d) - 12345",
     "Hello, We received your job application for Business Analyst. If your profile corresponds to our "
     "requirements, a member of our Recruiting team will contact you.", "Eingangsbestätigung"),
    # --- 21.11.2026: Fehler aus dem Sortierlauf vom 21.11. ---
    # Personaldienstleister: Terminbestätigung mit "Sollten Sie Ihren Termin kurzfristig absagen müssen" war "Absage"
    ("Ihr Videointerview mit der Beispiel Personal GmbH",
     "gerne bestätigen wir den Termin für das Videointerview am Donnerstag, den 26.11.2026 um 13:30 Uhr. Wir freuen "
     "uns, Sie kennen zu lernen. Sollten Sie Ihren Termin kurzfristig absagen müssen, dann bitten wir Sie, uns direkt "
     "per Telefon oder Mail zu kontaktieren.", "Einladung"),
    # StepStone-Hinweis war "Einladung" (enthält "Job-Interview", "Termine")
    ("Erhöhe deine Chancen aufs Job-Interview für Inhouse IT-Spezialist (m/w/d) mit Schwerpunkt ERP",
     "beim Blick auf deinen Lebenslauf haben wir einige wichtige Anforderungen entdeckt, die für deine Bewerbung noch "
     "fehlen. Erhöhe deine Chancen, zum Job-Interview eingeladen zu werden. Bist du bereit, für gelegentliche Termine "
     "ins Headquarter zu kommen?", "Eingangsbestätigung"),
    ("Max, deine Bewerbung als Inhouse IT-Spezialist (m/w/d) mit Schwerpunkt ERP ist raus",
     "gut gemacht, deine Bewerbung wurde erfolgreich zugestellt. Wir drücken dir die Daumen.", "Eingangsbestätigung"),
    # Kleine Agentur: freundliche Absage ohne Standardfloskel
    ("AW: Arbeitsprobe Wochenbericht",
     "Schöne Idee! Wirklich klasse - leider bin ich allerdings aktuell gut mit Freelancern im Background ausgestattet. "
     "Angestellte möchte ich (derzeit) noch nicht.", "Absage"),
    # Portal concludis: Umlaute als ue/oe
    ("Ihre Bewerbung vom 13.11.2026 bei der Muster Gruppe",
     "Die Anzahl an interessanten Bewerbungen hat uns die Auswahl nicht leicht gemacht. Leider muessen wir Ihnen "
     "mitteilen, dass wir Ihre Bewerbung diesmal nicht weiter beruecksichtigen koennen.", "Absage"),
    ("AW: Bewerbung als Referent Governance & Projektmanagement (m/w/d)",
     "vielen Dank für Ihre Bewerbung. Leider ist das Auswahlverfahren bereits beendet, sodass wir Ihnen leider keinen "
     "Job anbieten können.", "Absage"),
    ("Beispiel Treuhand - Rückmeldung zu Ihrer Bewerbung",
     "Wir haben uns unter Berücksichtigung der spezifischen Anforderung der Position entschieden den Bewerberprozess "
     "in eine andere Richtung fortzusetzen.", "Absage"),
    # Eingangsbestätigungen, die "Antwort" oder "Einladung" waren
    ("Eingangsbestätigung bei der Muster Handel GmbH",
     "vielen Dank für deine Bewerbung! Im Dialog mit den Fachabteilungen wird entschieden, wen wir näher kennenlernen "
     "möchten. Wir telefonieren oder laden dich zu einem zeitversetzten Videointerview ein.", "Eingangsbestätigung"),
    ("Eingang Ihrer Bewerbung bei Muster Beratung",
     "Hallo,vielen Dank, dass Sie uns Ihre Bewerbungsunterlagen zugeschickt haben.Bitte geben Sie uns nun einen Moment "
     "Zeit, um Ihre Bewerbung zu prüfen, wir werden uns schnellstmöglich bei Ihnen zurück melden.", "Eingangsbestätigung"),
    ("Deine Bewerbung bei der Beispiel AG als Low Code Consultant",
     "vielen Dank für deine Nachricht. Was passiert jetzt? Wir werden uns schnellstmöglich mit dir in Verbindung "
     "setzen.", "Eingangsbestätigung"),
    ("Deine Bewerbung als Junior IT-Management Process Advisory (m/w/d)",
     "wir bedanken uns f&uuml;r deine Bewerbung. Wir werden deine Unterlagen umgehend pr&uuml;fen.",
     "Eingangsbestätigung"),
    ("Beispiel Projekte GmbH - Datenschutz im Bewerbungsverfahren",
     "zunächst einmal möchten wir uns für Ihre Bewerbung und Ihr Interesse an unserem Unternehmen bedanken. Dürfen "
     "wir auch in Zukunft mit passenden Projektanfragen auf Sie zukommen?", "Eingangsbestätigung"),
    ("Automatic reply: Bewerbung als Referent*",
     "Ihre Nachricht an karriere@beispiel-flug.de ist erfolgreich zugestellt worden. Wir werden uns zeitnah mit Ihnen in "
     "Verbindung setzen.", "Eingangsbestätigung"),
    ("Zusammenfassung Ihrer Bewerbung bei der Beispielbehörde",
     "Bewerbung abgesendet am Fr., 20.11.2026 - 12:12 PERSÖNLICHE DATEN", "Eingangsbestätigung"),
    ("Ihr Zugang für das Bewerbungsportal",
     "vielen Dank für das Interesse an einer Karriere. Anbei senden wir den Link, mit welchem die Bewerbung gestartet "
     "wird. Bitte auf diese Nachricht nicht antworten, da es sich um eine automatisch generierte Nachricht handelt.",
     "Eingangsbestätigung"),
    ("Kandidatenkonto verifizieren",
     "Klicken Sie auf den folgenden Link, um Ihre E-Mail-Adresse zu bestätigen und das Erstellen Ihres "
     "Kandidatenkontos abzuschließen.", "Eingangsbestätigung"),
    ("Danke für Deine Bewerbung", "Danke für Deine Bewerbung bei der Beispiel Bank. Wir prüfen sie.", "Eingangsbestätigung"),
    # Fall 20.11.: persönliche Antwort mit Handlungsbedarf ("Danke für Deine Nachricht" ist KEINE Eingangsbestätigung)
    ("AW: Bewerbung als Referent* operative Personalplanung",
     "vielen Dank für Deine Nachricht! Bitte beachte, dass wir über diesen Kanal leider keine Bewerbungen "
     "entgegennehmen können. Dort findest Du auch die passenden Bewerbungsformulare.", "Antwort"),
    # Echte Einladung bleibt Einladung
    ("Einladung zum Kennenlerngespräch | Muster GmbH",
     "Gerne möchte ich Sie zu einem ersten Kennenlerngespräch einladen. Hierfür schlage ich Ihnen folgende Termine "
     "vor.", "Einladung"),
    # --- 21.11.2026 nachmittags: Handsortierung aller Labels ---
    ("Deine Bewerbung bei der Beispiel IT GmbH - Business Analyst",
     "vielen Dank fuer dein Interesse an unserem Unternehmen. Nach sorgfaeltiger Pruefung haben wir uns entschieden, "
     "den Bewerbungsprozess fuer diese Position nicht weiterzufuehren.", "Absage"),
    ("AW: Bewerbung als Specialist Commercial Analytics",
     "herzlichen Dank für Ihre Bewerbung. Leider sehen wir auf Grundlage der uns vorliegenden Unterlagen derzeit keine "
     "Möglichkeit, Sie adäquat einzusetzen. Wir bitten Sie daher um Verständnis, dass wir diesen Bewerbungsvorgang bei "
     "uns abschließen.", "Absage"),
    ("Wir haben Ihre Bewerbung für die Position bei der Beispiel Makler GmbH erhalten",
     "vielen Dank für Ihre Bewerbung. Wir haben Ihre Unterlagen erhalten. Sollten wir uns innerhalb der nächsten 4 Wochen "
     "nicht bei Ihnen gemeldet haben, gehen Sie bitte davon aus, dass Ihr Profil im Bewerbungsprozess nicht weiter "
     "berücksichtigt werden konnte. Mit den besten Grüßen", "Eingangsbestätigung"),
    ("Bewerbung bei der Muster Technik GmbH",
     "vielen Dank für das Interesse an der Position. Die sorgfältige Prüfung der Unterlagen wird etwas Zeit in Anspruch "
     "nehmen. Eine Rückmeldung erfolgt so bald wie möglich.", "Eingangsbestätigung"),
    ("AW: Bewerbung als Business-Analyst",
     "danke für Ihre Information. Auch das geht leider nicht. Aber einer der jetzt vorliegenden Kandidaten (m/w/d) "
     "dürfte es dann werden.", "Absage"),
    ("Bewerbung über Indeed: Referent IT-Services", "Ihre Bewerbung wurde weitergeleitet. Viel Erfolg!",
     "Eingangsbestätigung"),
    # --- 23.11.2026: Start-Hook legte diese drei nach Label 4 ---
    ("Rückmeldung zu Ihrer Bewerbung - Projekt #12345",
     "vielen Dank für Ihre Bewerbung auf unser Projekt. Heute muss ich Ihnen hingegen mitteilen, dass wir Ihr Profil "
     "nach sorgfältiger Prüfung nicht dem Kunden vorstellen konnten. Wir haben uns leider dazu entschieden andere "
     "Berater für das Projekt vorzustellen.", "Absage"),
    ("Ihre Bewerbung als Junior Prozessmanager Controlling (m/w/d), Musterstadt",
     "herzlichen Dank für die Zusendung Ihrer Bewerbungsunterlagen. Wir haben Ihre Bewerbung eingehend geprüft und "
     "bedauern, dass wir Ihre Bewerbung nicht in die engere Wahl ziehen können.", "Absage"),
    ("Ihre Bewerbung bei der Beispiel Pflege",
     "vielen Dank für Ihre Bewerbung. Wir bieten keine Minijobs an, sondern ausschließlich Midijob-Verträge ab 10 "
     "Stunden pro Woche. Wenn das für Sie infrage kommt, freuen wir uns über eine kurze Rückmeldung.", "Antwort"),
    # --- 24.11.2026: Absage galt als Eingangsbestätigung ---
    ("AW: Bewerbung als Alltagshelfer / Betreuungskraft im Minijob",
     "Sehr geehrter Herr X, vielen Dank für Ihre Bewerbung. Leider bieten wir keine Minijobs mehr an. Wir wünschen "
     "ihnen dennoch alles erdenkliche Gute auf der Suche. Freundliche Grüße", "Absage"),
    ("Ihre Bewerbung", "vielen Dank für Ihre Bewerbung. Leider bieten wir derzeit keine Teilzeitstellen an.", "Absage"),
    ("Ihre Bewerbung", "vielen Dank für Ihre Bewerbung. Wir wünschen Ihnen trotzdem viel Erfolg auf Ihrem weiteren Weg.",
     "Absage"),
    # Gegenprobe: ohne "leider"/"dennoch" keine Absage
    ("Eingangsbestätigung", "vielen Dank für Ihre Bewerbung. Wir wünschen Ihnen viel Erfolg.", "Eingangsbestätigung"),
    # --- 02.12.2026: Absage galt als Einladung ("zu einem Vorstellungsgespräch eingeladenen Bewerbenden") ---
    ("AW: Bewerbung als IT-Projektmanager (w/m/d), befristet als Elternzeitvertretung – frühester Eintritt 01.01.2027",
     "wir danken Ihnen für Ihre Bewerbung und für das Interesse, das Sie unserem Unternehmen entgegengebracht haben. "
     "Wir haben uns die Entscheidung nicht leicht gemacht, müssen Ihnen aber leider mitteilen, dass Sie den Sprung in "
     "den kleinen Kreis, der zu einem Vorstellungsgespräch eingeladenen Bewerbenden nur knapp verfehlt haben. Wir "
     "bedauern, Ihnen keinen günstigeren Bescheid geben zu können und wünschen Ihnen für Ihre berufliche und private "
     "Zukunft weiterhin viel Erfolg und alles Gute.", "Absage"),
    ("Ihre Bewerbung", "Wir bedauern, Ihnen keinen günstigeren Bescheid geben zu können.", "Absage"),
    ("Re: Arbeitsprobe Datenauswertung", "Hallo Max, vielen Dank für deine Nachricht und die übersandten Unterlagen. Aktuell haben wir keine passende Position zu besetzen. Für deine weitere Suche wünsche ich dir viel Erfolg.", "Absage"),
    ("Re: Arbeitsprobe Postfach-Sortierung", "Hallo Max, vielen Dank für deine Nachricht. Derzeit habe ich ein komplettes Team zusammen. Ggfs. Mitte Februar können wir noch einmal schreiben.", "Absage"),
    # Fall 05.12.2026: Ablauf-Schritt "Kennenlernen" in einer Eingangsbestätigung
    ("Eingang bestätigt: Deine Bewerbung als Digital Consultant (w/m/d)", "Wir haben deine Bewerbung erhalten. So geht es "
     "weiter: 1 Sichtung 2 Kennenlernen - Kurzer Video-Call zum gegenseitigen Kennenlernen", "Eingangsbestätigung"),
    # 03.12.2026: zwei Fälle (galt als Eingangsbestätigung bzw. "Wahl nicht auf dich gefallen")
    ("AW: Bewerbung als Servicekraft", "herzlichen Dank für ihre Bewerbung, die uns leider zu spät erreicht hat. Die "
     "Stelle ist derzeit besetzt. Vielen Dank für Ihr Interesse und viel Erfolg bei der Suche", "Absage"),
    ("Schön, dass du dabei warst", "Nach Rücksprache mit allen Beteiligten ist jetzt die Wahl nicht auf dich gefallen.",
     "Absage"),
    # Fall 02.12.2026: Antwort im Thread "1. Kennenlernen" galt als Einladung (Betreff + "Verfügbarkeit")
    ("AW: 1. Kennenlernen Hr. X / Recruiting-Aushilfe auf Minijobbasis",
     "vielen Dank für Ihre Nachricht und Ihr Angebot, bereits im Dezember für eine Einarbeitung zu kommen. Da die "
     "Einarbeitung vor Ort Zeit auf beiden Seiten erfordert, würde ich damit gerne warten, bis Sie Ihre Verfügbarkeit "
     "besser einschätzen können. Melden Sie sich, wie besprochen, in der ersten Januarwoche bei mir. Ich freue mich, "
     "im Januar wieder von Ihnen zu hören.", "Antwort"),
    # Gegenprobe: Einladung im Text einer Antwort bleibt Einladung, ohne AW zählt der Betreff weiter
    ("AW: Bewerbung", "Gern möchten wir Sie zu einem Vorstellungsgespräch einladen.", "Einladung"),
    ("Kennenlernen", "Hallo Herr X, anbei die Infos.", "Einladung"),
    # 04.12.2026 abends: Art-Spalte der Rückmeldungs-CSV (eine galt als Einladung, drei als Antwort)
    ("Vielen Dank für die Einreichung Ihrer Bewerbung", "dass wir Ihre Bewerbung erhalten haben. Wenn Sie für ein "
     "Vorstellungsgespräch ausgewählt werden, können Sie mit einem Anruf rechnen.", "Eingangsbestätigung"),
    ("Check-in: Deine Bewerbung", "Deine Unterlagen sind sicher bei uns gelandet. Wir werden deine Bewerbung "
     "bearbeiten und uns dann bei dir melden.", "Eingangsbestätigung"),
    ("Bestätigung für die Teilnahme am Fragebogen Teil 1", "vielen Dank fürs ausfüllen des T1-Fragebogens. Ihre "
     "Antworten wurden bei uns gespeichert.", "Eingangsbestätigung"),
    ("Passwort erstellen", "empfehlen wir, sich ein Passwort für den neuen Account zu erstellen.", "Eingangsbestätigung"),
]

# ziel_art (Label): (Absender, Betreff, Text, soll) -- 21.11.2026, Konto-Mails nach 5, erledigte Handlungen nach 4.
# Eigene ERLEDIGT-Liste, damit der Test unabhängig von der Konfiguration in rueckmeldung_art.py läuft.
ERLEDIGT_TEST = [("muster-versicherung", "aw: bewerbung als business analyst"), ("softgarden", "passwort erstellen")]
ZIELE = [
    ("jobs@jobs.beispielbank.de", "Dein Passwort wird zurückgesetzt", "Du hast eine Anfrage erhalten.", "konto"),
    ("system@successfactors.eu", "Welcome – We have created an account for you", "Your account was created.", "konto"),
    ("recruiting@beispiel-pruefung.de", "Beispiel AG | Dein Bewerberkonto", "Danke für deine Bewerbung, hier dein Konto.", "konto"),
    ("service@personal-beispiel.de", "Personaldienst – Your database entry & marketing settings", "Your data.", "konto"),
    ("noreply@app.softgarden.io", "Passwort erstellen", "Erstellen Sie ein Passwort.", "konto"),
    ("kunde@otp.workday.com", "Kandidatenkonto verifizieren", "E-Mail-Adresse bestätigen.", "konto"),
    ("jobs@beispielbank-ag.de", "Ihr Benutzerkonto wurde angelegt | Beispiel Bank AG Jobbörse", "Vielen Dank für Ihre Bewerbung.",
     "konto"),
    ("jobs@muster-versicherung.de", "AW: Bewerbung als Business Analyst (m/w/d)", "Bitte bewerben Sie sich online.", "eingang"),
    ("karriere@beispiel-flug.de", "AW: Bewerbung als Referent*", "Bitte beachte, dass wir über diesen Kanal keine Bewerbungen "
     "entgegennehmen können.", "rueckmeldung"),
    ("jobs@muster-beratung.de", "Ihre Bewerbung als Accountant", "Vielen Dank für Ihre Bewerbung, sie ist eingegangen.",
     "eingang"),
    ("x@beispiel-firma.de", "Ihre Bewerbung", "Wir haben uns für einen anderen Bewerber entschieden.", "absage"),
    ("x@beispiel-firma.de", "Einladung", "Wir möchten Sie gerne kennenlernen.", "rueckmeldung"),
    # 22.11.2026: blieben in Label 2
    ("mail@karriere.beispiel-flug.de", "Deine Bewerbung als Referent* [RE-ID: abc]", "für Deine Bewerbung über unser Jobportal "
     "und das damit bekundete Interesse an unserem Unternehmen danken wir Dir. Nicht zuletzt auf Grund der Vielzahl "
     "bitten wir Dich um etwas Geduld. Damit wir deine Antwort zuordnen können, behalte die Kennzeichnung bei.", "eingang"),
    ("jobs@beispiel-schule.de", "Re: Bewerbung als Trainer (Minijob)", "Wir bestätigen den Eingang Ihrer Unterlagen und "
     "werden diese sorgfältig prüfen. Sollten Fragen auftreten, melden Sie sich gerne.", "eingang"),
    ("bewerbung@beispiel-marktforschung.de", "Auto-Reply Ticketnr. 1: Bewerbung als Interviewer auf Minijob-Basis", "Vielen Dank für "
     "Ihre Anfrage. Sie wurde weiter geleitet. Dies ist eine automatische E-Mail.", "eingang"),
    ("x@beispiel-firma.de", "Re: Bewerbung", "Danke für Ihre Bewerbung. Wann passt es Ihnen für ein Gespräch?", "rueckmeldung"),
    # 23.11.2026
    ("personal@beispiel-projekte.de", "Rückmeldung zu Ihrer Bewerbung - Projekt #12345", "vielen Dank für Ihre Bewerbung "
     "auf unser Projekt. Wir haben Ihr Profil nicht dem Kunden vorstellen konnten.", "absage"),
    ("hr@muster-team.de", "Ihre Bewerbung als Junior Prozessmanager Controlling (m/w/d), Musterstadt", "herzlichen Dank für die "
     "Zusendung Ihrer Bewerbungsunterlagen. Wir bedauern, dass wir Ihre Bewerbung nicht in die engere Wahl ziehen "
     "können.", "absage"),
    ("personal@beispiel-pflege.de", "Ihre Bewerbung bei der Beispiel Pflege", "vielen Dank für Ihre Bewerbung. Wenn das für Sie "
     "infrage kommt, freuen wir uns über eine kurze Rückmeldung.", "rueckmeldung"),
    # 24.11.2026
    ("bewerbung@beispiel-alltagshilfe.de", "AW: Bewerbung als Alltagshelfer / Betreuungskraft im "
     "Minijob", "vielen Dank für Ihre Bewerbung. Leider bieten wir keine Minijobs mehr an. Wir wünschen ihnen dennoch "
     "alles erdenkliche Gute auf der Suche.", "absage"),
    ("personal@beispiel-pflege.de", "Ihre Bewerbung bei der Beispiel Pflege", "vielen Dank für Ihre Bewerbung. Wir bieten keine "
     "Minijobs an, sondern ausschließlich Midijob-Verträge ab 10 Stunden pro Woche. Wenn das für Sie infrage kommt, "
     "freuen wir uns über eine kurze Rückmeldung.", "rueckmeldung"),
    # 01.12.2026: Infovideo + Fragebogen galt als Eingangsbestätigung (Label 4)
    ("projekt@beispiel-marktforschung.de", "Projekt X: Ihre Bewerbung als Zähler (m/w/d)", "zunächst möchten wir uns "
     "herzlich für Ihr Interesse an einer Mitarbeit im Projekt bedanken. Die vollständige Durchsicht des "
     "Informationsvideos sowie das anschließende Ausfüllen des digitalen Fragebogens sind Voraussetzung. Wir bitten "
     "um eine zeitnahe Rückmeldung beziehungsweise um die zeitnahe Bearbeitung der genannten Unterlagen.",
     "rueckmeldung"),
    # 02.12.2026: Absage -> Label 6
    ("recruiting@muster-technik.de", "AW: Bewerbung als IT-Projektmanager (w/m/d)", "Wir haben uns die Entscheidung "
     "nicht leicht gemacht, müssen Ihnen aber leider mitteilen, dass Sie den Sprung in den kleinen Kreis, der zu einem "
     "Vorstellungsgespräch eingeladenen Bewerbenden nur knapp verfehlt haben.", "absage"),
    # 04.12.2026: Handsortierung nach dem Start-Hook
    ("erika.muster@beispiel-gmbh.de", "Deine Bewerbung bei der Beispiel Consulting GmbH", "leider müssen wir Dir mitteilen, dass wir "
     "uns in diesem Fall für einen anderen Weg entschieden haben und Deine Bewerbung nicht weiter berücksichtigen.",
     "absage"),
    ("e.muster@beispiel-technik.de", "Ihre Bewerbung", "vielen Dank. Ihre Bewerbung ist bei uns eingetroffen. Wir freuen "
     "uns über Ihr Interesse an unserem Unternehmen. Die Prüfung Ihrer Unterlagen wird einige Zeit in Anspruch nehmen. "
     "Wir bitten Sie daher, sich etwas zu gedulden und werden uns bei Ihnen melden.", "eingang"),
    ("projekt@beispiel-marktforschung.de", "Ticketnr. 1234: Ihr Eignungstest: Auswertung Teil 1", "damit Sie bald "
     "Ihre ersten Einsätze absolvieren können, haben wir alle wichtigen Informationen zum Test zusammengefasst. In dieser "
     "erhalten Sie einen Vertragslink zum Bestätigen. Ihr Testbogen zu Teil 1 ist bei uns eingetroffen "
     "und korrigiert worden.", "rueckmeldung"),
    ("info@beispiel-solutions.de", "Re: Arbeitsprobe Dokumentensuche und Bewerbung", "vielen Dank für Ihre "
     "Bewerbung und die Arbeitsprobe, die ich mir gern angesehen habe. Aktuell suche ich keine Verstärkung in diesem "
     "Bereich, auch nicht als Praktikum oder in freier Mitarbeit.", "absage"),
    # 04.12.2026 abends (Hook 17:35): Eingangsbestätigungen landeten in Label 2
    ("info@muster-consulting.de", "Vielen Dank für die Einreichung Ihrer Bewerbung für eine Stelle bei Muster Consulting GmbH",
     "Wir möchten Ihnen mitteilen, dass wir Ihre Bewerbung erhalten haben und freuen uns über Ihr Interesse. Wenn Sie "
     "für ein Vorstellungsgespräch ausgewählt werden, können Sie in Kürze mit einem Anruf unserer Mitarbeiter der "
     "Personalabteilung rechnen.", "eingang"),
    ("noreply@recruiting.beispiel-airline.de", "Check-in: Deine Bewerbung bei der Beispiel Airline", "wir freuen uns über "
     "deine Bewerbung als Analyst und möchten uns für dein Interesse an der Beispiel Airline bedanken. Deine Unterlagen sind "
     "sicher bei uns gelandet. Wir werden deine Bewerbung schnellstmöglich bearbeiten und uns dann bei dir melden. Hast "
     "du Rückfragen? Dann erreichst du uns jederzeit.", "eingang"),
    ("candidate-x@jobs.beispiel-gruppe.de", "Deine Bewerbung auf die Position {Bewerbung - Bewerbung auf}", "wir bedanken uns "
     "vielmals für dein Interesse. Deine Unterlagen sind sicher bei uns eingegangen und wir werden sie umgehend "
     "bearbeiten. Sobald wir dein Profil geprüft haben und dich für den weiteren Auswahlprozess berücksichtigen\n\n"
     "können, folgt im nächsten Schritt die Einladung zu einem Interview.", "eingang"),
    ("projekt@beispiel-marktforschung.de", "Bestätigung für die Teilnahme am Fragebogen Teil 1", "Sehr geehrte/r Bewerber/in,\n\n"
     "vielen Dank fürs ausfüllen des T1-Fragebogens. Ihre Antworten\nwurden bei uns gespeichert.\n\nWir werden uns in "
     "kürze bei Ihnen mit einem Link zur\nVertragsbestätigung melden.", "eingang"),
    ("noreply@app.softgarden.io", "Passwort erstellen", "Willkommen bei unserer Karriereseite, damit man auch in Zukunft "
     "Zugriff auf die Bewerbung hat, empfehlen wir, sich ein Passwort für den neuen Account zu erstellen. Für die "
     "Passworterstellung bitte folgenden Link klicken: https://x.softgarden.io/define-password?authToken=0", "konto"),
    ("job@muster-it.de", "Deine Bewerbung", "über deine Bewerbung freuen wir uns sehr. Um deine Bewerbung berücksichtigen zu "
     "können, lass uns bitte noch folgende Unterlagen an job@muster-it.de zukommen: deine Unizeugnisse.", "rueckmeldung"),
    # Gegenprobe: echte Einladung mit "wenn" bleibt Einladung
    ("x@beispiel-firma.de", "Ihre Bewerbung", "Wir würden Sie gern zu einem Vorstellungsgespräch einladen. Wenn Sie Zeit haben, "
     "nennen Sie uns bitte zwei Termine.", "rueckmeldung"),
]

# absender_adresse: (dekodierte From-Zeile, soll); 04.12.2026: Komma im dekodierten Namen
ADRESSEN = [
    ("o´muster, erika <erika.muster@beispiel-gmbh.de>", "erika.muster@beispiel-gmbh.de"),
    ('"Erika Marie Müller" <e.mueller@muster-ag.de>', "e.mueller@muster-ag.de"),
    ("projekt@beispiel-marktforschung.de", "projekt@beispiel-marktforschung.de"),
    ("Projekt 1234 | Beispielprojekt 2026 <projekt@beispiel-marktforschung.de>", "projekt@beispiel-marktforschung.de"),
    ("", ""),
]

# ist_boersen_werbung: (Absender, Betreff, soll)
WERBUNG = [
    ('"Stepstone" <info@email.stepstone.de>', "Erhöhe deine Chancen aufs Job-Interview für Inhouse IT-Spezialist", True),
    ('"Stepstone" <info@email.stepstone.de>', "Max, deine Bewerbung als Analyst ist raus", False),
    ("Erika Muster <e.muster@beispiel-personal.de>", "Erhöhe deine Chancen", False),
    ('"Beispiel Konzern Careers" <careers@mail.karriere-beispiel.de>', "Max, this job is a match!", True),
    ("Erika Muster <erika.muster@mail.karriere-beispiel.de>", "Deine Bewerbung als Consultant bei Muster Consulting", False),
]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    fehler = 0
    for betreff, text, soll in FAELLE:
        ist, muster = art_der_mail(betreff, text, grund=True)
        ok = ist == soll
        fehler += not ok
        print(f"{'ok    ' if ok else 'FEHLER'} {soll:<20} ist {ist:<20} | {betreff[:40]}  [{muster}]")
    for absender, betreff, soll in WERBUNG:
        ist = ist_boersen_werbung(absender, betreff)
        ok = ist == soll
        fehler += not ok
        print(f"{'ok    ' if ok else 'FEHLER'} Börsen-Werbung={soll!s:<6} ist {ist!s:<6} | {betreff[:40]}")
    for absender, betreff, text, soll in ZIELE:
        ist = ziel_art(absender, betreff, text, erledigt=ERLEDIGT_TEST)
        ok = ist == soll
        fehler += not ok
        print(f"{'ok    ' if ok else 'FEHLER'} Ziel={soll:<12} ist {ist:<12} | {betreff[:40]}")
    for von, soll in ADRESSEN:
        ist = absender_adresse(von)
        ok = ist == soll
        fehler += not ok
        print(f"{'ok    ' if ok else 'FEHLER'} Adresse={soll:<28} ist {ist:<28} | {von[:40]}")
    gesamt = len(FAELLE) + len(WERBUNG) + len(ZIELE) + len(ADRESSEN)
    print(f"{gesamt - fehler}/{gesamt} bestanden")
    return 1 if fehler else 0


if __name__ == "__main__":
    sys.exit(main())
