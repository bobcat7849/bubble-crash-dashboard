# Traceability — FR/NFR-Abdeckung

Quelle: [requirements.md](requirements.md). Diese Matrix prüft **Präsenz** (jede Anforderung
mit umsetzendem Ticket und Nachweis), nicht Abdeckungsqualität — die bewertet der Review.
Test-ID-Präfix `TC-` verweist auf das QA-Design des jeweiligen Tickets; `live` heißt: erst nach
Push, Secret `FRED_API_KEY` und aktivierten Pages nachweisbar (Ticket [#1.6], TC-7.4–7.7).

| Anforderung | Umsetzendes Ticket | Test (offline) | Live-Nachweis |
|---|---|---|---|
| FR-001 | #1.2 | TC-5.8 | TC-7.5 |
| FR-002 | #1.2 | TC-5.1, TC-5.2, TC-5.7 | TC-7.4 |
| FR-003 | #1.2 | TC-5.6, TC-2.5 | — |
| FR-004 | #1.2 | TC-5.3, TC-5.4, TC-5.5, TC-5.11 | TC-7.4 |
| FR-013 | #1.4 | TC-6.1, TC-6.2, TC-6.10 | — |
| FR-014 | #1.4 | TC-6.3, TC-6.7 | — |
| FR-015 | #1.4 | TC-6.4, TC-6.5, TC-6.6, TC-6.9 | — |
| FR-017 | #1.3, #13, #14, #15, #16, #18, #19, #20 | TC-4.4, TC-4.9, TC-13.5, TC-13.6, TC-13.9, TC-13.13, TC-18.1, TC-18.2, TC-18.3, TC-18.4 | — |
| FR-018 | #1.5, #14, #15, #16 | TC-3.1, TC-3.4, TC-3.5, TC-3.7, TC-3.10, TC-13.1, TC-13.2, TC-13.3, TC-13.12, TC-13.14 | TC-3.11 |
| FR-019 | #1.5 | TC-3.6, TC-3.8, TC-3.9 | TC-3.11 |
| FR-025 | #8, #13, #14, #15, #16, #17 | TC-12.4, TC-12.5, TC-12.6, TC-13.1, TC-13.4, TC-13.7, TC-13.8, TC-13.10, TC-13.11, TC-13.12, TC-13.15 | — |
| FR-026 | #13, #14 | TC-13.3, TC-13.8 | — |
| FR-028 | #1.3, #8, #8.2, #8.3, #13, #14, #15, #16, #17 | TC-4.1, TC-4.5, TC-4.8, TC-4.10, TC-10.1, TC-10.2, TC-10.3, TC-10.4, TC-10.6, TC-12.1, TC-12.2, TC-13.1, TC-13.15 | live (TC-10.14: Kaltlauf 6 SEC + 3 OAS, hängt am Push+Secret) |
| FR-029 | #1.3, #8, #8.1, #8.2, #8.3, #13, #17 | TC-4.1, TC-4.7, TC-4.10, TC-9.1, TC-9.2, TC-9.3, TC-9.6, TC-10.1, TC-10.2, TC-10.3, TC-10.4, TC-10.6, TC-10.9, TC-12.1, TC-12.2, TC-12.3, TC-13.1, TC-13.15 | live (TC-9.7: ^BKX-Dichte, einmalig dokumentiert; TC-10.14: Kaltlauf 6 SEC + 3 OAS, hängt am Push+Secret) |
| FR-030 | #1.3, #8, #13, #17 | TC-4.3, TC-4.6, TC-12.1, TC-12.2, TC-13.1, TC-13.15 | — |
| NFR-001 | #1.2, #1.5 | TC-5.6, TC-3.1 | TC-7.7 |
| NFR-002 | #1.2 | TC-5.9 | TC-7.6 |
| NFR-003 | #1.3, #1.4, #1.5 | TC-4.9, TC-3.7 | — |
| NFR-004 | #1.2 | TC-5.3, TC-5.4, TC-5.5, TC-5.11 | TC-7.4 |
| NFR-005 | #1.5 | TC-3.8 | TC-7.6 |
| NFR-006 | #1.5, #1.6 | TC-2.5, TC-3.5, TC-3.6, `NFR-006-Kennzahl` | `live` (Repo-Größe per `git count-objects`) |

Anmerkungen:

- FR-018 wurde am 2026-12-27 an die Kapitelstruktur angepasst, FR-025 und die Bewertung (FR-017) hinzugefügt und nachgeschärft (Kapitel 2 nur Zuordnung, Kapitel 3 nur Backtesting pro These, Anhang am Seitenende, keine Methodik-Sektion; #13, #14); die Tests stehen in TC-13.1–TC-13.14. Die Nutzerentscheidungen vom 2026-12-28 (#15: Kapitel 1 nur die drei Thesen, Titel/Navigation/Verweise ohne das Wort „Kapitel" und mit vollen Titeln in der Navigation, keine Hinweistexte neben Titelzeilen, kein sichtbarer Lauf-Stempel, Backtesting und Bewertung je These in einem Kapitel — Kapitel 3–5 anstelle der bisherigen Kapitel 3–6) passen FR-018/FR-025/FR-017 an; die bestehenden TC-13.x-Tests werden dafür in #15 angepasst. Die abgenommene Struktur von #16 (Kapitel 1 und 2 zu „1: Die Thesen und ihre Indikatoren" zusammengeführt — fünf Top-Level-Abschnitte; einheitlicher Aufbau der These-Kapitel 2–4, Backtest vor Bewertung; Sparklines aus der Anhang-Indikatoren-Tabelle in die Backtest-Tabellen der These-Kapitel gezogen, jede Sparkline genau einmal) passt FR-018/FR-025/FR-017 an; die bestehenden TC-13.x-Tests werden dafür in #16 angepasst. Die Nutzerentscheidung vom 2026-12-28 (#17: jede Backtest-Tabelle führt vollständig alle Indikatoren aus Kapitel 1 auf — auch ohne Signalreihe —, jede Zeile mit einer kurzen Erklärung in einfachen Worten zu Kontext und Zusammenhang mit der These; diese bewusste Wiederholung ist vom Einmaligkeits-Prinzip ausgenommen) passt FR-025 an (FR-018, FR-025 und FR-017 unberührt). Die früheren Indikator-, Staatszinslast-, KI- und Board-FRs sind in FR-025 und FR-028–FR-030 zusammengeführt (Nutzerentscheidung 2026-12-28). Die Nutzerentscheidung vom 2026-12-28, den Anhang aufzulösen und seine Inhalte in die Kapitel 2–4 zu verschieben (Gefahrenstatus USA und KI-Schulden in Kapitel 2, Kreditspreads in Kapitel 3, Falsifikationsbericht sowie Datenbasis und Lücken in Kapitel 4), passt FR-025 an; die TC-13.x-Tests prüfen die neue Kapitelstruktur. Der Block „Gefahrenstatus USA" wurde am 2026-12-28 entfernt, weil kein FR ihn verlangt (D-43); die Anforderungen bleiben unverändert.
- Nutzerentscheidung 2026-12-30: Kapitel 1 entfernt (drei These-Kapitel, FR-025 und FR-017, D-50)
  und Leading-Indikatoren ergänzt (Hauspreis-Gap, SLOOS-Kreditstandards, BIS-DSR,
  10y−2y-Robustheitscheck; FR-028–FR-030, C-001, D-51); Tests TC-13.x und die neuen D-51-Tests
  sind angepasst.
- Nutzerentscheidung 2026-12-30 (#18): Gefahrenstatus = Gesamtbewertung, monatlich,
  Bewertungsverlauf der letzten 12 Monate je These (FR-017, D-57); Tests TC-18.1–TC-18.3.
- Nutzerentscheidung 2026-12-30 (#19): Gefahrenstatus und Bewertung in den Anforderungen zu
  einer Anforderung FR-017 (Bewertung/Gefahrenstatus, eine Regel für Urteil und Stufe)
  zusammengeführt (FR-017, D-58); Test TC-18.4.
- Nutzerentscheidung 2026-12-30 (#20): Urteil-Badge entfernt; Bewertung = Gefahrenstatus
  (FR-017, D-59); Schema 7, Tests TC-13.5, TC-13.6, TC-18.4 angepasst.
- FR-013–FR-015 sind laut Ticketumfang über den Backtest-Ausweis abgedeckt (Crash-Windows,
  Treffer, Kennzahlen).
- TC-7.8 (Reproduzierbarkeit über identischen Cache) ist durch TC-4.9 und TC-3.7
  (byte-identische Läufe) abgedeckt; kein Duplikat.
- TC-7.2 ist der autouse-Socket-Block in `tests/conftest.py` mit Canary TC-2.2.
- TC-7.1 (Gates) ist ein einmaliger Lauf, kein Testfall; Ergebnisse stehen im Ticket.
- `NFR-006-Kennzahl` ist der Messtest `test_nfr_006_repo_size_stays_below_one_gigabyte`
  (`tests/test_hardening.py`); die Repo-Größe selbst bleibt eine beobachtende Kennzahl.
