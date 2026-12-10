# Workflows (abgeschaltet)

GitHub führt nur Dateien in `.github/workflows/` aus. Damit eine frische Kopie nicht sofort Mails verschickt oder täglich Fehler meldet, liegen sie hier.

- `bericht.yml`: verschickt nach jedem Push neuer Reports das Tagesupdate (und freitags den Wochenrückblick) per Mail.
- `ausfall.yml`: meldet per Mail, wenn an einem Handelstag bis 23:45 Uhr kein Commit „Tageslauf TAG“ angekommen ist.
- `waechter.yml`: eröffnet ein Issue, wenn ein Push Dateien außerhalb des Bereichs des Tageslaufs ändert.

Einschalten (siehe `EINRICHTUNG.md`, Block 5):

1. Im Repo unter Settings → Secrets and variables → Actions selbst anlegen: `MAIL_USERNAME`, `MAIL_PASSWORD` (z. B. App-Passwort eines eigenen Absenderkontos) und `MAIL_TO`. Nur für `bericht.yml` und `ausfall.yml` nötig.
2. Die gewünschten Dateien nach `.github/workflows/` verschieben, committen und pushen.
3. Zeiten in `ausfall.yml` an den eigenen Tageslauf anpassen.
