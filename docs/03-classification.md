# 03 — Classificazione: ruoli, feature, meccaniche, tema

Per gli sviluppi futuri, il [paper, §§3.7–3.8](../motore-deckbuilder/algoritmo/src/mdPaper.md#difesa), tratta bersagli e priorità. Il [§6.2](../motore-deckbuilder/algoritmo/src/mdPaper.md#vettori) collega le abilità alle viste vettoriali e distingue i tag delle carte dai temi dei mazzi.

La classificazione è un passo batch eseguito a fine `sync` (e con `mtgtool classify`).
Scrive `card_role`, `card_feature`, `card_mechanic`. È deterministica e idempotente
(DELETE + INSERT per `oracle_id`).

## 1. Pre-processing del testo

`clean_text(card) -> str`:
1. `oracle_text` in minuscolo.
2. Sostituire il nome della carta (e il nome di ogni faccia, e la parte prima della virgola
   per leggendari tipo "Liesa, Shroud of Dusk" → "liesa") con `cardname`.
   Sostituire con `cardname` anche gli auto-riferimenti del nuovo oracle text Scryfall:
   `this (creature|artifact|enchantment|land|planeswalker|permanent|spell|card|battle|vehicle)`.
3. Rimuovere il reminder text: regex `\([^)]*\)` → `""`.
4. Normalizzare spazi multipli in uno.

Tutte le regex sotto si applicano a `clean_text` con `re.IGNORECASE | re.MULTILINE`.

## 2. Ruoli (enum `Role`)

| Role | Significato |
|---|---|
| `LAND` | terra (type_line contiene "Land") |
| `RAMP_ROCK` | artefatto non-terra che produce mana |
| `RAMP_DORK` | creatura che produce mana |
| `RAMP_LAND` | mette terre in gioco extra / cerca terre sul campo |
| `RAMP_RITUAL` | istantaneo/stregoneria che aggiunge mana una volta |
| `FAST_MANA` | mana netto positivo nel turno in cui entra (vedi §3.2) |
| `COST_REDUCER` | riduce costi |
| `DRAW` | vantaggio carte |
| `TUTOR` | cerca una carta non-terra nel grimorio (o qualunque carta) |
| `REMOVAL` | rimozione mirata |
| `BOARD_WIPE` | rimozione di massa |
| `COUNTER` | contromagia |
| `PROTECTION` | protegge i propri permanenti (hexproof, indistruttibile, fase) |
| `RECURSION` | riporta carte dal cimitero |
| `GRAVEYARD_HATE` | esilia cimiteri |
| `LIFEGAIN` | guadagno vita |
| `DRAIN` | fa perdere vita agli avversari |
| `SAC_OUTLET` | sacrificio come costo senza mana (o a costo basso) |
| `TOKEN_MAKER` | crea pedine |
| `FINISHER` | chiude la partita (vedi regola) |
| `STAX` | limita gli avversari (tasse, blocchi) |
| `MASS_LAND_DENIAL` | distrugge/blocca terre in massa |
| `EXTRA_TURN` | turni extra |

Una carta può avere più ruoli. `intensity ∈ [0,1]`.

### 2.1 Priorità delle sorgenti

1. `config/overrides.toml` (manuale) — vince su tutto.
2. Scryfall otag (mappa in §2.2) — intensità base `config.classify.otag_base = 0.8`.
3. Regex (§2.3) — intensità base indicata per regola.
Se un ruolo è trovato da otag E da regex: `intensity = max(otag_base, regex_value)` poi si
applicano i modificatori §3. Source = `otag`.

### 2.1b Guardie sugli otag (rev. 2026-12-12)

L'otag `tutor` di Scryfall include anche le carte che cercano solo terre (es. The Birth of Meletis,
Clay-Fired Bricks): contarle come TUTOR gonfia Consistency e fa proporre all'ottimizzatore
"tutor" da 0,12 € al posto di Demonic Tutor. Regola: dopo aver applicato gli otag,
- se la carta ha TUTOR ma la frase di ricerca (`search(es)? (your|their) library for ...`) nomina solo
  terre (`land card`, `basic land`, `plains|island|swamp|mountain|forest card`, `gate card`) → togliere
  TUTOR; se la terra va sul campo → `RAMP_LAND` (intensità regex), altrimenti nessun ruolo;
