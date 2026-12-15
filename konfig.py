"""Zentrale Einstellungen der Pipeline: Suchort, Umkreis und Gmail-Labelnamen.

Alle Werte haben neutrale Standardwerte und lassen sich in der Datei .env überschreiben
(siehe .env.beispiel). Zugangsdaten stehen nur in .env und werden von den Skripten selbst gelesen.
"""

from pathlib import Path

from mail_test import lese_env

BASIS = Path(__file__).parent

try:
    _ENV = lese_env(BASIS / ".env")
except FileNotFoundError:
    _ENV = {}


def wert(schluessel, standard):
    """Wert aus .env, sonst der Standardwert."""
    return _ENV.get(schluessel) or standard


# Suche bei der Bundesagentur für Arbeit (Beispielkonfiguration)
SUCHORT = wert("SUCHORT", "Frankfurt am Main")
UMKREIS_KM = int(wert("UMKREIS_KM", "50"))

# Gmail-Labels für Bewerbungen und Rückmeldungen (Ordnerstruktur "<Präfix>/<Nummer> <Name>")
LABEL_PRAEFIX = wert("LABEL_PRAEFIX", "Bewerbungen")
LABEL_BEWORBEN = f"{LABEL_PRAEFIX}/1 Beworben"
LABEL_RUECKMELDUNG = f"{LABEL_PRAEFIX}/2 Rückmeldung Arbeitgeber"
LABEL_STELLEN = f"{LABEL_PRAEFIX}/3 Stellenanzeigen"
LABEL_EINGANG = f"{LABEL_PRAEFIX}/4 Eingangsbestätigungen"
LABEL_KONTO = f"{LABEL_PRAEFIX}/5 Konto-Bestätigungen"
LABEL_ABSAGE = f"{LABEL_PRAEFIX}/6 Absagen"

# Gmail-Label, in das die Filter des Jobalarm-Postfachs die Alarm-Mails legen, und seine Unterlabels
LABEL_JOBALARM = wert("LABEL_JOBALARM", "Jobalarm")
LABEL_JOBALARM_EIGEN = f"{LABEL_JOBALARM}/{wert('LABEL_JOBALARM_NAME', 'Eigene')}"
LABEL_JOBALARM_SONSTIGES = f"{LABEL_JOBALARM}/Sonstiges"
