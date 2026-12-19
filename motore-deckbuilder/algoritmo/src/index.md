# Motore deckbuilder · indice A0–A9

Proposta tecnica per lo sviluppo futuro. Compilazione e calcoli locali deterministici, senza IA. Rete facoltativa dopo la prima acquisizione. Prezzi aggiornabili su richiesta con il flusso esistente. Nessun salvataggio automatico. Per implementare valgono [AGENTS.md](../../../AGENTS.md) e l’issue approvata.

**Lettura minima per un agente.** Leggi l’indice e la fase richiesta. Segui i collegamenti alle dipendenze solo per i dati necessari. Consulta il [paper](mdPaper.md) per formule estese, prove e limiti. Il [§17.2](mdPaper.md#motore-attuale) descrive il motore esistente.

| Fase e specifica | Risultato | Riferimento |
|---|---|---|
| [A0.1 · Catalogo](../componenti/A0.1.md) | Identità, facce, generazioni e isolamento | [Dati](../../../docs/02-database.md) |
| [A0.2 · Sincronizzazione](../componenti/A0.2.md) | Controllo all’avvio e aggiornamento delle sorgenti | [Sorgenti](../../../docs/01-data-sources.md) |
| [A0.3 · Grammatica](../componenti/A0.3.md) | Produzioni e operazioni tipizzate | [A1](../componenti/A1.md) |
| [A0.4 · Coordinate](../componenti/A0.4.md) | Registro degli assi e compatibilità | [A2](../componenti/A2.md) |
| [A0.5 · Compilazione](../componenti/A0.5.md) | Dipendenze e ricostruzione incrementale | [A0.1](../componenti/A0.1.md) |
| [A0.6 · Lacune](../componenti/A0.6.md) | Copertura parziale e gestione delle novità | [A8](../componenti/A8.md) |
| [A0.7 · Versioni](../componenti/A0.7.md) | Compatibilità, attivazione e ripristino | [A9](../componenti/A9.md) |
| [A0.8 · Qualità](../componenti/A0.8.md) | Invarianti, misure e prove di rilascio | [§15](mdPaper.md#falsificazione) |
| [A1 · Semantica](../componenti/A1.md) | Abilità ed effetti strutturati | [§3](mdPaper.md#semantica) |
| [A2 · Vettori](../componenti/A2.md) | Funzioni, eventi, reazioni, difese | [§§4–6](mdPaper.md#vettori) |
| [A3 · Candidate](../componenti/A3.md) | Alternative, complementi e gruppi | [§6.2](mdPaper.md#vettori) |
| [A4 · Risorse](../componenti/A4.md) | Azioni pagabili in sequenza | [§§3.4–3.6](mdPaper.md#risorse), [§§7.5–7.8](mdPaper.md#accesso) |
| [A5 · Strategia](../componenti/A5.md) | Profilo, vincoli e utilità | [§8](mdPaper.md#utilita) |
| [A6 · Simulazione](../componenti/A6.md) | Esiti per scenario e replica | [§12](mdPaper.md#simulazione) |
| [A7 · Ottimizzazione](../componenti/A7.md) | Liste ammissibili e finaliste | [§§9–11](mdPaper.md#vincolioperativi) |
| [A8 · Verifica](../componenti/A8.md) | Beneficio, incertezza e dipendenze | [§11.2](mdPaper.md#raccomandazioni), [§12](mdPaper.md#simulazione) |
| [A9 · Sessione e delta](../componenti/A9.md) | Stato temporaneo e confronti coerenti | [§8.2](mdPaper.md#utilita) |

## Contratto comune

- Liste = multinsiemi per `oracle_id`, comandanti inclusi. `|X|` conta le copie. Ordine canonico per zona e identificativo, con quantità.
- V = versione in uso se presente. D = bozza. R = residuo dopo le uscite. X = ipotesi completa. Z = riferimento completo dichiarato.
- C = dati locali versionati, profilo prezzi, regole, richieste, configurazione, politica di gioco, scenari e seed. Congela C prima di confrontare le liste. Parametri numerici da configurazione. Ignoto ≠ zero.

A0 definisce il catalogo e coordina A1 e A2. A0.7 controlla anche la compatibilità delle regole prima della compilazione. Il flusso automatico descritto in A0.2 è previsto per lo sviluppo futuro. Oggi il [controllo all’avvio](../../../docs/11-desktop-app.md) richiede conferma per il download.

## Ordine di esecuzione

```text
Avvio               A0.1 → A0.2 (se abilitato)
Compilazione        A0.5 → A1 con A0.3 → A2 con A0.4, lacune A0.6
Pubblicazione       A0.8 → A0.7 → nuova generazione per A9
Richiesta            A9 → A5 (fissa obiettivo) → A3 → A7 → A8 → A9
Valutazione          A7 e A8 chiamano A6, che usa A4 e restituisce esiti ad A5
```

[Proposta per la pagina Valutazione](../../interfaccia/valutazione.md) · [Protocollo di validazione](mdPaper.md#sviluppo)