- stessa logica per gli otag che mappano su ruoli diversi dal testo reale: un ruolo da otag resta solo se
  non contraddice un'esclusione esplicita delle regole regex (colonna "vincoli" di §2.3).
Test manuali: The Birth of Meletis, Clay-Fired Bricks, Land Tax, Knight of the White Orchid NON TUTOR;
Demonic Tutor, Vampiric Tutor, Enlightened Tutor TUTOR.

### 2.1c Guardia sul mana condizionato (rev. 2026-12-13, O3)

Colossal Plow (Veicolo, crew 6: "Whenever this Vehicle attacks, add {W}{W}{W}") risultava FAST_MANA 1.0
(regex) + RAMP_ROCK 1.0 (otag) ed era la carta nuova con v più alto. Regola, dopo regex e otag:
una carta perde FAST_MANA, RAMP_ROCK e RAMP_DORK (qualunque sorgente) se OGNI frase `add {…}` /
`add (one|two|three|x) mana` del testo sta in un'abilità innescata da `attacks`, `blocks`,
`deals (combat )?damage`, `becomes tapped` oppure in un'abilità di un Veicolo che richiede crew.
Restano validi: abilità `{T}: Add`, mana all'ETB, al mantenimento, rituali (istantanei/stregonerie).
Le regex stanno in `[mana_guard]` di `roles_rules.toml`. Test: Colossal Plow NON FAST_MANA/RAMP_ROCK;
Sol Ring, Arcane Signet, Birds of Paradise, Dark Ritual invariati. Rieseguire `classify` e
`tests/golden` (rigenerare il golden se cambia, spiegando il diff nella PR).

### 2.2 Mappa otag → ruolo

```toml
[otag_to_role]
"ramp" = "RAMP_ROCK"          # raffinato in §3.1 in ROCK/DORK/LAND/RITUAL per tipo carta
"mana-rock" = "RAMP_ROCK"
"mana-dork" = "RAMP_DORK"
"land-ramp" = "RAMP_LAND"
"ritual" = "RAMP_RITUAL"
"cost-reducer" = "COST_REDUCER"
"draw" = "DRAW"
"card-advantage" = "DRAW"
"tutor" = "TUTOR"
"removal" = "REMOVAL"
"creature-removal" = "REMOVAL"
"artifact-removal" = "REMOVAL"
"enchantment-removal" = "REMOVAL"
"board-wipe" = "BOARD_WIPE"
"sweeper" = "BOARD_WIPE"
"counterspell" = "COUNTER"
"protection" = "PROTECTION"
"recursion" = "RECURSION"
"reanimation" = "RECURSION"
"graveyard-hate" = "GRAVEYARD_HATE"
"lifegain" = "LIFEGAIN"
"drain" = "DRAIN"
"sacrifice-outlet" = "SAC_OUTLET"
"token-generator" = "TOKEN_MAKER"
"stax" = "STAX"
"tax" = "STAX"
"mass-land-denial" = "MASS_LAND_DENIAL"
"extra-turn" = "EXTRA_TURN"
"fast-mana" = "FAST_MANA"
```

### 2.3 Regole regex (config/roles_rules.toml)

Formato:

```toml
[[rule]]
role = "DRAW"
pattern = '''draws? (a|one|two|three|four|x|\d+) cards?'''
intensity = 0.5
types_any = []          # se non vuoto, la type_line deve contenere uno di questi
types_none = []         # la type_line NON deve contenere questi
```

Regole iniziali (copiare così):

