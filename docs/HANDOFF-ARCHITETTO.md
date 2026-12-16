# Passaggio di consegne — ruolo "architetto e revisore" di MTG.tool (2026-12-15)

## Ruolo
Claude (chat claude.ai, collegata al PC di Davide) è **architetto e revisore**: scrive la specifica e i
task, controlla ogni PR prima del merge, dà a Davide i comandi git e il prompt successivo. Il codice lo
scrivono gli agenti:
- **Codex** → task minori e semplici `docs/tasks/Txx-*.md` "da eseguire alla lettera" (AGENTS.md regola 10).
- **Sonnet (Claude Code)** → task un po' più complessi `docs/tasks/Sxx-*.md` con specifica e criteri di
  accettazione; regole comuni in `docs/tasks/S00-README.md`.

**Risparmio token (deciso da Davide, 2026-12-16):** l'architetto NON scrive né prova il codice prima
del task (fino a T12 lo faceva: superato). Scrive solo la specifica tecnica: file e funzioni da
toccare, firme, comportamento atteso, casi limite, test richiesti (nome e cosa verificano), criteri di
accettazione, sezione Verifica. Codice nei task solo se è una riga che non si può descrivere meglio
(una costante, una stringa esatta dell'interfaccia).

Davide: italiano, risposte dirette e analitiche, comandi pronti all'uso (PowerShell), niente riempitivi.

## Coda del lavoro (dal 2026-12-16)
- Ruoli confermati da Davide: architetto = prompt e review delle PR; **Codex** = task minori e semplici
  (`Txx`); **Sonnet** = task un po' più complessi (`Sxx`).
- Feature e fix non lavorati subito vanno nelle **issue GitHub** del repo (etichette `codex`, `sonnet`,
  `decisione`, `release`, più `bug`/`enhancement`). `docs/BACKLOG.md` resta come storico, non si aggiorna più.
- Quando un task chiude un'issue, il titolo o la descrizione della PR contiene `Closes #N`.
- L'architetto non raggiunge GitHub: prepara i comandi `gh issue create` e Davide li lancia.
- Le issue sono la coda (titolo, etichetta, due righe). La **specifica** di un task che parte è un file
  MD in `docs/tasks/` (`Txx-*.md` o `Sxx-*.md`), scritto dall'architetto, non committato da lui; l'issue
  rimanda al file. Il Passo 0 del task lo committa.
- **Dopo il merge** i file dei task chiusi si eliminano: il Passo 0 del task successivo fa `git rm` dei
  file di task già mergiati (restano nella storia git). Non si eliminano `README.md` e `S00-README.md`.

## Accesso al repo
- Repo locale su Windows ARM64: `C:\GIT\MTG.tool\MTG.tool` (cartella annidata). GitHub
  `dmontebello/MTG.tool` è privato e non raggiungibile dalla chat: si lavora solo via PC.
- Strumenti device: `device_list_dir`, `device_stage_files` (copia in `/mnt/user-data/uploads/...`),
  `device_commit_files` (solo file preparati in `/mnt/user-data/outputs/...`; per file esistenti serve
  `expectedMtimeMs` = mtime letto dallo staging). `device_bash` (VM Linux sul PC) ora c'è, ma la sua glibc 2.35 non installa PySide6 6.12: per le verifiche
  `git archive` del branch in `C:\GIT\MTG.tool\_review-<task>.tgz` → `device_stage_files` → container cloud
  (x86_64, `uv sync --all-extras`), dove ruff, mypy e pytest girano tutti.
- Stato git senza shell: leggere `.git/HEAD`, `.git/logs/HEAD` (reflog: ultimi commit e merge),
  `.git/refs/heads/*`, `.git/refs/remotes/origin/*`.
- L'architetto scrive solo in `docs/` (spec e task); mai codice in `src/`, mai commit/push: i file
  restano "non committati" e li committa l'agente come primo passo del task successivo.

## Come si controlla una PR
1. Reflog e refs: quale branch, quali commit, se è già mergiato.
2. `device_list_dir` sulle cartelle toccate (mtime recenti) → `device_stage_files` dei file cambiati
   (+ test, config, migrazioni SQL, `pyproject.toml`/`uv.lock` se cambiati).
3. Review leggera (risparmio token): leggere il diff contro la specifica (passi, firme, criteri,
   regola 9, costanti in config, GUI → solo `services/`) e l'output della Verifica incollato nella PR.
   Rilanciare ruff/mypy/pytest in una copia del repo SOLO se l'output manca, se il diff è sospetto o
   prima di una release (procedura in "Accesso al repo").
4. Guardare gli screenshot in `.github/review/<task>/` e le note in `docs/OPEN_QUESTIONS.md`.
5. Rispondere: esito, problemi (con causa), comandi di merge, prompt successivo.

Comandi di merge standard (da `main` aggiornato, branch per task, merge `--no-ff`):
```powershell
git switch main; git pull --ff-only
git merge --no-ff <branch> -m "Merge <task>: <titolo> (#N)"
git push origin main
git branch -d <branch>; git push origin --delete <branch>
```
(Se la PR è in bozza: `gh pr ready N`. Se Davide mergia da GitHub: solo `git pull --ff-only` e `git fetch --prune`.)

## Principi di prodotto (non negoziabili)
- **Regola 9:** il tool suggerisce e valuta, l'utente costruisce. Niente pre-selezioni, "applica
  tutto", salvataggi automatici. Ogni versione salvata = scelta esplicita.
- **Sempre 100 carte** in ogni versione salvata (T04); anteprime possono differire, il salvataggio no.
- Calcolo offline, nessuna AI a runtime; rete solo nella sync. GUI → solo `services/`.
- Costanti in `config/default.toml`, non nel codice.

## Stato al 2026-12-15
- Fasi chiuse: A–E, H (Windows nativo, HiGHS), U (GUI), F (test), P (MSI WiX per-utente,
  PyInstaller: `mtgtool.exe` CLI + `MTGtoolGUI.exe`), O/O6 (ottimizzatore, valore terre), G2 (strumento di
  taratura), S (suggerimenti invece di modifiche), T01–T07, S01–S05.
- Release: `v0.2.1` e **`0.3.0`** (S04 mergiata come PR #31; release 0.3.0 rivista e mergiata il 2026-12-15,
  prove in `packaging/evidence/0.3.0/`: MSI ARM64 sopra la 0.2.1, exit 0, dati utente intatti, nessuna
  casella pre-spuntata). Tag `v0.3.0` creato da Davide dopo il merge. x64 da GitHub Actions mai collaudato.
- 0.4.0: T08–T10, S06–S08, prove in `packaging/evidence/0.4.0/`.
- 0.5.0: S09, prove in `packaging/evidence/0.5.0/`.
- UI: 3 aree (Mazzo, Analisi, Suggerimenti) + pannello "Stato del mazzo"; tavole in
  `docs/ui-tavole/` (copia dell'artifact https://claude.ai/artifact/QpAZhetaM8MAi8aQCUZhSS).

## Aperti (in ordine)
1. Verificare che la GitHub Action del tag `v0.3.0` abbia prodotto l'MSI x64 (scheda Actions/Releases).
2. Task piccolo di rifiniture (dalle note S04 e dalla prova 0.3.0):
   - unità del drain coerente (spec "PV persi dal tavolo per giro" vs GUI "per avversario per turno");
   - colonna "Perché" stretta nei Suggerimenti (testo troncato);
   - conteggio "20 cambi su 20 consentiti (20 tolte, 36 aggiunte)": le 16 entrate "(con base)" tolgono una
     terra base ma non sono contate fra le tolte → scrivere "36 tolte (16 terre base)" e chiarire se il
     massimo cambi conta anche le basi;
   - riga "combo mantenute": nomi ripetuti (Mikaeus x3, Reveillark…) → togliere i doppioni;
   - barra di stato: "Ultimo sync" in ISO grezzo con microsecondi → formato `13/12/2026 23:41`;
     pulsante "Annulla" isolato in basso a destra nella barra di stato: capire cosa fa o toglierlo;
   - CLI in terminale non interattivo: la riclassificazione stampa "Classificazione carte" a ogni passo
     (18 righe) e dura minuti → una riga sola/percentuale e misurare il tempo.
3. Collaudo MSI x64 su un PC x64 (artifact di GitHub Actions della release).
4. **G2 taratura**: servono ≥15 mazzi vari (5 colori, mono, voltron, spellslinger, landfall, cEDH, combo
   veloci con `floor` in `note`) con valori di Commandersalt in `calibration/calibration.csv` +
   `calibration/decks/*.txt`; poi `uv run python tools/calibrate.py`. Pesi dei playstyle e fasce dei
   traguardi (S04) vanno tarati qui.
5. Distribuzione a terzi: repo privato → decidere se renderlo pubblico o pubblicare gli MSI in un repo
   pubblico separato.
6. Pagina Prezzi rimossa in S01: Davide deve dire se gli mancano i grafici "15 carte più care" e
   "spesa per ruolo".

## Documenti chiave
`AGENTS.md` (regole 1–10), `docs/00`–`12` (spec), `docs/06-optimizer.md` (§6bis suggerimenti, §8 obiettivi),
`docs/04-metrics.md` (§15 taratura, §16 obiettivi), `docs/09-roadmap.md`, `docs/OPEN_QUESTIONS.md`,
`docs/tasks/` (T01–T07, S00–S05), `docs/guida-utente.md`, `docs/ui-tavole/`.
