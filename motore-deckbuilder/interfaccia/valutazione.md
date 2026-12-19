# Proposta · Pagina Valutazione

Documento di interfaccia per un futuro task. [Indice del motore](../algoritmo/src/index.md) · [Contratto di sessione A9](../algoritmo/componenti/A9.md) · [App desktop](../../docs/11-desktop-app.md).

| Zona | Contenuto |
|---|---|
| Sinistra, sopra | Mazzo in uso con uscite marcate e aggiunte evidenziate. Accetta carte trascinate |
| Sinistra, sotto | Panchina temporanea. Le copie accantonate sono escluse dalla bozza |
| Centro | Lista risultante, quantità, conteggio su 100 e modifiche rispetto all’originale |
| Destra | Radar sovrapposto dei [quattro pilastri](../../docs/04-metrics.md) su scala 0–100, curva di mana comparata ad assi comuni, delta e costo |

Le due liste leggono una sola sessione per mazzo. Mantieni fissa la versione in uso fino alla conferma. Conserva bozza e panchina in memoria cambiando pagina o mazzo. Prima di chiudere l’app avvisa delle modifiche o delle carte in panchina che andrebbero perse e consenti di annullare la chiusura. Distingui le serie anche con etichette e tratti.

## Flusso

1. Mantieni la ricerca avanzata a schermo intero. In Valutazione usa ricerca rapida, filtri compatti e suggerimenti espandibili. Nessuna opzione preselezionata.
   - Per una sostituzione mostra separatamente **Alternative equivalenti** e **Cambi di funzione**. Indica la funzione persa e il beneficio atteso.
   - **Includi la panchina** vale solo per la ricerca richiesta. A ogni nuova ricerca riparti con la panchina esclusa dai suggerimenti, come in [A3](../algoritmo/componenti/A3.md).
2. Trascina dal mazzo alla panchina per rimuovere, dalla panchina per ripristinare, dai risultati o dai suggerimenti alla lista sinistra per aggiungere. Consenti più carte in eccesso per provare gruppi. Offri Annulla.
3. Mostra subito le differenze, poi le metriche analitiche, l’anteprima e la verifica automatica. Distingui il delta complessivo da quello dell’ultimo cambio. Con un totale diverso da 100 mantieni la serie originale, aggiorna i dati parziali e sospendi il radar della bozza. Indica le elaborazioni in corso e separa i risultati incerti dai consigli verificati.
4. **Applica modifiche** riguarda solo i cambi scelti manualmente. Ricontrolla versione di partenza, differenza non vuota, 100 carte, legalità e vincoli attivi. Mostra il riepilogo, richiedi nota e conferma. Se la versione è cambiata interrompi. Altrimenti salva una nuova versione.

La GUI chiama solo `services/`. Usa Worker annullabili con avanzamento per i calcoli lunghi. Scarta gli aggiornamenti obsoleti secondo A9. Nessun salvataggio automatico.