| role | pattern | intensity | vincoli |
|---|---|---|---|
| DRAW | `draws? (a\|one) card` | 0.3 | |
| DRAW | `draws? (two\|three\|four\|five\|six\|seven\|x\|\d+) cards` | 0.6 | |
| DRAW | `(whenever\|at the beginning of)[^.]*draws? (a\|one\|two\|x\|\d+) cards?` | 0.9 | |
| TUTOR | `search(es)? (your\|their) library for (a\|an\|up to one\|one) (card\|[a-z ]*?(creature\|artifact\|enchantment\|instant\|sorcery\|planeswalker\|permanent)) card` | 0.8 | escluso se il match contiene `basic land` o `land card` |
| RAMP_LAND | `search(es)? your library for (up to (two\|three\|x) \|a \|an )?(basic )?lands? cards?[^.]*onto the battlefield` | 0.7 | |
| RAMP_LAND | `you may play an additional land` | 0.6 | |
| RAMP_ROCK | `\{t\}[^:]*: add ` | 0.7 | types_any=["Artifact"], types_none=["Land","Creature"] |
| RAMP_DORK | `\{t\}[^:]*: add ` | 0.7 | types_any=["Creature"] |
| RAMP_RITUAL | `^add \{` oppure `add (\{[wubrgc]\}){2,}` | 0.4 | types_any=["Instant","Sorcery"] |
| COST_REDUCER | `cost(s)? \{\d\} less to cast` | 0.6 | |
| REMOVAL | `(destroy\|exile) target (creature\|artifact\|enchantment\|planeswalker\|permanent\|nonland permanent)` | 0.7 | |
| REMOVAL | `deals? (\d+\|x) damage to (any target\|target creature\|target planeswalker)` | 0.5 | |
| REMOVAL | `target (player\|opponent) sacrifices a (creature\|permanent)` | 0.5 | |
| REMOVAL | `return target (creature\|nonland permanent)[^.]* to its owner's hand` | 0.4 | |
| BOARD_WIPE | `(destroy\|exile) (all\|each) (other )?(creatures\|nonland permanents\|permanents\|artifacts\|enchantments)` | 0.9 | |
| BOARD_WIPE | `all creatures get -(\d+\|x)/-(\d+\|x)` | 0.8 | |
| BOARD_WIPE | `each (player\|opponent) sacrifices (all\|two\|three\|x\|\d+)` | 0.6 | |
| COUNTER | `counter target (spell\|creature spell\|noncreature spell\|activated)` | 0.8 | |
| PROTECTION | `(creatures\|permanents) you control (gain\|have) (hexproof\|indestructible\|protection\|shroud)` | 0.8 | |
| PROTECTION | `target (creature\|permanent) you control (gains\|has) (hexproof\|indestructible\|protection)` | 0.5 | |
| RECURSION | `return (target\|up to \w+ target\|a\|all)[^.]* from (your\|a) graveyard to (the battlefield\|your hand)` | 0.6 | |
| GRAVEYARD_HATE | `exile (all cards from )?(target player's\|each opponent's\|all) graveyards?` | 0.7 | |
| LIFEGAIN | `(you )?gains? (\d+\|x\|that much) life` | 0.5 | |
| LIFEGAIN | `\blifelink\b` | 0.4 | |
| DRAIN | `(each opponent\|target opponent\|target player\|each player\|that player\|they) loses? (\d+\|x\|that much) life` | 0.7 | |
| SAC_OUTLET | `sacrifice (a\|another) (creature\|artifact\|permanent)[^:]*:` | 0.8 | |
| TOKEN_MAKER | `create[s]? (a\|an\|one\|two\|three\|x\|\d+\|that many)[^.]*tokens?` | 0.6 | |
| STAX | `(spells\|abilities)[^.]* cost \{\d\} more` | 0.7 | |
| STAX | `(players\|opponents) can't (cast\|search\|draw more\|untap)` | 0.8 | |
| MASS_LAND_DENIAL | `(destroy\|exile) all lands` | 1.0 | |
| MASS_LAND_DENIAL | `lands don't untap\|players can't untap more than` | 0.9 | |
| EXTRA_TURN | `takes? an extra turn` | 1.0 | |

`LAND` si assegna da `card.is_land` con intensità 1.0 (non da regex).

### 2.4 FINISHER (regola, non regex)

`FINISHER` con intensità:
- 1.0 se la carta è in una `combo` con `produces` contenente "win the game" o "Infinite damage"
  o "Infinite lifeloss" (vedi doc 04 §8);
