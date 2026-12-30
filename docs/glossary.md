# Glossar

| Term | Definition | Avoid |
|---|---|---|
| Betreiber | Führt die Update-Skripte aus und veröffentlicht das Dashboard auf GitHub Pages. | |
| Analyst | Prüft Indikatoren, Backtest und Falsifikationsbericht im Detail. | |
| Leser | Ruft das veröffentlichte Dashboard ab, ohne Zugriff auf Skripte oder Rohdaten. | |
| Schuldenumverteilungs-These | „Jede Wirtschafts- und Börsenblase endet mit einer Umverteilung von Schulden. Schulden können nicht mehr beglichen werden und Banken gehen bankrott." — wörtlich vom Auftraggeber; das System prüft sie empirisch, seit 2026-12-27 gegliedert in drei Thesen (These, FR-026). | |
| These | Prüfbare Aussage des Auftraggebers; die drei Thesen — „Die Kreditausweitung hat eine Kreditblase gebildet.", „Die Schuldenlast wird auf die Banken abgewälzt.", „Die Blase platzt früher oder später." — gliedern die Schuldenumverteilungs-These (FR-026, Nutzerentscheidung 2026-12-27). | Hypothese |
| Thesen-Bewertung | Urteil über jede These aufgrund der Werte der Indikatoren — gestärkt, abgeschwächt, widerlegt oder „nicht beurteilbar" (FR-027); Datenlücken werden ausgewiesen, nichts wird geschätzt (FR-004). | |
| Bewertungsverlauf | Der Gefahrenstatus je These und Monat für die letzten 12 Monate, chronologisch mit dem jüngsten Monat zuletzt im Dashboard angezeigt (FR-017). | |
| Schuldenumverteilung | Verlagerung nicht mehr tragbarer Verluste und Ausfallrisiken zwischen Schuldnern, Gläubigern, Banken und Staat — durch Ausfall, Bailout oder Verstaatlichung; laut These das Ende jeder Blase. | Vermögensumverteilung |
| Bailout | Rettung eines Schuldners oder einer Bank durch Dritte (meist Staat oder Zentralbank), die die Verluste ganz oder teilweise übernimmt. | Rettungsschirm |
| Distress | Zustand, in dem der Schuldendienst nicht mehr sicher tragbar ist; Vorstufe von Ausfall oder Bailout. | |
| Credit-to-GDP-Gap | Kreditbestand des privaten nichtfinanziellen Sektors in % des BIP, bereinigt um seinen langfristigen Trend (HP-Filter); BIS-Methodik, lokal berechnet (C-002). | Kreditlücke |
| HP-Filter | Glättungsverfahren zur Trendschätzung einer Zeitreihe; Parameter werden zentral dokumentiert. | |
| Haushaltsschuldenquote | Schuldenstand der Haushalte in % des BIP; Wachstumsraten (3 und 5 Jahre) messen die Kreditausweitung. | |
| Unternehmensschuldenquote | Schuldenstand der nichtfinanziellen Unternehmen in % des BIP; Wachstumsraten (3 und 5 Jahre) messen die Kreditausweitung. | |
| KI-Schulden | Schuldenfinanzierung der KI-Infrastruktur (Hyperscaler, Rechenzentrumsbetreiber, Zweckgesellschaften), über Anleihen oder Private Credit; Indikatoren für These 1 (FR-028, OQ-010). | |
| Staatszinslast | Zinsausgaben der US-Bundesregierung der letzten 12 Monate (Mrd. USD) samt Anteil am BIP und effektivem Zins; Beobachtung (D-18). | |
| Delinquenzrate | Anteil notleidender Kredite an allen Krediten einer Bankkategorie (%, Fed); die Unternehmenskredit-Delinquenzrate ist Indikator für These 2 (FR-029). | |
| Perzentil der Historie | Rang des aktuellen Werts innerhalb seiner eigenen Monatshistorie in Prozent — reine Einordnung, kein Signal, nicht kalibriert (FR-025, D-18). | |
| Finanzierungslücke | Investitionen (Capex) minus operativer Cashflow je Periode; dauerhaft negative Lücken erfordern externe Finanzierung (FR-028). | |
| Debt-Service-Ratio | Zins- und Tilgungszahlungen eines Sektors in % seines Einkommens. | Schuldendienstquote |
| Hauspreis-Gap | Abweichung realer Wohnimmobilienpreise vom langfristigen Trend (einseitiger HP-Filter); Signal > 11 % (FR-028, FR-029, D-51). | |
| SLOOS-Kreditstandards | Nettoanteil der US-Banken, die ihre Standards für C&I-Kredite an große und mittlere Firmen straffen; Signal > 20 pp (FR-029, D-51). | |
| BIS-Debt-Service-Ratio | Zins- und Tilgungszahlungen des privaten nichtfinanziellen Sektors am Einkommen, als Abweichung vom laufenden Mittel; Signal > 1,4 pp (FR-029, D-51). | |
| Robustheitscheck | Zusätzlich ausgewiesener Wert mit Schwelle, der nicht zur Urteilsbasis und nicht zum Gefahrenstatus zählt (FR-030, FR-015). | |
| Margin Debt | Kredite, die Wertpapierkunden bei Brokern gegen Depotwerte aufnehmen. | |
| Marktkapitalisierung | Börsenwert aller notierten Aktien eines Marktes; Referenzgröße für Margin Debt (FR-028). | |
| Bankausfall | Schließung oder regulatorische Übernahme einer Bank; hier: jährliche Anzahl, USA (FDIC via FRED, C-004). | |
| Yield Curve | Zinsstrukturkurve; Inversion (langfristiger Satz unter dem kurzfristigen, z. B. 10y−3m ≤ 0) wirkt im System nur bestätigend (FR-030). | Zinskurve |
| Drawdown | Rückgang eines Referenzindex von seinem bisherigen Höchststand, in Prozent. | |
| Crash-Window | Zeitraum um den Ausbruch einer Referenzkrise; operationalisiert als Drawdown ≥ X % innerhalb von Y Monaten (X, Y: OQ-002). | Crash-Zeitraum |
| Referenzkrise | Dokumentierte Krise des Backtests: 1987, Dotcom 2000, 2008; COVID 2020 und 2022 sind exogene Schocks (separat, nicht in der Thesen-Wertung; 2022 per Default aus, OQ-007); 1929 ausgenommen. | Testkrise |
| Referenzindex | Für Drawdown und Crash-Window herangezogener Aktienindex (S&P 500, NASDAQ Composite). | |
| Signal | Ein Indikator überschreitet seine dokumentierte Schwelle (OQ-004). | |
| Indikator | Der These zugeordnete Größe mit dokumentierter Signal-Schwelle (FR-028–FR-030); zählt in die Thesen-Bewertung (FR-027) und den Gefahrenstatus (FR-017), im Backtest gezeigt als Signalreihe oder als „nicht backtestbar" (FR-015). | |
| Beobachtung | Angezeigte Größe ohne dokumentierte Schwelle; signalisiert nie und zählt in kein Urteil und keinen Gefahrenstatus (FR-015). | |
| Composite-Score | Gewichtete Zusammenfassung der verfügbaren Indikatoren je Land (Gewichte: OQ-003); unvollständige Indikatorbasis wird gekennzeichnet, nie still grün bewertet — mindestens ein Schulden-/Kreditindikator erforderlich, sonst kein Wert. | Gefahrenscore |
| Schuldendruck-Index (SDI) | Produktname des Composite-Score im System (OQ-003, design.md § 5): thesenfest gewichtete Schuldendruck-Messzahl je Land; mindestens ein Schulden-/Kreditindikator erforderlich, sonst „nicht verfügbar", die Yield Curve wirkt nie allein (FR-030). | |
| Gefahrenstatus | Gesamtbewertung der These: Stufe je These aus grün, gelb, orange, rot, abgeleitet aus den Indikatoren der These und ihren dokumentierten Schwellen (FR-017). | Ampel |
| Alarmlogik | Die Regeln, die aus Indikator-Schwellen den Gefahrenstatus je These ableiten. | |
| Lead Time | Monate zwischen erstem Signal und Beginn des zugehörigen Crash-Window. | Vorlauf |
| Fehlalarm | Signal, dem innerhalb der Frist (OQ-002) kein Crash-Window folgt. | False Positive |
| Auslassung | Referenzkrise, deren Crash-Window kein Signal vorausging. | False Negative |
| Precision | Anteil der Signale, auf die ein Crash-Window folgt. | Trefferquote |
| Recall | Anteil der Referenzkrisen, deren Crash-Window ein Signal vorausging. | |
| BIS | Bank für internationalen Zahlungsausgleich; Ursprung der Credit-Gap-Methodik, dessen Kreditdaten FRED teils spiegelt (C-002). | |
| FRED | Federal Reserve Economic Data, freies Datenarchiv der St. Louis Fed; Abruf primär über die offizielle REST-API mit kostenlosem Key, ohne Key degradiert auf den CSV-Endpunkt (C-001). | |
| Stooq | Freie Börsendatenplattform; CSV-Download mindestens seit 2026-12 hinter Anti-Bot-Wand und teils API-Key-Pflicht (C-005, OQ-009); Quelle der Referenzindex-Kurse neben Yahoo Finance (FR-001). | |
| Yahoo Finance | Marktdatenquelle über einen inoffiziellen, keylosen Chart-Endpunkt (C-005); je Verfügbarkeit primäre Quelle oder Fallback der Referenzindex-Kurse (FR-001, OQ-009). | |
