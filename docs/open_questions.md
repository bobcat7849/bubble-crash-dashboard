# Open Questions

Questions about the specification that the specification does not answer yet. A question is `Resolved` only when the
answer is in the specification itself; **Resolved in** names where. Resolved and withdrawn questions stay as
history.

## OQ-001: Wie bleibt der FRED-Zugang keylos, wenn fredgraph.csv unauthentifizierte Abrufe teils mit HTTP 403 abweist?

**Element:** FR-002  
**Raised by:** /requirements, 2026-12-13  
**Blocking:** Yes  
**Status:** Resolved  
**Antwort (Nutzer, 2026-12-13):** MIT FRED API-Key. Der Key liegt bereits als GitHub-Actions-Secret `FRED_API_KEY` im Repo `bobcat7849/market-signals`; Secrets sind repo-spezifisch — der Nutzer muss das Secret einmalig ins neue Repo kopieren (Wizard-Schritt im Repo-Setup, nur vom Nutzer ausführbar). Der Workflow läuft primär mit Secret über die offizielle FRED-REST-API; ohne Secret degradiert er keyless auf den `fredgraph.csv`-Endpunkt mit Retry und weist abgewiesene Serien als Datenlücke aus (NFR-004), statt abzubrechen.  
**Resolved in:** `docs/architecture/design.md` (D-02); Re-Pin auf FR-002, C-001 am 2026-12-13 vom Nutzer freigegeben und angewendet — der frühere Widerspruch („keyloser CSV-Endpunkt") ist damit behoben.  

Zum Zeitpunkt der Frage verlangte C-001 keylose Quellen. Seit ca. Mai 2026 weist der keylose CSV-Endpunkt `fredgraph.csv` unauthentifizierte programmgesteuerte Abrufe bei einem Teil der Serien mit HTTP 403 ab (Rollout der FRED API v2, angekündigt 2025-11; belegt u. a. durch quantmod-Issue #453, Juni 2026); andere Serien und manuelle Downloads funktionierten bei Tests im Oktober 2026 noch. Readings: (a) keylos bleiben — die Pipeline behandelt 403 als Datenlücke (NFR-004) und weist betroffene Serien als „nicht verfügbar" aus; betroffene Indikatoren können ihre Aktualität verlieren (recommended, hält die Quellenentscheidung). (b) Freien FRED-API-Key akzeptieren (Registrierung ohne Kosten, verletzt aber die verbindliche Entscheidung „ohne API-Key-Pflicht"). (c) Eine zusätzliche keylose Quelle für FRED-Inhalte zulassen (z. B. DBnomics-Spiegelung) — erweitert die verbindliche Quellenliste.

## OQ-002: Wie ist das Crash-Window definiert (Drawdown-Schwelle und Frist)?

**Element:** FR-013  
**Raised by:** /requirements, 2026-12-13  
**Blocking:** Yes  
**Status:** Resolved  
**Antwort (Nutzer, 2026-12-13):** Reading (a) — Drawdown ≥ 20 % innerhalb von 12 Monaten, je Referenzindex, definiert Krise bzw. das Crash-Window.  
**Resolved in:** `docs/architecture/design.md` (§ 6 Backtest, D-06); FR-013 verweist selbst auf OQ-002, kein Spezifikations-Widerspruch.  

FR-013 verlangt je Referenzkrise ein dokumentiertes Crash-Window, aber die Definition fehlt noch in der Spezifikation; alle Backtest-Kennzahlen (FR-014, FR-015) und die Begriffe Fehlalarm und Auslassung hängen an ihr. Readings: (a) Drawdown ≥ 20 % innerhalb von 12 Monaten, je Referenzindex — Standard der Crash-Literatur, deckt alle bestätigten Referenzkrisen (recommended). (b) Drawdown ≥ 25 % innerhalb von 12 Monaten — nur schwere Börsenbaisse. (c) Drawdown ≥ 20 % innerhalb von 24 Monaten — fängt langsam verlaufende Baisse wie Japan 1990 großzügiger ein.

## OQ-003: Welche Gewichte und Schwellen bilden den Composite-Score und die vier Gefahrenstatus-Stufen?

**Element:** FR-017  
**Raised by:** /requirements, 2026-12-13  
**Blocking:** Yes  
**Status:** Resolved  
**Antwort (Nutzer, 2026-12-13):** Reading (a) — thesenfest: Gewichte direkt aus der These abgeleitet (Schulden-/Kreditindikatoren dominieren, Yield Curve nur bestätigend), zentral dokumentiert, NIE am Backtest kalibriert.  
**Resolved in:** `docs/architecture/design.md` (§ 5, D-08).  

Vorgabe des Auftraggebers: Schuldindikatoren wirken primär, die Yield Curve nur bestätigend (FR-030); die konkreten Gewichte und Stufen-Schwellen stehen aber noch nicht in der Spezifikation. Betrifft auch FR-017. Readings: (a) thesengemäß von Hand festgelegt und zentral dokumentiert (z. B. Schuldindikatoren 80 %, Bestätigung 20 %; dokumentierte Stufen-Schwellen) — transparent, ohne Kalibrierung auf den Backtest (recommended). (b) Historisch kalibriert (Gewichte so optimiert, dass der Backtest am besten abschneidet) — Overfitting-Gefahr, widerspricht dem Falsifikationsstil. (c) Ungewichtetes Voting (Majorität der Indikatoren entscheidet).

## OQ-004: Nach welchen Kriterien überschreiten Einzelindikatoren ihre Signal-Schwelle?

**Element:** FR-014  
**Raised by:** /requirements, 2026-12-13  
**Blocking:** Yes  
**Status:** Resolved  
**Antwort (Nutzer, 2026-12-13):** Reading (a) — absolute Literatur-Schwellen je Indikator, zentral dokumentiert (z. B. BIS-Referenz Credit-to-GDP-Gap > 10 pp); keine Perzentil-Kalibrierung, keine Backtest-Optimierung.  
**Resolved in:** `docs/architecture/design.md` (§ 5, D-09).  

FR-014 misst Signale, aber die Schwellen je Indikator fehlen noch; ohne sie sind Signal, Fehlalarm und Auslassung nicht bestimmbar. Readings: (a) Absolute Schwellen aus der Literatur, je Indikator zentral dokumentiert (z. B. Credit-to-GDP-Gap > 10 pp nach BIS-Referenz) — überprüfbar, nicht rückwärtsoptimiert (recommended). (b) Ländereigene historische Perzentile (z. B. oberste 10 % der eigenen Geschichte je Land). (c) Auf den Backtest optimierte Schwellen — Overfitting-Gefahr, widerspricht dem Falsifikationsstil.

## OQ-005: Bleibt der Bankausfall-Indikator US-only?

**Element:** FR-029  
**Raised by:** /requirements, 2026-12-13  
**Blocking:** No  
**Status:** Open  
**Assumed:** US-only (FDIC via FRED); eine freie globale Bankausfall-Reihe existiert nicht (C-004).  

FR-029 deckt nur die USA ab. Mögliche Erweiterung: eine kuratierte, quellenbelegte Ereignisliste für weitere Länder (z. B. Japan 1990er, Eurozone 2008) — manuell gepflegt und damit außerhalb der drei automatisierten Quellen. Readings: (a) US-only belassen — vollständig reproduzierbar (recommended). (b) Kuratierte Ereignisliste zusätzlich zulassen — mit Quellenangabe je Eintrag und Ausweisung als manuell gepflegt.

## OQ-006: Welche Länder deckt das System ab?

**Element:** FR-028  
**Raised by:** /requirements, 2026-12-13  
**Blocking:** No  
**Status:** Resolved  
**Antwort (Nutzer, 2026-12-13):** Nur USA. Japan entfällt, weil die freien Quellen die Indikatoren nicht ausreichend tragen (DSR und Margin Debt fehlen strukturell); weitere Länder nur bei ausreichender Datenlage.  
**Resolved in:** `docs/requirements.md` (Scope, C-003).  

Die Frage betrifft jede „je Land"-Zeile (FR-028–FR-030, FR-017). Readings: (a) USA und Japan — das Minimum, das die Referenzkrisen 1987/2000/2008 und Japan 1990 verlangt. (b) Zusätzlich Eurozone und Großbritannien — BIS-Spiegelung auf FRED vorhanden, eigene Referenzkrisen dort aber weniger deutlich. (c) Nur USA — kleinster Datenapparat, verliert aber Japan 1990 aus dem Backtest (gewählt 2026-12-13).

## OQ-007: Zählt 2022 als Referenzkrise?

**Element:** FR-013  
**Raised by:** /requirements, 2026-12-13  
**Blocking:** No  
**Status:** Resolved  
**Antwort (Nutzer, 2026-12-29):** 2022 zählt nicht als Referenzkrise der Thesen; 2022 und COVID 2020 werden als exogene Schocks separat ausgewiesen, 2022 ist standardmäßig aus.  
**Resolved in:** `docs/requirements.md` (FR-013), `docs/architecture/design.md` (D-49).

Der Auftraggeber nannte 2022 mit „ggf.": die Inflations- und Zinsschock-Baisse 2022 war kein Schuldenereignis im Sinne der These; je nach OQ-002-Schwelle läge ein Crash-Window vor (S&P 500 ca. 25 % Drawdown bis Oktober 2022). Readings: (a) Aufnehmen und das Ergebnis ausweisen — vermutlich eine Auslassung und damit ein ehrlicher Falsifikationsfall (recommended). (b) Nicht aufnehmen — 2022 bleibt als Kontrollfall außerhalb der Liste. (c) Aufnehmen, aber wie COVID 2020 als „exogener Schock" getrennt kennzeichnen, damit die These nicht an Ereignissen gemessen wird, die sie nicht behauptet.

## OQ-008: Wochen- oder Monatssnapshots für die committete Datenhistorie?

**Element:** NFR-006  
**Raised by:** /requirements, 2026-12-13  
**Blocking:** No  
**Status:** Open  
**Assumed:** Höchstens wöchentliche Snapshot-Commits — die konservativste Drossel, die die Tagesaktualität der Live-Seite nicht berührt.  

NFR-006 drosselt die committete Datenhistorie; der Auftraggeber nannte „Wochen- oder Monatssnapshots" ohne Festlegung. Readings: (a) Wöchentlich — genug Auflösung für den historischen Signalverlauf (recommended). (b) Monatlich — noch kleinere Repo-Historie, aber gröbere Auflösung der Snapshots.

## OQ-009: Wie kommen die Referenzindex-Kurse keylos ins System, wenn Stooqs CSV-Endpunkt hinter Anti-Bot-Wand und API-Key-Seite sitzt?

**Element:** FR-001  
**Raised by:** /requirements, 2026-12-13  
**Blocking:** No  
**Status:** Open  
**Assumed:** Yahoo-Finance-Chart-Endpunkt als Primärquelle, Stooq nur als Fallback bei Erreichbarkeit.  

C-005: Der keylose Stooq-CSV-Download ist mindestens seit 2026-12 durch eine Anti-Bot-Wand (SHA-256-Challenge) geschützt; Fallevidenz vom 2026-12-09 (market-signals #8) zeigt, dass CSV-Abrufe selbst nach gelöster Challenge mit „Access denied" verweigert wurden und `q/d/?s=…&get_apikey` eine API-Key-Seite ausliefert. Readings: (a) Yahoo-Finance-Chart-Endpunkt als Primärquelle, Stooq nur als Fallback, wenn erreichbar — beide stehen auf der verbindlichen Quellenliste (recommended). (b) Stooq-API-Key über die Captcha-Seite akzeptieren — verletzt die Entscheidung „ohne API-Key-Pflicht". (c) Stooq nur mit Challenge-Lösung versuchen — durch Fallevidenz widerlegt, keine verlässliche Basis.

## OQ-010: Welche freie Datenquelle trägt KI-/Rechenzentrums-Schulden?

**Element:** FR-028  
**Raised by:** /requirements, 2026-12-13  
**Blocking:** Yes  
**Status:** Resolved  
**Antwort (Nutzer, 2026-12-16):** Reading (a) erweitert — quantitativer KI-Korb über SEC EDGAR (Finanzierungslücke, Nettoverschuldung, Emissionen), Kreditspreads über FRED, dazu eine kuratierte Dealliste großer KI-Schuldenemissionen mit Betrag, Datum, Quelle; Fehlendes bleibt „nicht verfügbar" (FR-004), nie geschätzt. SEC EDGAR wird als freie Quelle in C-001 aufgenommen.  
**Resolved in:** `docs/requirements.md` (FR-028, FR-029, C-001).  

FR-028 und FR-029 verlangen einen eigenen KI-Schulden-Indikator, aber FRED, Stooq und Yahoo führen keine KI-spezifische Schuldenreihe; Unternehmensanleihen und Private Credit sind nur aggregiert oder gar nicht verfügbar. Bis zur Klärung bleibt der Indikator „nicht verfügbar" (FR-004). Readings: (a) Aggregierte Reihen zu Unternehmensanleihen als Näherung — billig, aber der KI-Anteil ist nicht isolierbar. (b) Kuratierte, quellenbelegte Ereignisliste großer KI-Schuldenemissionen — manuell gepflegt, außerhalb der drei automatisierten Quellen. (c) Indikator zurückstellen, bis eine belastbare freie Reihe existiert.

## OQ-011: Umfasst der 12-Monats-Verlauf nur das Thesen-Urteil oder auch den Gefahrenstatus je These?

**Element:** FR-017  
**Raised by:** /requirements, 2026-12-30  
**Blocking:** No  
**Status:** Resolved  
**Antwort (Nutzer, 2026-12-30):** Gefahrenstatus und Gesamtbewertung sind das gleiche — der Verlauf zeigt den Gefahrenstatus je Monat.  
**Resolved in:** `docs/requirements.md` (FR-017), `docs/architecture/design.md` (D-57).

Die Bewertung soll monatlich stattfinden; „Bewertung" kann das Urteil (gestärkt, abgeschwächt, widerlegt, nicht beurteilbar) oder die ganze Bewertungssektion samt Gefahrenstatus meinen. Readings: (a) Nur das Thesen-Urteil je Monat — genau der Begriff Thesen-Bewertung, kleinster Verlauf (recommended). (b) Zusätzlich der Gefahrenstatus (grün, gelb, orange, rot) je Monat im selben Verlauf.