- 0.8 se oracle_text contiene `you win the game` o `each opponent loses (\d+|x|half)` o
  `creatures you control get \+\d+/\+\d+ and gain (trample|flying)` (overrun);
- 0.6 se `DRAIN` con `is_repeatable = 1`;
- 0.5 se creatura con `power >= 6` o (`power >= 4` e keyword in {Flying, Trample, Menace,
  Unblockable "can't be blocked"});
- altrimenti nessun ruolo FINISHER.

## 3. Feature numeriche e modificatori di intensità

Feature in `card_feature` (tutte con default 0 se non trovate):

| feature | Estrazione |
|---|---|
| `is_instant_speed` | 1 se type_line contiene "Instant" o keyword "Flash" |
| `is_repeatable` | 1 se testo contiene `whenever` o `at the beginning of` o un'abilità attivata `[^.]*:` diversa da abilità di mana |
| `mana_produced` | numero di simboli dopo `add`: conta `\{[wubrgc]\}` nella prima frase che inizia con `add`; `add two mana` → 2; `add three mana` → 3; `add x mana`/`one mana of any color` → 1 |
| `mana_net_first_turn` | `mana_produced - cmc` se la carta non entra tappata (`enters tapped` assente) e non è creatura; altrimenti `-cmc` |
| `draw_amount` | numero estratto dalla regola DRAW (a/one=1, two=2, …, x=3) |
| `drain_amount` | numero in `loses (\d+\|x\|that much) life` (x/that much = 2) |
| `drain_trigger` | codice trigger (§5) |
| `lifegain_amount` | numero in `gains? (\d+\|x\|that much) life` (x/that much = 2) |
| `tutor_scope` | 1.0 "card"; 0.7 creature; 0.6 artifact/enchantment/instant/sorcery; 0.5 altro |
| `tutor_dest` | 1.0 hand; 0.8 top of library (anche "on top"); 1.1 battlefield |
| `removal_scope` | 1.0 permanent/nonland permanent; 0.8 creature/planeswalker; 0.6 artifact/enchantment; 0.5 damage-based |
| `enters_tapped` | 1 se `enters the battlefield tapped` o `enters tapped` (rilevante per terre) |
| `land_colors` | numero di colori in `produced_mana` esclusa C (solo terre) |

### 3.1 Modificatori (applicati dopo la sorgente, clamp finale a [0,1])

- `TUTOR`: `intensity = otag/regex_base × tutor_scope × tutor_dest`; se `cmc ≤ 2` × 1.15.
- `REMOVAL`: `× removal_scope`; se `is_instant_speed` × 1.1; se `cmc ≤ 2` × 1.1; se exile × 1.05.
- `BOARD_WIPE`: se il testo contiene `you control` nella parte di esclusione ("creatures you don't control", "each creature your opponents control") × 1.2 (one-sided).
- `DRAW`: se `is_repeatable` → `max(intensity, 0.9)`; altrimenti `min(1, 0.25 × draw_amount + 0.1)`.
- `RAMP_*`: `RAMP_ROCK` e `RAMP_DORK` `× clamp(mana_produced / 1.5, 0.5, 1.33)`; la classificazione `ramp`
  generica da otag si assegna a ROCK se type_line contiene Artifact, DORK se Creature, RITUAL se
  Instant/Sorcery, LAND altrimenti.
- `FAST_MANA`: assegnare (intensità 1.0) se `mana_net_first_turn ≥ 1` oppure (`cmc == 0` e
  `mana_produced ≥ 1`). Esempi attesi: Sol Ring, Mana Crypt, Mana Vault, Jeweled Lotus, Chrome Mox.
- `LAND`: nessun modificatore.

## 4. Meccaniche (produce/consume) per la sinergia

Una meccanica collega carte che "producono" un evento/risorsa con carte che lo "consumano".
Regex in `config/roles_rules.toml` sezione `[[mechanic]]` con `mechanic`, `direction`, `pattern`, `weight`.

