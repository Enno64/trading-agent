# Metis · Vorlage für einen eigenen Trading-Agenten

<img src="assets/metis-192.png" width="96" alt="Metis">

Das Grundgerüst eines Trading-Agenten mit Claude: Claude recherchiert und entscheidet, der Code in `depot/` setzt harte Limits durch, und du gibst frei und änderst die Regeln. Gehandelt wird nur auf Papier, mit echten Kursen (Phase 1). Das ist ein Lern- und Testprojekt, keine Anlageberatung.

Der Agent heißt **Metis** (Titanin des klugen Rats), seine Wochenrückblicke **Mnemosyne**, das Trend-Scouting **Hyperion**. Die Namen kannst du bei der Einrichtung ändern.

## Was drin ist und was nicht

Drin: der ganze Code (virtuelles Depot, Risk-Gate, Tagesupdate und Wochenrückblick, Makro-Kompass mit Regionen, Polymarket-Radar, Ereignisse und Korridor, Ausblick der Modelle, Trend-Scouting, Rangliste, Videos und Podcasts mit Übergabe an einen eigenen Transkript-Agenten, Audio-Briefing als MP3 zur Mail, Börsenkalender), alle Tests, Logos, eine Beispiel-Konfiguration (`config/`), die Arbeitsanweisung des Originalprojekts (`CLAUDE.md`) als Beispiel, leere Gerüste für die Recherche-Dateien und die GitHub-Workflows (abgeschaltet).

Nicht drin: Depotstand, Käufe, Entscheidungen, Berichte, Analysen, Kursdaten und Quellenlisten des Originalprojekts, keine Zugangsdaten, keine Links zu dessen Dashboard. Connectoren (Broker, Kennzahlen, Mail) und Schlüssel hängen immer am eigenen Claude-Konto bzw. an den eigenen GitHub-Secrets und werden nie geteilt.

## So fängst du an

1. Das Repo in dein eigenes GitHub-Konto übernehmen (Fork oder „Use this template“, privat).
2. In Claude Code öffnen (claude.ai/code, Desktop-App oder CLI) und schreiben: **„Richte den Agenten nach EINRICHTUNG.md ein.“**
3. Claude fragt dich Block für Block nach Ziel, Risiko, Werten, Quellen, Berichten und Zeitplan und baut daraus deine Version. Der Schnellstart dauert etwa eine halbe Stunde; danach läuft ein täglicher Lauf mit Tagesupdate.

Du brauchst: ein Claude-Konto mit Claude Code, ein GitHub-Konto, Python 3.11 oder neuer (nur Standardbibliothek). Empfohlen: ein Connector mit Kursabfrage (im Original Scalable Capital, nur lesend). Optional: Financial Modeling Prep für Kennzahlen von US-Werten, ein eigenes Postfach nur für Newsletter des Agenten, ein Absenderkonto für die Mails.

## Aufbau

| Pfad | Inhalt |
|---|---|
| `EINRICHTUNG.md` | Fragenkatalog und Checkliste für die Einrichtung mit Claude |
| `CLAUDE.md` | Arbeitsanweisung für Claude (nach der Einrichtung deine eigene) |
| `config/limits.toml` | Harte Limits; nach der Einrichtung änderst nur du sie |
| `config/universe.toml` | Erlaubte Werte, einer davon ist der Benchmark-ETF |
| `projekt.toml` | Links zu deinem Dashboard, Manifest und Repo (leer = weglassen) |
| `depot/` | Der Code, Start mit `python -m depot --help` |
| `research/` | Analysen, Watchlist, Termine, Quellen, Council, Signale, Videos und Podcasts (Gerüste) |
| `research/transkripte/` | Übergabe an einen Transkript-Agenten: Liste neuer Videos, Ablage, Archiv, Anleitung |
| `.github/workflows-inaktiv/` | Mail-Versand und Wächter; Anleitung zum Einschalten dort |
| `tests/` | `python -m unittest` |
