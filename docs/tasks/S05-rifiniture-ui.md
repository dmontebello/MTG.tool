# S05 — Rifiniture dopo S01–S03 (dalla revisione dell'architetto, 2026-12-15)

Branch `fix-ui-polish`. Riferimento: screenshot in `.github/review/s01..s03/` e tavole `docs/ui-tavole/`.
Correzioni piccole e indipendenti: un commit per punto, nell'ordine. Non cambiare altro.

1. **Conteggio dei cambi sbagliato (Suggerimenti).** In `gui/suggestions_area.py`, `show_set`, oggi
   `changes = sum(max(s.out_qty, s.in_qty) …)` somma uscite ed entrate singole: su Liesa di test dà
   "38 cambi su 20 consentiti" quando i cambi reali sono 20 (18 uscite + 2 scambi; vincolo (4) di
   doc 06 = carte di V0 tolte, basi escluse). Correggi: `cambi` = somma di `out_qty` dei suggerimenti
   che tolgono una carta non base (scambi e uscite); testo:
   `"{n} suggerimenti · {cambi} cambi su {limite} consentiti ({tolte} tolte, {aggiunte} aggiunte)"`.
   Test GUI: con il fixture e budget 150 il testo contiene "20 cambi su 20".
2. **Caselle invisibili a righe alterne (Suggerimenti).** Nello screenshot `s01/3-suggerimenti.png`
   le caselle non spuntate delle righe dispari non si vedono (righe 3, 5, 7…). Rendi visibile
   l'indicatore in entrambi i colori di riga (regola nel foglio di stile di `gui/theme.py` per
   l'indicatore delle celle selezionabili, bordo #9AA3AE su sfondo trasparente). Screenshot nella PR.
3. **Abbinamento scambi troppo debole.** Sullo stesso caso solo 2 suggerimenti su 38 sono scambi:
   l'utente deve accoppiare a mano 18 uscite e 18 entrate. In `optimize/suggestions.py`, dopo
   l'abbinamento per ruolo condiviso ≥ 0.5 (doc 06 §6, invariato), aggiungi un secondo passaggio:
   abbina le uscite e le entrate rimaste che condividono un ruolo con intensità ≥ 0.2 in entrambe, poi
   quelle dello stesso gruppo di tipo (Creature/Terre/… come `services/decklist.group_cards`), poi le
   restanti fra loro per valore (uscita a valore più basso con entrata a valore più alto). Uno
   scambio di secondo/terzo passaggio ha il motivo con prefisso "abbinamento indicativo:". Restano
   singoli solo se il numero di uscite e di entrate è diverso. Aggiorna doc 06 §6bis (una riga "Rev. S05")
   e i test di `tests/test_suggestions.py` (l'unione di tutti i suggerimenti resta S*).
4. **Testi in inglese nella GUI.** "deck has 99 cards, expected 100 (commander included)" compare in
   italiano nell'area Mazzo e Suggerimenti: aggiungi in `gui/labels.py` una funzione `it_error(msg)`
   che traduce i messaggi di `io_text.validate_deck` e di `deck_size_error` (regex sui testi attuali:
   numero carte, singleton, identità di colore, comandante mancante, carte sconosciute) e usala
   dove la GUI mostra errori di validazione. CLI invariata (resta in inglese).
5. **Prezzi con il punto.** La lista del Mazzo mostra "1.00 € CM~"; altrove si usa "1,00 €". Usa lo
   stesso formatter (`euro`) ovunque nella GUI.
6. **Doppio "Aiuto".** C'è sia la barra dei menu "Aiuto" (sopra la topbar) sia il pulsante "? Aiuto".
   Togli la barra dei menu; il pulsante della topbar apre un menu con "Guida utente (F1)" e
   "Informazioni su MTGtool"; la scorciatoia F1 resta (azione aggiunta alla finestra). Aggiorna
   `tests/test_help.py` se serve.
7. **"Profilo: profilo Gioco".** Nello StatusPanel la parola è ripetuta: mostra "Profilo: Gioco (it, en
   · ≥ SP · no foil)".
8. **Colonne tagliate (Suggerimenti).** "Perché" e "Δ pilastro" sono troncate e compare la barra di
   scorrimento orizzontale a 1440 px. "Perché" si allarga (stretch), le altre si adattano al
   contenuto; testo completo nel tooltip. Nessuno scroll orizzontale a 1440×900.

Accettazione: screenshot nuovi in `.github/review/s05/` (Mazzo e Suggerimenti), pytest/mypy/ruff
puliti, una PR verso main. **Non mergiare tu la PR**: la rivede l'architetto.