| mechanic | produce (pattern) | consume (pattern) |
|---|---|---|
| `LIFEGAIN` | `gains? (\d+\|x\|that much) life`, `lifelink` | `whenever you gain life`, `if you (would )?gain(ed)? life` |
| `LIFELOSS_OPP` | `(each opponent\|target opponent\|target player\|each player\|that player\|they) loses?` | `whenever an opponent loses life` |
| `PAY_LIFE` | `pay (\d+\|x) life` | `whenever you (pay\|lose) life` |
| `CREATURE_DIES` | `sacrifice (a\|another) creature`, `destroy (target\|all) creature`, `(target player\|each opponent) sacrifices a creature` | `whenever (cardname or )?(a\|another\|a nontoken)? ?creature (you control )?dies`, `whenever a creature an opponent controls dies` |
| `SACRIFICE` | `create[^.]*tokens?` (fodder) | `sacrifice (a\|another) (creature\|permanent)[^:]*:` |
| `TOKENS` | `create[^.]*tokens?` | `(for each\|whenever a) (creature )?token`, `tokens you control get` |
| `ETB` | type_line contiene "Creature" (peso 0.3) | `whenever (a\|another) (creature\|nontoken creature)[^.]* enters` |
| `GRAVEYARD_FILL` | `mill`, `discard`, `surveil` | `from your graveyard`, `card(s)? in your graveyard` |
| `COUNTERS_P1` | `\+1/\+1 counter` | `(for each\|with) a? ?\+1/\+1 counter`, `whenever one or more \+1/\+1 counters` |
| `SPELLCAST` | type_line Instant/Sorcery (peso 0.3) | `whenever you cast (an instant\|a sorcery\|a noncreature\|your second)` |
| `ARTIFACTS` | type_line Artifact (peso 0.3), `create[^.]*(treasure\|clue\|food) token` | `whenever (an\|another) artifact`, `for each artifact you control`, `affinity for artifacts` |
| `ENCHANTMENTS` | type_line Enchantment (peso 0.3) | `whenever (an\|another) enchantment`, `constellation`, `for each enchantment you control` |
| `LANDFALL` | ruolo RAMP_LAND | `landfall`, `whenever a land enters` |
| `ATTACK` | creature con power ≥ 2 (peso 0.2) | `whenever[^.]* attacks`, `combat damage to a player` |
| `TYPAL:<type>` | creatura con sottotipo `<type>` | testo che nomina `<type>` (es. `other vampires you control`) |

`weight` default 1.0 salvo indicazione. `TYPAL:<type>`: generare dinamicamente per i sottotipi
nominati nel testo del commander e delle carte del mazzo (doc 04 §6).

## 5. Trigger di drain (per doc 04 §7)

`drain_trigger` (codice → frequenza attesa per giro, chiavi in config `[drain.trigger_rate]`):

| codice | pattern | rate default (eventi per giro di tavolo) |
|---|---|---|
| `ONESHOT` | nessun "whenever"/"at the beginning" (istantaneo/stregoneria o ETB) | 0 (contato a parte una volta) |
| `UPKEEP` | `at the beginning of (your\|each) (upkeep\|end step)` | 1.0 |
| `CREATURE_DIES` | `whenever (cardname or )?(a\|another) creature[^.]*dies` | 1.5 |
| `OWN_CREATURE_DIES` | `whenever (cardname or )?(a\|another) creature you control dies` | 0.8 |
| `LIFEGAIN` | `whenever you gain life` | eventi = numero atteso di fonti LIFEGAIN attive (doc 04 §7) |
| `CREATURE_ETB` | `whenever (a\|another) creature[^.]* enters` | 1.2 |
| `SPELLCAST` | `whenever (you\|a player\|an opponent) casts?` | 1.5 |
| `ATTACK` | `whenever[^.]* attacks` | 0.7 |
| `ACTIVATED` | abilità attivata con costo (es. `sacrifice a creature:`) | min(numero SAC_OUTLET fodder stimato, 2) |

Valori iniziali, tarabili.

## 6. Override manuali (config/overrides.toml)

