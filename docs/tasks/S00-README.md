# Task per Sonnet (S01–S04) — riprogettazione UI e obiettivi del mazzo

Riferimento visivo obbligatorio: le tavole in `docs/ui-tavole/` (copia dell'artifact "MTGtool — tavole UI",
https://claude.ai/artifact/QpAZhetaM8MAi8aQCUZhSS). Leggi prima `docs/ui-tavole/README.md`. In caso di dubbio vince la tavola; se tavola e testo divergono, segnala nella PR.

Regole comuni:
- Leggi AGENTS.md (regole 1–10). La regola 9 vale ovunque: il tool suggerisce, l'utente sceglie;
  niente pre-selezioni, niente "applica tutto", niente salvataggi automatici.
- La GUI chiama solo `services/` (doc 11 §2). Se ti serve un dato che i services non danno, aggiungi
  una funzione in `services/` con il suo test, non query SQL nella GUI.
- Riusa i widget esistenti (`Table` con l'ordinamento di T07, `Chart`, `workers`) prima di crearne.
- Testi dell'interfaccia in italiano, frasi brevi, niente sigle non spiegate (tooltip se serve).
- Ogni comando nuovo ha il suo tooltip (`toolTip()` non vuoto: una frase, cosa fa o cosa significa);
  `tests/test_tooltips.py` lo verifica per le finestre esistenti: aggiungi la finestra nuova al test.
- Un branch e una PR per task, nell'ordine S01 → S02 → S03 → S04. Ogni PR: screenshot offscreen di
  ogni area toccata (come `.github/review/phase-u/`), `uv run pytest`, `mypy src`, `ruff` puliti.
- Se una scelta non è coperta né dal task né dalla tavola: scegli la più semplice, scrivila in
  `docs/OPEN_QUESTIONS.md` e nella PR. Non allargare il task.
