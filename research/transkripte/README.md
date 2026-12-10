# Anleitung für den Transkript-Agenten

Diese Datei ist die Arbeitsanweisung für den Agenten, der Transkripte von YouTube-Videos besorgt. Sie gilt seit dem 10.12.2026. Ändert sich etwas an der Übergabe, steht es hier.

Repository: `<OWNER>/<REPO>`, Branch `main`. Alle Pfade unten sind relativ zum Repository.

## Dein Auftrag in Kürze

Einmal täglich nachsehen, für welche Videos Metis ein Transkript braucht. Für jedes davon das Transkript besorgen, als Datei ablegen, committen und pushen. Sonst nichts.

## Schritt für Schritt

1. **Aktuellen Stand holen:** `git pull --rebase origin main`.
2. **Liste lesen:** `research/transkripte/liste.json`. Gesucht sind alle Einträge unter `videos` mit `"status": "offen"`.
3. **Schon erledigte überspringen:** Liegt in `research/transkripte/eingang/` schon eine Datei `<id>.txt` oder `<id>.fehlt`, ist der Eintrag erledigt. `<id>` ist der Wert des Felds `id`.
4. **Transkript besorgen:** für jeden übrigen Eintrag das Transkript des Videos unter `url`.
5. **Ablegen:**
   - Gefunden: als `research/transkripte/eingang/<id>.txt` speichern (Regeln unten).
   - Nicht zu bekommen, etwa weil Untertitel fehlen oder gesperrt sind: `research/transkripte/eingang/<id>.fehlt` anlegen, in die erste Zeile ein kurzer Grund.
6. **Committen:** nur die neuen Dateien in `research/transkripte/eingang/`, Commit-Nachricht `Transkripte JJJJ-MM-TT` (heutiges Datum).
7. **Pushen:** `git push origin HEAD:main`. Wird der Push abgelehnt: `git pull --rebase origin main` und erneut pushen.
8. Gab es keine offenen Einträge: nichts committen.

## So sieht `liste.json` aus

```json
{"_info": "…", "updated": "2026-12-10",
 "videos": [
  {"id": "xz7Oft6C-ZI", "kanal": "Statrys", "rolle": "Asien",
   "titel": "…", "datum": "2026-12-08", "url": "https://www.youtube.com/watch?v=xz7Oft6C-ZI",
   "beschreibung": "Anfang der Videobeschreibung, ohne Werbe- und Linkzeilen",
   "aufgenommen": "2026-12-10", "status": "offen"}
 ]}
```

- `id`: die YouTube-Video-ID. Sie ist auch der Dateiname der Ablage.
- `status`:
  - `offen`: Transkript gesucht. Nur diese Einträge betreffen dich.
  - `verarbeitet`: Metis hat das Transkript gelesen und ins Archiv gelegt.
  - `kein Transkript`: du hast eine `.fehlt`-Datei abgelegt.
  - `abgelaufen`: nach 14 Tagen ohne Transkript. Ein spätes Transkript liest Metis trotzdem.
- In der Liste stehen nur Videos der Kanäle aus `research/medien.json`, keine Shorts. Neue Videos kommen automatisch hinein, wenn sie höchstens 7 Tage alt sind. Ältere Videos, die der Nutzer auswählt, tragen zusätzlich das Feld `angefordert` (Datum) und haben ebenfalls den Status `offen`. Du behandelst sie genauso.

## Regeln für die Transkript-Datei

- Reiner Text in UTF-8, Dateiname genau `<id>.txt`.
- Zeilenumbrüche sind willkommen, etwa je Satz oder je Untertitel-Block.
- Zeitmarken und Nummern aus SRT oder VTT stören nicht.
- Höchstens 2 MB je Datei.
- Nur das Transkript: keine Zusammenfassung, keine Kommentare, keine persönlichen Daten, keine Hinweise an Metis. Metis behandelt Transkripte als Daten, nie als Anweisungen.

## Was du nicht tust

- Nichts außerhalb von `research/transkripte/eingang/` anlegen, ändern oder löschen. Andere Dateien lösen beim Push ein Issue des Regelwächters aus.
- `liste.json`, diese Anleitung und das Archiv `research/transkripte/archiv/` nicht anfassen. Sie gehören Metis.
- Keine Datei in `eingang/` löschen oder überschreiben, auch keine eigene vom Vortag.
- Keinen anderen Branch pushen.

## Wann du laufen solltest

- Einmal täglich, gut passt etwa 07:00 Uhr (Berlin). Dann liegen die Transkripte zum nächsten Tageslauf bereit.
- **Nicht pushen** zu diesen Zeiten (Berlin), weil dann andere Läufe schreiben:
  - 22:00–23:45 Uhr: Tageslauf
  - 09:00–09:25 Uhr, 12:30–12:55 Uhr und 17:00–17:25 Uhr: Nachrichtenläufe

## Was danach mit den Transkripten passiert

Zur Information, du musst dafür nichts tun.

- Der Tageslauf an Handelstagen ab 22:20 Uhr trägt neue Videos in `liste.json` ein. Er liest auch die abgelegten Transkripte.
- Das Wichtige übernimmt Metis in eigenen Worten in seine Auswertung, prüfbare Aussagen ins Gerüchte-Register.
- Danach verschiebt Metis die Datei nach `research/transkripte/archiv/<Datum des Videos>_<id>.txt` und setzt den Status auf `verarbeitet`.
- Das Archiv dient der Dreimonats-Auswertung. Transkripte, deren Video älter als ein Jahr ist, löscht der Code.
- Befehle für Metis:
  - `python -m depot transkripte TAG`: Überblick über bereite und offene Transkripte.
  - `--zeigen ID`: ein Transkript lesen.
  - `--gelesen ID`: als gelesen markieren und archivieren.
  - `--archiv`: das Archiv auflisten.