```toml
[["Exquisite Blood"]]           # chiave = nome carta
roles = { DRAIN = 1.0 }
# Exquisite Blood non fa perdere vita da sola: è il pezzo che chiude il loop con Sanguine Bond/Vito
mechanics = { consume = ["LIFELOSS_OPP"], produce = ["LIFEGAIN"] }
```

Gli override sostituiscono completamente il ruolo/feature indicati.

## 7. Tema del mazzo (classify/theme.py)

Input: mazzo (oracle_id del main), `commander_slug`.

1. **Temi candidati**: chiavi di `edhrec_commander.tag_counts` con almeno
   `config.theme.min_decks = 50` mazzi, al massimo `config.edhrec.max_themes`.
2. **Profilo tema** `T`: insieme delle carte in `edhrec_theme_card` per quel tema, con peso
   `w(c,T) = inclusion(c,T) × (1 + max(0, synergy(c,T)))`.
3. **Punteggio tema del mazzo**:
   `S(T) = Σ_{c ∈ mazzo} w(c,T) / Σ_{c ∈ top_K(T)} w(c,T)` con `K = 60`
   (normalizza: 1.0 = il mazzo contiene le 60 carte più rappresentative del tema).
   **Correzione per popolarità** (2026-12-12): i temi di nicchia hanno profili piccoli e vincevano
   su quelli principali. Punteggio usato per la classifica:
   `S*(T) = S(T) × (decks(T) / max_T' decks(T'))^⟨theme.popularity_exp=0.3⟩`
   dove `decks(T)` è il conteggio in `tag_counts`. Mostrare sia `S` sia `S*`; primario/secondari si
   decidono su `S*`.
4. **Fallback offline senza dati tema**: profilo da meccaniche:
   `S(m) = Σ_{c ∈ mazzo} (produce_weight(c,m) + consume_weight(c,m)) / n_nonland`;
   i temi diventano le meccaniche con `S(m) ≥ 0.15`.
5. **Output**: lista ordinata `[(tema, S)]`; `primary_theme = argmax S`;
   `secondary_themes = temi con S ≥ 0.6 × S(primary)`.
6. **Appartenenza carta→tema**: `is_on_theme(c) = c ∈ profilo(primary) con inclusion ≥ 0.10`
   oppure la carta produce/consuma la meccanica principale associata al tema
   (mappa tema EDHREC → meccanica in config `[theme.to_mechanic]`, es.
   `"Lifegain" = "LIFEGAIN"`, `"Lifedrain" = "LIFELOSS_OPP"`, `"Aristocrats" = "CREATURE_DIES"`,
   `"Tokens" = "TOKENS"`, `"+1/+1 Counters" = "COUNTERS_P1"`, `"Reanimator" = "GRAVEYARD_FILL"`).
   L'utente può scegliere i temi con `mtgtool deck theme <deck> --set "<tema>"` (vedi §7.7).

7. **Temi scelti dall'utente** (S07). Tabella `deck_theme` (doc 02): uno o più temi in ordine, il
   primo è il principale. Senza righe tutto resta come sopra (tema automatico). Con righe
   `compute_theme(..., chosen=(A, B, …))` dà `source = "chosen"`, `primary = A`,
   `secondary = (B, …)` nell'ordine scelto (non più `S* ≥ 0.6 × S(primary)`); i punteggi `S`/`S*`
   si calcolano come prima. Una carta è «sul tema» se lo è per **almeno uno** dei temi scelti
   (profilo `edhrec_theme_card` con inclusion ≥ `theme.on_theme_min_inclusion`, oppure meccanica
   di `[theme.to_mechanic]`); `ThemeResult.mechanic` è quella del tema principale, `mechanics`
   quelle di tutti i temi scelti. Un tema scelto non è escluso dal filtro `min_decks` /
   `max_themes`. I temi oltre i primi `edhrec.max_themes` non hanno righe in `edhrec_theme_card`
   («da scaricare»): si scaricano a richiesta (`sync --edhrec SLUG --theme NOME`, dialogo «Temi del
   mazzo»). I temi di un mazzo li sceglie solo l'utente: nessuna funzione li imposta da sola.
