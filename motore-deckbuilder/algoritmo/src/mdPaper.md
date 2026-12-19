# Ottimizzazione combinatoria e modellazione semantica dei mazzi Magic: The Gathering Commander

**Vettori sparsi, economia delle risorse e identità strategica nella costruzione e nell’aggiornamento di mazzi offline**

Paper tecnico-matematico · Versione 1.2 · 19 dicembre 2026

[Indice delle fasi A0–A9](index.md) · Specifiche proposte per suggerimenti e valutazione delle modifiche.

Casi di studio: *Liesa, Shroud of Dusk*, *Ellivere of the Wild Court* e *Tegwyll, Duke of Splendor* · Dati Oracle del 17 dicembre 2026

> **Riferimento per lo sviluppo futuro di MTG.tool.** Il [§17.2](#motore-attuale) descrive i calcoli osservati nel programma. Gli algoritmi proposti nel resto del paper sono oggetto di valutazione e richiedono specifiche di sviluppo dedicate. Nessuna procedura autorizza a salvare o applicare automaticamente modifiche ai mazzi dell’utente.

## Abstract

Quale carta conviene aggiungere a un mazzo se si conoscono il comandante, alcune carte obbligatorie, la spesa massima e il tipo di partita desiderato? La risposta cambia a seconda che si voglia replicare una funzione, completare un’interazione o correggere uno squilibrio. Questo lavoro formalizza i tre problemi e propone un algoritmo per affrontarli con dati locali.

Su 12.488 carte compatibili con i colori di Liesa e prive di terra sulla faccia principale, il coseno dei tag diretti colloca *Bloodthirsty Conqueror* al primo posto per somiglianza con *Exquisite Blood*. La sua partner di combo *Sanguine Bond* è invece al 489º posto, a pari merito con altre 377 carte. In un secondo esperimento, rimuovendo *Exquisite Blood* dal mazzo, *Bloodthirsty Conqueror* scende dal 1º al 1.436º posto quando il riferimento passa dalla carta rimossa al centroide del mazzo residuo. Un modello esatto senza reinserimento mostra inoltre che aggiungere un terzo payoff a dieci produttori e due payoff accresce la probabilità di vederli entrambi oltre otto volte più dell’aggiunta di un undicesimo produttore.

Due ulteriori calcoli distinguono la disponibilità delle risorse dalla possibilità di usarle. Con una base di mana ipotetica per Liesa, la probabilità di vedere cinque fonti adatte nelle prime dodici carte è del 30,68%. Il prodotto delle tre probabilità marginali dà il 21,13%. Per valutare una sostituzione si propone di osservare separatamente accesso, pagamento, esecuzione e risultato. Le preferenze strategiche vincolano le modalità di vittoria da preservare. La pescata di supporto è valutata per le azioni che rende possibili.

Un confronto fra tre liste trova probabilità dal 27,60% al 97,04% di vedere almeno un istantaneo o una carta con lampo nelle prime dieci carte. La reale copertura difensiva richiede anche un bersaglio legale, il pagamento e la finestra corretta. Un controesempio a due minacce mostra come la scelta fra protezioni ridondanti e complementari possa invertirsi al cambiare del tavolo.

**Risultato centrale.** La somiglianza recupera alternative funzionali. Per scegliere una modifica occorre stimare il suo effetto sull’intero mazzo, compresi i vincoli e le risorse che le carte si contendono. Il metodo proposto combina ricerca vettoriale, relazioni dirette fra abilità, ottimizzazione intera e valutazione su scenari indipendenti. Le prove presentate riguardano il recupero delle carte e alcune proprietà probabilistiche. La superiorità del metodo completo in partita resta un’ipotesi verificabile.

**Parole chiave** — Commander, raccomandazione, ipergrafi, utilità marginale, programmazione intera, distribuzione ipergeometrica, Monte Carlo.

### Guida alla lettura

| Domanda | Sezioni |
|---|---|
| Che cosa significa «mazzo migliore»? | [1–2](#problema), [8–9](#utilita) |
| Che cosa perdiamo convertendo le carte in numeri? | [3–6](#semantica) |
| Come funzionano oggi i punteggi di MTG.tool? | [17.2](#motore-attuale) |
| Che cosa proteggono Equipaggiamenti e istantanei? | [3.7–3.8](#difesa), [12.6](#finestre) |
| Come si recuperano le candidate con i vettori? | [6.2](#vettori) |
| Come distinguere l’attesa dal blocco forzato? | [8.9–8.10](#continuita) |
| Quali prove giustificano un suggerimento? | [11.1–11.2](#raccomandazioni), [14.7–14.8](#tremazzi) |
| Come si pagano mana, vita e attivazioni? | [3.4–3.6](#risorse) |
| Si riesce a trovare e giocare la carta in tempo? | [7.5–7.8](#accesso) |
| Come preservare lo stile, anche senza combo? | [8.4–8.8](#stile), [9.5](#vincolioperativi) |
| Quanti produttori e payoff servono? | [7](#probabilita) |
| Come costruire o migliorare una lista? | [10–11](#algoritmo) |
| Quanto sono affidabili e costose le stime? | [12–13](#simulazione) |
| Quali risultati sono già verificati? | [14](#esperimenti) |
| Come falsificare, estendere e applicare il modello? | [15–18](#falsificazione) |
| Come replicare i calcoli? | [Appendici](#appendici) e [fonti](#fonti) |

Nel seguito, **proposizione** indica un enunciato dimostrato entro ipotesi dichiarate, **misura** un risultato calcolato sui dati indicati, **esempio** una costruzione illustrativa e **proposta** una scelta progettuale ancora da validare.

<a id="problema"></a>

## 1. Introduzione e problema di decisione

Un giocatore dispone di 10 € per due sostituzioni. Una carta molto popolare esaurisce il budget. Due alternative più economiche completano insieme un motore di pescata. La domanda utile è quanto spesso ciascuna lista riuscirà a eseguire il piano entro un turno prefissato e quali altre capacità perderà per riuscirci.

Il problema appartiene a tre filoni distinti. Hau, Plotkin e Tran [7] studiano la previsione delle prestazioni di mazzi da 60 carte. DeNichilo [8] esamina raccomandazioni collaborative per Commander. Qui si studia una decisione vincolata su liste complete. La co-occorrenza nelle liste pubblicate può orientare la ricerca, ma da sola non identifica l’effetto causale di una sostituzione.

### 1.1 Istanza

L’ingresso comprende un insieme legale di comandanti $K$, un multinsieme di carte obbligatorie $L$, un budget $B$ in centesimi di euro, un profilo di bracket $b$ e una versione dei dati. Per un aggiornamento si aggiungono la lista iniziale $D_0$ e il massimo numero di sostituzioni $k$. Si specificano gli eventuali piani da preservare, le vie di vittoria escluse e la libertà di modifica. Sono espliciti il profilo dei prezzi, le eventuali copie possedute, l’orizzonte di gioco $T$ e le ipotesi sugli avversari.

Con un comandante singolo il grimorio contiene 99 carte. Con più comandanti legalmente associabili la dimensione scende a $N=100-|K|$. Il comandante è separato dal campione casuale del grimorio. Le regole di costruzione, incluse le eccezioni testuali e l’identità di colore, provengono dalle regole del formato [1–2].

### 1.2 Risultato atteso

Restituire una lista ammissibile, il suo costo documentato, gli eventuali cambiamenti, le metriche con incertezza e le motivazioni. Se più piani plausibili comportano scambi rilevanti fra robustezza, costo e velocità, mostrare anche le alternative non dominate. Distinguere una contraddizione provata nei vincoli da una ricerca che ha esaurito il tempo.

La parola *ottimo* richiede sempre tre specificazioni: insieme di liste considerate, criterio di qualità e ipotesi sulle partite. Una soluzione può essere ottima per un modello approssimato e perdere contro un mazzo che quel modello valuta peggio.

## 2. Oggetti matematici e notazione

| Simbolo | Definizione | Unità o dominio |
|---|---|---|
| $\mathcal C,\ i$ | Catalogo e indice di una carta identificata da Oracle ID | Insieme finito |
| $x_i,\ D$ | Copie nel grimorio e relativa lista come multinsieme | Interi non negativi |
| $\mathcal F$ | Liste che soddisfano i vincoli verificabili | Sottoinsieme finito |
| $z_i,\ d$ | Vettore di tag diretti e numero di tag | $\{0,1\}^d$, intero |
| $P_i,\ R_i,\ F_i$ | Produzioni, reazioni e ruoli della carta | Vettori sparsi |
| $g,\ s,\ \omega$ | Piano strategico, scenario e realizzazione casuale | Indici o esiti |
| $t,\ T$ | Turno e orizzonte della prova | Turni del giocatore |
| $U_g,\ \widetilde U_g,\ \widehat U_g$ | Utilità attesa, approssimazione per il solutore e stima campionaria | Punteggi distinti |
| $\mathbf r_\tau$ | Risorse osservate nella finestra di decisione | Quantità nelle unità naturali di ogni risorsa |
| $s(D),s^*$ | Profilo strategico osservato e profilo desiderato | Indicatori normalizzati, distinti dall’indice di scenario $s$ |
| $e,\ r,\ n$ | Copie produttrici, copie payoff e carte viste | Interi da 0 a $N$ |

Una *copia* occupa uno slot. Un *tipo di carta* nel catalogo riunisce le ristampe dello stesso Oracle ID. Una *stampa* può avere costi diversi dalle altre. Per il limite sulle copie si applica la regola sul nome prevista dal formato, comprese le eccezioni. Un’identità Oracle non sostituisce tutte le regole sui nomi.

Per $D$ finito e una funzione reale ben definita, il problema è

$$
D_g^*\in\operatorname*{arg\,max}_{D\in\mathcal F} U_g(D).
\tag{1}
$$

Se $\mathcal F$ è non vuoto, esiste almeno un massimo perché l’insieme dei valori è finito. Possono esistere più massimi. L’esistenza non fornisce un algoritmo efficiente. Per esempio, anche sei carte distinte da collocare in due posti generano $\binom{6}{2}=15$ coppie prima dei vincoli.

<a id="semantica"></a>

## 3. Semantica delle carte e stato di gioco

### 3.1 L’abilità come unità minima di analisi

Una carta è un insieme di facce, modi e abilità collegate. Si rappresenta un’abilità $a$ mediante

$$
a=(\tau,E,G,C,H,A,M).
\tag{2}
$$

| Campo | Domanda a cui risponde | Esempi |
|---|---|---|
| $\tau$ | Che tipo di abilità o effetto è? | Attivata, innescata, statica, sostituzione |
| $E$ | Quale evento o azione la rende pertinente? | Una creatura muore, una magia viene lanciata |
| $G$ | In quali condizioni è applicabile? | Solo tue creature, altra creatura, prima volta nel turno |
| $C$ | Quali risorse servono e quando? | Mana colorato, tap, scarto, pagamento alla risoluzione |
| $H$ | Chi sceglie e quali bersagli o oggetti sono validi? | Un giocatore bersaglio, ogni avversario, la fonte stessa |
| $A$ | Quali azioni ordinate o simultanee produce? | Perdita di vita, guadagno, pesca, creazione di pedine |
| $M$ | Quali vincoli modificano l’esecuzione? | Zona, durata, facoltatività, modi esclusivi, limiti |

Lo stato $X_t$ contiene almeno zone, permanenti, risorse, controllori, effetti continui, fase, priorità se modellata e memoria degli eventi rilevanti. L’indice $t$ può essere raffinato in passi interni al turno. Un evento registra soggetto, sorgente, controllore, quantità, tempo e identificatore dell’evento originario. Quest’ultimo evita di contare una sola azione più volte quando possiede diversi tag.

Un costo di attivazione, una condizione di innesco e una scelta alla risoluzione hanno tempi differenti. In *Dawn of Hope* il guadagno di vita offre la possibilità di pagare due mana per pescare. Un giocatore con dieci inneschi e due mana liberi, senza altre fonti, può pagare una volta. Contare dieci pescate sarebbe un errore contabile.

### 3.2 Il drain come composizione di azioni

*Blood Artist* osserva la morte propria o di un’altra creatura, anche avversaria. Fa perdere una vita a un giocatore bersaglio e guadagnare una vita al controllore dell’abilità. *Zulaport Cutthroat* osserva le creature del proprio controllore, inclusa sé stessa, e fa perdere una vita a ogni avversario. Il controllore guadagna una sola vita per innesco [3].

Siano $m$ le morti proprie, $o$ le altre morti e $h$ gli avversari. Assumiamo che tutte le morti siano osservate, le abilità si risolvano, i bersagli di *Blood Artist* siano avversari validi e nessun giocatore esca dalla partita durante il conteggio.

| Sorgente | Vite avversarie perse in totale | Vita guadagnata | Eventi di guadagno |
|---|---:|---:|---:|
| Blood Artist | $m+o$ | $m+o$ | $m+o$ |
| Zulaport Cutthroat | $hm$ | $m$ | $m$ |

Per $h=3$ e cinque morti proprie, i rispettivi totali avversari sono 5 e 15. Con una morte propria e nove avversarie diventano 10 e 3. *Zulaport* supera *Blood Artist* su questa metrica esattamente quando $(h-1)m>o$. Se occorre invece eliminare un particolare giocatore, conta anche come le perdite sono distribuite.

### 3.3 Eventi, intensità e implicazioni

*Lifelink* modifica le conseguenze del danno inflitto dalla fonte, anche fuori dal combattimento [1]. Dichiarare un attaccante non garantisce danno. Infliggere danno e far perdere vita sono concetti diversi. Una perdita di vita diretta non costituisce di per sé danno. *Liesa, Shroud of Dusk* fa perdere due vite al giocatore che lancia una magia, incluso il suo controllore. Il guadagno dovuto a lifelink richiede che Liesa infligga danno.

Siano $q_j>0$ le quantità di vita effettivamente guadagnate nei singoli eventi. Il volume è $\sum_j q_j$, la frequenza è il numero di eventi. Un guadagno di 20 produce un evento, dieci guadagni da 1 ne producono dieci. Senza interferenze, *Sanguine Bond* sfrutta il volume e *Ajani’s Pridemate* il numero di eventi. Un singolo asse numerico perde questa distinzione.

**Proposizione 1 — Perdita di informazione nei tag separati.** Consideriamo due carte ipotetiche. La prima associa ingresso a guadagno e morte a pesca. La seconda associa ingresso a pesca e morte a guadagno. I conteggi separati delle azioni e degli eventi sono identici. Se si verifica solo un ingresso, le uscite divergono. Qualunque funzione dei soli conteggi riceve lo stesso input nei due casi e restituisce lo stesso risultato. Non può essere corretta in entrambi. Occorre conservare almeno l’associazione fra evento e azione. $\square$

<a id="risorse"></a>

### 3.4 Economia delle risorse e costo effettivo

**Unità di osservazione.** Una decisione si prende in una finestra di gioco, anche nel turno di un avversario. Lo stato $X_\tau$ immediatamente prima della decisione $\tau$ comprende la mano e le altre zone accessibili, gli oggetti disponibili, i loro vincoli, il mana già prodotto, i punti vita, le regole attive e la storia necessaria. Qui $\tau$ è l’indice temporale della decisione, distinto dal tipo di abilità nella (2). Proiettiamo lo stato in un vettore contabile $\mathbf r_\tau$ con unità dichiarate per ciascuna coordinata.

| Risorsa | Che cosa si misura | Quale informazione deve restare nello stato |
|---|---|---|
| Mana | Unità in riserva per tipo $W,U,B,R,G,C$ | Scadenza, restrizioni di spesa, provenienza |
| Fonti | Permanenti e altre opzioni di produzione utilizzabili | Colori alternativi, tap, quantità, limiti e costo per produrre |
| Vita | Punti attuali, pagamenti, perdite e guadagni | Ordine degli eventi, possibilità di pagare o guadagnare, rischio di eliminazione |
| Carte | Carte in mano e opzioni giocabili dalle altre zone | Identità, finestra di utilizzo, bersagli, permessi e costi |
| Campo | Creature, artefatti, pedine e segnalini utilizzabili | Oggetti condivisi, stato, controllo, condizioni di sacrificio |
| Tempo | Turni e finestre fino all’obiettivo | Terre ancora giocabili, attese, priorità e azioni degli avversari |

Una pedina creatura artefatto è un singolo oggetto, anche se soddisfa tre descrizioni. Se viene sacrificata, tutte e tre le disponibilità cambiano. Analogamente, una terra che può produrre bianco oppure nero non fornisce automaticamente entrambi. Il vettore consente confronti rapidi fra stati. La verifica di una sequenza usa gli oggetti sottostanti.

Per una transizione, il bilancio di una risorsa additiva è

$$
\mathbf r_{\tau+1}=\mathbf r_\tau-\mathbf c_\tau+\mathbf p_\tau+\boldsymbol\eta_\tau .
\tag{2a}
$$

Qui $\mathbf c_\tau$ registra i consumi, $\mathbf p_\tau$ le produzioni effettive e $\boldsymbol\eta_\tau$ le altre variazioni, come la scadenza del mana o gli interventi avversari. Ogni movimento si registra una sola volta. Le azioni e le loro conseguenze sono transizioni distinte. Un guadagno futuro non finanzia un pagamento precedente. Per esempio, un artefatto da un mana che può produrne due dopo la risoluzione richiede prima una fonte utilizzabile e una finestra in cui attivarlo.

### 3.5 Pagare una magia con risorse compatibili

Per ciascuna azione $a$ si generano modalità legali di pagamento $m\in\mathcal M(a,X_\tau)$, applicando le regole su costi alternativi, costi aggiuntivi, aumenti e riduzioni [1]. Una modalità fissa i requisiti residui. Oltre al costo di lancio, una sequenza può richiedere attivazioni, pagamenti alla risoluzione e risorse da conservare per una risposta.

- **Mana generico.** Un requisito come `{2}` accetta due unità di qualsiasi tipo spendibili per quella magia.
- **Mana specifico.** Un requisito `{C}` richiede mana incolore. I simboli colorati impongono il tipo corrispondente. Una fonte esclusivamente bianca non paga `{C}` [11].
- **Alternative.** Per un simbolo ibrido si sceglie una delle opzioni legali. Per `{B/P}` si può pagare un mana nero oppure due vite, quando consentito. Se si sceglie la vita, quel simbolo non richiede una frazione di mana.
- **Vincoli ulteriori.** La provenienza del mana, la possibilità di attivare una fonte, le restrizioni di zona e gli oggetti da sacrificare si verificano nella finestra reale di pagamento. Le riduzioni si applicano ai costi ammessi dal loro testo.

**Problema di assegnazione.** Fissate una modalità di costo e una combinazione legale di attivazioni, sia $I$ l’insieme delle singole unità di mana ottenibili insieme e $J$ l’insieme dei requisiti unitari del costo. Creare un arco $(i,j)$ solo quando l’unità $i$ può pagare il requisito $j$. Per ogni arco si introduce $u_{ij}\in\{0,1\}$, con somme sui soli archi esistenti.

$$
\sum_{j}u_{ij}\le 1\quad(i\in I),\qquad
\sum_{i}u_{ij}=1\quad(j\in J).
\tag{2b}
$$

La prima condizione impedisce il doppio impiego. La seconda impone il pagamento completo. Per fonti da una sola unità con scelta indipendente del colore basta un nodo per fonte e archi verso i requisiti ammessi. Per fonti con uscite legate, per esempio due mana dello stesso colore a scelta, bisogna fissare prima il modo di produzione. Se un’attivazione richiede mana, costruire le combinazioni in ordine legale detraendo quanto si è già speso. Non è lecito usare una fonte per finanziare la propria attivazione prima che abbia prodotto.

**Controesempio.** Una fonte bianca o nera e una fonte solo incolore costituiscono due fonti e coprono nominalmente entrambi i colori. Non possono pagare `{W}{B}`. La prima unità è l’unica adiacente ai due requisiti. Possono invece pagare `{1}{B}`. Il modello aggregato per colore non distingue necessariamente i casi.

**Scelte economicamente diverse.** *Dismember* ha costo `{1}{B/P}{B/P}` [3]. Senza modificatori, le opzioni sono tre mana di cui due neri, due mana di cui uno nero più due vite, oppure un mana più quattro vite. Per *Toxic Deluge* il pagamento di $X$ vite è un costo aggiuntivo al mana. Un singolo tasso di conversione vita/mana descriverebbe male entrambe le carte. Una modalità legalmente pagabile può lasciare il giocatore a zero vite e portare alla sconfitta prima della risoluzione. La valutazione strategica deve distinguere pagamento legale e sopravvivenza.

### 3.6 Il caso Liesa, Shroud of Dusk

Per Liesa la tassa di comando è sostituita obbligatoriamente da un pagamento di vita. Il costo base resta `{2}{W}{W}{B}`. La sostituzione riguarda solo la tassa per i precedenti lanci dalla zona di comando [10].

| Lancio dalla zona di comando | Mana richiesto senza altri modificatori | Vita pagata per quel lancio | Vita cumulata per la tassa |
|---|---|---:|---:|
| Primo | `{2}{W}{W}{B}` | 0 | 0 |
| Secondo | `{2}{W}{W}{B}` | 2 | 2 |
| Terzo | `{2}{W}{W}{B}` | 4 | 6 |
| Quarto | `{2}{W}{W}{B}` | 6 | 12 |

Al lancio numero $j$ si pagano $2(j-1)$ vite per la tassa. Fino al lancio $j$ la somma è $2\sum_{h=0}^{j-1}h=j(j-1)$. Un lancio neutralizzato conta comunque fra i lanci effettuati. Una rianimazione che rimette Liesa sul campo non costituisce un lancio dalla zona di comando.

Una volta sul campo, Liesa fa perdere due vite a chiunque lanci una magia. Questa perdita è un effetto innescato, separato dal costo. Di norma si risolve prima della magia che l’ha provocata [10]. Liesa non è ancora sul campo quando si lancia sé stessa dalla zona di comando. Non si aggiungono quindi due vite alla prima riga della tabella per effetto della stessa copia.

**Esempio temporale.** Con Liesa già attiva, *Night’s Whisper* costa `{1}{B}`, provoca la perdita di due vite per Liesa e, se si risolve, fa pescare due carte e perdere altre due vite. Il bilancio dalla mano è $-1+2=+1$ carta. A due vite, in assenza di protezioni o altre interferenze, l’innesco di Liesa elimina il giocatore prima che peschi. Stimare il beneficio come «due carte per due mana» perde sia il rischio sia il costo della carta consumata.

**Esempio su un giro di tavolo.** Il controllore di Liesa lancia due magie e i tre avversari ne lanciano rispettivamente tre, due e quattro. Le perdite per gli inneschi di Liesa sono quattro per il controllore e $2(3+2+4)=18$ complessive per gli avversari. Se Liesa infligge cinque danni a una creatura e guadagna cinque vite con lifelink, il saldo del controllore per questi soli eventi è $+1$. Con *Exquisite Blood* già operativo per tutti i nove lanci avversari, il saldo sale a $+19$. Se quei cinque danni fossero inflitti a un avversario e comportassero cinque vite perse, *Exquisite Blood* aggiungerebbe altre cinque vite. Separare i destinatari evita di attribuire lo stesso risultato a stati diversi.

<a id="difesa"></a>

### 3.7 Bersagli, protezioni e vulnerabilità

**Domanda operativa.** Una carta difensiva è utile se cambia l’esito di una minaccia rilevante nella finestra in cui può essere usata. Bisogna identificare separatamente il permanente da preservare, chi controlla l’effetto, chi o che cosa viene bersagliato e quale cambiamento l’effetto impone. Una creatura colpita da un effetto può non esserne il bersaglio.

Scomporre ogni modo di una minaccia in quattro informazioni.

| Informazione | Valori da distinguere | Errore evitato |
|---|---|---|
| Oggetto e zona | Magia in pila, permanente, giocatore, carta in un cimitero | Attribuire al comandante ancora in pila una protezione ottenuta sul campo |
| Individuazione | Bersaglio, insieme definito, scelta in risoluzione, effetto su un giocatore | Confondere «giocatore bersaglio sacrifica» con «distruggi la creatura bersaglio» |
| Esito | Distruzione, danno, esilio, ritorno in mano, sacrificio, perdita di controllo o abilità, riduzione di costituzione | Trattare indistruttibile come difesa da qualsiasi rimozione |
| Tempo e controllo | Chi controlla la magia o abilità, quando si sceglie, quando si risolve, durata | Applicare anti-malocchio alle proprie magie o una difesa quando è già scaduta |

Le regole 115, 303.4a e 702.6a [12] richiedono di interpretare anche i bersagli impliciti nelle regole delle abilità. Una magia Aura bersaglia. Un’Aura messa direttamente sul campo da un effetto può invece essere assegnata senza bersagliare, se l’effetto e le restrizioni lo permettono. La parola *each* individua spesso un insieme, ma una stessa istruzione può contenere anche un bersaglio diverso. «Infliggi danno a ogni creatura controllata dal giocatore bersaglio» bersaglia il giocatore, non le creature. Il parser deve collegare ogni selettore alla sua clausola.

**Matrice locale.** Si suppone che la difesa sia già efficace prima dell’evento, che la creatura rimanga altrimenti idonea e che non vi siano eccezioni che annullino la difesa. «Sì» indica che questa difesa evita l’esito indicato per quella creatura in quel caso. L’ultima colonna assume che la creatura sia già fuori fase e vi resti per tutto l’effetto.

| Minaccia | Anti-malocchio (*hexproof*) | Velo (*shroud*) | Indistruttibile | Fuori fase |
|---|---|---|---|---|
| Distruzione mirata da un avversario | Sì | Sì | Sì | Sì |
| Esilio, rimbalzo o furto mirato da un avversario | Sì | Sì | No | Sì |
| Distruzione di tutte le creature | No | No | Sì | Sì |
| Esilio di tutte le creature | No | No | No | Sì |
| Sacrificio imposto al controllore senza bersagliare la creatura | No | No | No | Sì |
| Costituzione ridotta a zero da un effetto globale | No | No | No | Sì |
| Danno letale globale ordinario | No | No | Sì | Sì |
| Una propria magia benefica deve bersagliare la creatura | Consentito | Impedito | Consentito | Impedito |

La riga finale misura un costo collaterale. Un effetto di sacrificio può comunque richiedere un’altra creatura. La protezione da una qualità, come la protezione dal rosso, segue regole proprie su danno, assegnazioni, blocchi e bersagli. Va modellata separatamente da anti-malocchio, velo e indistruttibile. Una difesa che fa tornare una creatura dopo la morte è recupero, con cambio di oggetto e possibili nuovi inneschi. Non equivale alla permanenza ininterrotta del medesimo oggetto.

### 3.8 Pila, priorità e istantanei

La possibilità di rispondere è una proprietà dell’azione nello stato corrente. Il tipo Instant è un indizio. Lampo, permessi condizionati, abilità attivate, restrizioni e pagamenti alternativi possono ampliare o restringere le azioni disponibili. Un’abilità innescata non è un’azione che il giocatore può attivare a volontà. Un effetto statico già presente può impedire il bersaglio prima che serva una risposta.

Per una simulazione ridotta ma verificabile valgono i seguenti passaggi [12, regole 117, 601–603, 608 e 704].

1. Verificare finestra, priorità, permessi e restrizioni. Scegliere modo, bersagli e costi secondo le regole applicabili. Non proporre una magia se mancano bersagli obbligatori legali.
2. Completare il lancio o l’attivazione, compreso il pagamento. Una volta pagato un sacrificio come costo, una risposta successiva non salva l’oggetto sacrificato. Distinguere le abilità di mana che non usano la pila.
3. Prima che un giocatore riceva priorità, elaborare le azioni generate dallo stato e mettere in pila gli inneschi dovuti nell’ordine previsto. Ripetere quanto richiesto. Dopo un lancio ordinario il giocatore che aveva priorità la riottiene. Dopo una risoluzione la riceve di norma il giocatore attivo.
4. Quando tutti passano di seguito, risolvere soltanto l’elemento in cima se la pila non è vuota. Ricontrollare i bersagli. Se erano richiesti e tutti sono divenuti illegali, la magia o abilità non si risolve. Se ne resta uno legale, applicare le istruzioni pertinenti secondo le regole della carta.
5. Riaprire le finestre richieste. Se tutti passano con pila vuota, avanzare nella fase o sottofase. Nessuna risposta ordinaria può inserirsi nel mezzo di una risoluzione. Se manca la semantica necessaria a stabilire l’esito, registrare il caso indeterminato.

**Traccia di controllo.** *Lightning Greaves* costa due mana ed equipaggia a zero. *Swiftfoot Boots* costa due ed equipaggia a uno. Entrambi conferiscono rapidità. Il primo dà velo, il secondo anti-malocchio [3]. Supponiamo che l’Equipaggiamento sia già sul campo, che Liesa si sia appena risolta nel turno del suo controllore e che non ci siano altri inneschi in attesa.

| Passo | Stato della pila, dal basso verso l’alto | Conseguenza |
|---|---|---|
| Si attiva Equip su Liesa | Equip | Il costo è pagato. Liesa non è ancora equipaggiata. |
| Un avversario lancia *Swords to Plowshares* su Liesa | Equip, Swords, innesco di Liesa | Il bersaglio è legale. Equip è un’abilità, Swords è una magia. |
| Tutti passano per ogni risoluzione, senza altre risposte | Prima si risolve l’innesco, poi Swords | L’avversario perde due vite. Si assume che resti in partita. Liesa viene esiliata e il controllore guadagna vita secondo la forza della creatura. |
| Resta Equip | Equip | Il suo unico bersaglio è illegale. L’abilità non si risolve. |

Se Equip si risolve prima del tentativo di lancio avversario, la stessa rimozione non può normalmente scegliere Liesa. Equip a costo zero non rende l’abilità istantanea. Di norma si attiva nella propria fase principale con priorità e pila vuota. Un’ulteriore difesa lanciata dal controllore di Liesa produce a sua volta un innesco di perdita di vita. Il controllore deve sopravvivere prima che la difesa si risolva.

**Effetti sul piano.** La rapidità consente a *Krenko, Mob Boss* di attivare subito la sua abilità di tap, se disponibile. Per Liesa può anticipare un attacco con lifelink. Nel mazzo di *Ellivere of the Wild Court*, il velo su una propria creatura impedisce di sceglierla come bersaglio dell’innesco che le assegnerebbe un Ruolo. L’anti-malocchio lascia valida quella scelta. Le Aure e gli Equipaggiamenti già assegnati non si staccano per il solo fatto che la creatura ottenga velo.

## 4. Rappresentazione vettoriale

Il vettore binario $z_i$ indica i tag presenti. Una seconda vista quantitativa conserva, per ogni abilità, tre componenti distinte.

| Vista | Valore elementare | Uso |
|---|---|---|
| $P_i$ | Quantità o numero di eventi generati per esecuzione | Ricerca delle fonti |
| $R_i$ | Eventi accettati e condizioni necessarie | Ricerca dei beneficiari |
| $F_i$ | Capacità funzionali e loro disponibilità | Sostituzione e copertura |

Un valore come 0,6 deve avere un’interpretazione verificabile, per esempio la probabilità stimata di pagare un costo dato un innesco entro un certo turno. La fiducia nella classificazione è un campo separato. Un’abilità non riconosciuta ha valore sconosciuto. La convenzione numerica zero usata nel recupero testuale non prova che l’effetto sia assente.

Se $N_a(T)$ è il numero di esecuzioni dell’abilità $a$ entro $T$ e $q_{aj}$ la quantità osservata alla sua $j$-esima esecuzione, il rendimento atteso è

$$
Y_a(T)=\mathbb E\!\left[\sum_{j=1}^{N_a(T)}q_{aj}\right].
\tag{3}
$$

Con tre attivazioni certe da due vite il rendimento è sei vite. Quando le quantità dipendono dallo sviluppo del tavolo, moltiplicare due medie separate richiede ipotesi ulteriori. Va stimata direttamente la somma per partita. Le carte con più modi alternativi condividono la stessa risorsa fisica.

Per confrontare metriche eterogenee si possono usare soglie esplicite. Un esempio è $f(y)=\min(1,y/q)$ per quantità non negativa e obiettivo $q>0$. Con obiettivo quattro fonti utilizzabili, due valgono 0,5 e sei valgono 1. La soglia è una scelta di progetto. Per ruoli con eccesso dannoso occorre misurare anche il costo degli slot occupati.

## 5. Similarità e sostituzione funzionale

Per vettori non nulli il coseno è

$$
c(v,w)=\frac{v^\top w}{\lVert v\rVert_2\lVert w\rVert_2}.
\tag{4}
$$

Con tag binari il numeratore conta l’intersezione e il denominatore è la radice del prodotto delle cardinalità. Per vettori non negativi il risultato è compreso fra 0 e 1 per Cauchy–Schwarz. Un vettore nullo non ha direzione. Gli esperimenti gli attribuiscono punteggio zero e conservano un indicatore di dati mancanti.

**Esempio.** Sui cinque assi guadagno, perdita avversaria, attacco, ingresso e costo, i vettori illustrativi $(0{,}6,0{,}9,0,0{,}8,0{,}3)$ e $(0{,}8,0,0{,}9,0{,}1,0{,}5)$ danno $0{,}71/\sqrt{1{,}90\cdot1{,}71}=0{,}3939$. Aumentare il peso del costo può premiare due carte entrambe costose. Inoltre $c(v,2v)=1$. Intensità e direzione richiedono misure distinte. Una distanza come $\lVert v-w\rVert_2$ distingue le intensità, ma cambia se si cambia unità a una coordinata.

Siano $u$ la carta uscente, $i$ la candidata e $D^-$ il riferimento dopo la rimozione. Il modello di base usa

$$
R(i,u)=c(z_i,z_u),\quad A(i,D^-)=c\!\left(z_i,\sum_{j\in D^-}z_j\right),\quad
S_w=(1-w)R+wA,\quad 0\le w\le1 .
\tag{5}
$$

Qui $R(i,u)$ è *RoleMatch* sperimentale, distinto dal vettore di reazione $R_i$. Il termine $A$ è il *PlanFit* basato sul centroide. Dividere la somma per il numero di carte non modifica il coseno. Per il recupero si possono aggiungere popolarità contestuale e convenienza economica con pesi dichiarati. Una somma convessa di termini in $[0,1]$ resta nello stesso intervallo. Sottrarre una penalità arbitraria può renderla negativa. Il risultato non è una probabilità calibrata.

**Proposizione 2 — Preferenza per la maggioranza.** Con due ruoli ortogonali unitari e conteggi $a>b>0$, il centroide è proporzionale a $(a,b)$. Le alternative pure ricevono $a/\sqrt{a^2+b^2}$ e $b/\sqrt{a^2+b^2}$. La prima vince sempre. Se la seconda è il collo di bottiglia, la preferenza può essere opposta alla variazione della prestazione. Per $a=10,b=2$ i punteggi sono 0,981 e 0,196. Il §7 calcola il corrispondente beneficio probabilistico. $\square$

## 6. Interazioni dirette, catene e ipergrafi

Una relazione di produzione è orientata. Una carta che crea pedine può alimentare un’abilità che osserva ingressi di creature. La relazione inversa richiede una verifica propria.

$$
s_{i\to j}(X)=P_i(X)^\top W(X)R_j(X).
\tag{6}
$$

La matrice $W$ collega tipi di evento prodotti a tipi accettati. In una versione binaria vale uno se soggetto, controllo, tipo e vincoli sono compatibili. Per evitare duplicazioni si confrontano eventi canonici con predicati sulle abilità. Una pedina creatura che entra è un solo ingresso anche se soddisfa più descrizioni dello stesso predicato. La forma bilineare è un’approssimazione locale. Le condizioni congiunte e le risorse condivise richiedono lo stato.

```mermaid
flowchart TD
  A["Raise the Alarm"] -->|"due ingressi"| B["Soul Warden"]
  B -->|"due inneschi distinti"| C["Guadagno di vita"]
  C --> D["Sanguine Bond"]
  D --> E["Un avversario perde vita"]
  E --> F["Exquisite Blood"]
  F --> C
  C --> G["Dawn of Hope"]
  G -->|"due mana per ogni pagamento"| H["Pesca"]
```

Il diagramma rappresenta dipendenze potenziali. Supponendo che *Soul Warden* sia già in campo e senza altri effetti, *Raise the Alarm* produce due ingressi e due guadagni da uno. Se è presente solo *Dawn of Hope* come beneficiaria e sono disponibili due mana, la ricompensa massima immediata è una carta.

**Proposizione 3 — Somiglianza e interazione sono indipendenti in senso logico.** Due abilità identiche che reagiscono a un guadagno creando segnalini, senza generare guadagno, hanno coseno uno e non si innescano a vicenda. Viceversa una sorgente di pedine e un effetto statico che potenzia le pedine possono avere tag disgiunti pur aumentando insieme la forza in campo. *Raise the Alarm* e *Intangible Virtue* passano da due pedine 1/1 a due 2/2 con cautela. Il loro coseno misurato è zero. I due controesempi confutano entrambe le implicazioni. $\square$

### 6.1 Perché un ciclo non basta

Un ciclo che consuma un mana a ogni iterazione e non lo rigenera esegue al massimo $m$ iterazioni con $m$ mana disponibili e nessun’altra fonte. Per dichiarare una sequenza ripetibile occorre verificare stato iniziale raggiungibile, evento di avvio, scelte, bersagli, costi, eventuali limiti e condizione finale. *Exquisite Blood* e *Sanguine Bond* possono alimentarsi dopo il primo evento valido [5]. Una partita reale può terminare, un bersaglio può sparire o un avversario può intervenire.

Un iperarco $(Q,G)\to A$ richiede simultaneamente tutte le carte di $Q$ nelle zone specificate e il predicato $G$. La presenza del gruppo, la disponibilità delle risorse e l’esecuzione riuscita sono tre esiti distinti. Una catena bloccata o non riconosciuta dal simulatore si registra come indeterminata. Un limite di iterazioni serve alla terminazione del calcolo e da solo non certifica la vittoria.

<a id="vettori"></a>

### 6.2 Dalla scheda di una carta alla graduatoria delle candidate

I vettori servono a formulare richieste diverse sullo stesso catalogo. Non si comprime la carta in un unico punteggio permanente. Per ciascuna abilità conservare identificativo dell’azione, modo, condizioni e rinvio al testo. Dagli stessi dati si derivano viste sparse indicizzate per ruolo, evento, bersaglio, risorsa e momento di gioco. Le dimensioni assenti per mancata interpretazione restano distinguibili da quelle sicuramente nulle.

| Vista | Esempio di coordinata | Confronto appropriato |
|---|---|---|
| Funzione $F$ | Rimozione mirata, protezione singola, generazione di pedine | Somiglianza con il ruolo da conservare |
| Produzione $P$ e reazione $R$ | Evento di guadagno, reazione alla perdita di vita avversaria | Compatibilità nelle due direzioni, formula (6) |
| Difesa $B$ | Neutralizza esilio mirato, distruzione globale o altra minaccia | Copertura di ciò che mette a rischio i permanenti del piano |
| Costo e tempo | Mana per lancio, equipaggiamento e attivazioni, vite, finestre disponibili | Fattibilità congiunta nelle traiettorie del §12 |
| Identità $s$ | Quota di pressione passiva, combattimento o ricorrenza | Distanza del mazzo completo dalle preferenze del §8.6 |

**Esempio minimo.** Con assi ordinati «rapida dopo assegnazione, impedisce esilio mirato avversario, impedisce distruzione globale, accetta una propria Aura bersagliante», sotto le ipotesi del §3.7 si ottengono per la creatura equipaggiata

$$
b_{\rm Boots}=(1,1,0,1),\qquad b_{\rm Greaves}=(1,1,0,0).
\tag{6a}
$$

Qui «rapida» indica rapidità della creatura. Il costo di Equip rimane un dato separato. Per la richiesta «proteggere dal bersaglio avversario» le carte sono equivalenti quando già operative. Con un’Aura propria da lanciare, Boots mantiene un’opzione aggiuntiva. Se il comandante consuma tutto il mana disponibile e l’Equipaggiamento è già sul campo, Greaves ha una linea immediata che Boots potrebbe non avere. Entrambe restano vulnerabili alla risposta descritta nel §3.8.

**Recupero per deficit.** Sul residuo $D^-$ sia $q_j$ una copertura desiderata per il ruolo $j$, $y_j$ la copertura già presente e $f_{ij}\ge0$ l’apporto stimato della candidata. Il guadagno saturato utilizzabile nella ricerca preliminare è

$$
G_i(D^-)=\sum_j \lambda_j\min\{f_{ij},\max(0,q_j-y_j)\},\qquad \lambda_j\ge0 .
\tag{6b}
$$

Con coperture desiderate $(3,2)$, disponibili $(4,1)$ e pesi unitari, una carta che aggiunge $(1,0)$ ottiene zero e una che aggiunge $(0,1)$ ottiene uno. La prima potrebbe ancora essere migliore per qualità, costo o interazioni. Perciò si uniscono, deduplicando, le graduatorie di somiglianza, copertura mancante, produzione, reazione, convenienza e componenti di gruppi. Mantenere anche le candidate che risolvono una necessità rara. Misurare quante soluzioni valide sfuggono al filtro prima di ridurre il numero di candidate.

Per i profili EDHREC usare i tag di mazzo come ipotesi di piano, per esempio *Control*, *Lifegain* o *Voltron* [13]. I tag Oracle di Scryfall descrivono funzioni osservate sulla singola carta [4]. Il tipo di carta, il suo testo e le regole determinano le possibilità legali [1,3]. Una lista etichettata *Control* non conferisce lampo alle sue stregonerie. Una carta molto inclusa in un archetipo non riceve per questo un vantaggio simulato. Un archivio locale datato permette di fare a meno della rete durante il calcolo.

<a id="probabilita"></a>

## 7. Probabilità di vedere una strategia

### 7.1 Campionamento senza reinserimento

Scegliamo $n$ carte uniformemente da un grimorio di $N$ carte, senza mulligan, tutor, pescata selettiva o vincoli di lancio. Se $q$ carte appartengono a una categoria, la probabilità di non vederne alcuna è

$$
Q_N(q,n)=\frac{\binom{N-q}{n}}{\binom{N}{n}} .
\tag{7}
$$

Si pone $\binom{a}{b}=0$ per interi non negativi con $b>a$. Il numeratore conta i campioni che evitano la categoria. Per $N=99$, $n=12$, $q=12$, la probabilità di almeno un successo è $1-Q_{99}(12,12)=80{,}8122\%$. Le dodici carte sono un campione definito, senza attribuzione automatica a un turno.

Per due gruppi disgiunti, $e$ produttori e $r$ payoff, abbreviamo $Q(q)=Q_N(q,n)$. Per inclusione ed esclusione,

$$
p(e,r)=1-Q(e)-Q(r)+Q(e+r).
\tag{8}
$$

**Dimostrazione.** Il fallimento è l’unione degli eventi «nessun produttore» e «nessun payoff». Il campione che evita entrambi è contato due volte e va sottratto una volta dalla probabilità di fallimento. Prendendo il complemento si ottiene (8). $\square$

| Produttori $e$ | Payoff $r$ | Probabilità con $N=99$, $n=12$ |
|---:|---:|---:|
| 12 | 0 | 0,00% |
| 11 | 1 | 9,09% |
| 10 | 2 | 16,39% |
| 9 | 3 | 21,98% |
| 8 | 4 | 25,93% |
| 7 | 5 | 28,28% |
| 6 | 6 | **29,06%** |

La tabella è simmetrica scambiando i gruppi. Per una coppia specifica, $e=r=1$, la stessa probabilità è $n(n-1)/(N(N-1))=12\cdot11/(99\cdot98)=1{,}3605\%$. Vedere i due pezzi non implica poterli giocare.

### 7.2 Teorema di bilanciamento

**Proposizione 4.** Per gruppi disgiunti, somma $e+r$ fissata, $2\le n\le N$ e successo definito da almeno una carta di ogni gruppo, esiste un massimo con $|e-r|\le1$.

**Dimostrazione.** Supponiamo $e\ge r+2$. Trasferiamo uno slot dal gruppo grande al piccolo. Per l’identità di Pascal,

$$
p(e-1,r+1)-p(e,r)=
\frac{\binom{N-r-1}{n-1}-\binom{N-e}{n-1}}{\binom{N}{n}}\ge0 .
\tag{9}
$$

Infatti $N-r-1\ge N-e$ e il coefficiente binomiale è non decrescente nel primo argomento. Ripetendo il trasferimento si raggiunge una ripartizione bilanciata senza diminuire la probabilità. Per campioni che garantiscono già entrambi i ruoli possono esistere massimi ulteriori. Con $n<2$ il successo è impossibile per gruppi disgiunti. $\square$

### 7.3 Valore di uno slot libero

Aggiungere un elemento a una categoria sostituisce una carta esterna a entrambi i gruppi. La dimensione $N$ resta invariata. Da (8),

$$
\Delta_e=p(e+1,r)-p(e,r)=
\frac{\binom{N-e-1}{n-1}-\binom{N-e-r-1}{n-1}}{\binom{N}{n}} .
\tag{10}
$$

Si scambiano $e$ e $r$ per ottenere $\Delta_r$.

| Configurazione | Iniziale | Dopo un produttore | Dopo un payoff |
|---|---:|---:|---:|
| 10 e 2 | 16,3898% | 17,2056% | **23,2835%** |
| 6 e 6 | 29,0552% | 32,2236% | 32,2236% |
| 2 e 10 | 16,3898% | **23,2835%** | 17,2056% |

Con dieci produttori il guadagno vale circa 0,816 punti percentuali per il produttore aggiuntivo e 6,894 per il payoff. Il rapporto calcolato prima degli arrotondamenti è **8,45**. È una proprietà del campione ipotizzato. Non misura danni, carte pescate o probabilità di vittoria.

**Un secondo controesempio.** Se ogni produttore collega ogni payoff, sia $(1,6)$ sia $(3,2)$ generano sei archi. Fissiamo sette slot e riempiamo i due posti residui della seconda configurazione con carte neutrali. Le probabilità sono rispettivamente 6,3062% e 6,9655%. Il conteggio degli archi dà parità perché ignora le dipendenze fra archi che condividono una carta.

### 7.4 Quando il teorema non è applicabile

- **Comandante disponibile.** Se il comandante soddisfa sempre il ruolo di payoff, basta vedere un produttore. Con dodici slot, tutti produttori, si raggiunge l’80,81% del §7.1. Se il comandante può mancare, sia $A$ l’evento che sia operativo. Per il successo $H$ vale $\Pr(H)=\Pr(A)\Pr(H\mid A)+\Pr(\bar A)\Pr(H\mid\bar A)$. Le distribuzioni condizionate possono differire, perché mana e carte viste influenzano anche $A$.
- **Ruoli sovrapposti.** Se $a$ copie appartengono a entrambi i gruppi, si sostituisce $Q(e+r)$ con $Q(e+r-a)$ quando una sola copia può soddisfare entrambi i requisiti. Se servono due carte distinte, sottrarre anche $a\binom{N-e-r+a}{n-1}/\binom{N}{n}$. Sono i campioni con un’unica carta dell’unione, appartenente all’intersezione.
- **Ordine e risorse.** Una carta può essere disponibile troppo tardi, avere il colore sbagliato o richiedere una creatura da sacrificare. La formula conta carte viste. Per contare sequenze eseguibili occorre un modello temporale.

<a id="accesso"></a>

### 7.5 Accesso, pagamento, esecuzione e risultato

Per stabilire se una carta costosa merita lo slot occorre fissare un obiettivo, un orizzonte $T$, una politica di gioco e gli scenari. Una protezione deve essere disponibile nella finestra di minaccia. Una chiusura da otto mana può arrivare più tardi. Imporre a entrambe il turno pari al valore di mana come unica scadenza produce confronti fuorvianti.

Definiamo quattro eventi annidati per una data via di utilizzo della carta $i$ entro $T$.

| Evento | Verifica operativa |
|---|---|
| $A$ — Accesso | La carta è stata raggiunta in una zona dalla quale la via scelta è consentita. Si includono eventuali tutor già risolti e permessi effettivi. |
| $F\subseteq A$ — Fattibilità | In almeno una finestra utile ci sono bersagli e risorse per eseguire legalmente l’azione, inclusi i vincoli del §3.5. |
| $E\subseteq F$ — Esecuzione | La politica sceglie la sequenza e questa raggiunge il risultato intermedio previsto, per esempio il permanente entra e può attivarsi. |
| $H\subseteq E$ — Contributo osservato | Si verifica l’esito strategico prestabilito attribuibile alla sequenza, per esempio la risposta impedisce una perdita o il motore genera una pescata utilizzabile. |

Applicando ripetutamente la definizione di probabilità condizionata si ottiene

$$
\Pr(H)=\Pr(A)\Pr(F\mid A)\Pr(E\mid F)\Pr(H\mid E).
\tag{10a}
$$

L’identità vale per eventi annidati con denominatori positivi e non richiede indipendenza. Se uno stadio è impossibile, il risultato finale è zero. I tassi condizionati a uno stadio mai osservato si riportano come non stimabili. Le probabilità si riferiscono alla stessa traiettoria e politica. Non si può combinare il mana del turno quattro con una carta raggiunta solo al turno sei. Per alternative di lancio, rianimazione e altre vie usare l’unione degli esiti per replica, evitando la doppia conta.

**Esempio diagnostico ipotetico.** Su 1.000 partite l’accesso si verifica 400 volte, la fattibilità 160, l’esecuzione 120 e il contributo 90. Si ha $0{,}40\cdot0{,}40\cdot0{,}75\cdot0{,}75=0{,}09$. Fra le 400 partite con accesso, 240 non hanno una finestra utile. Prima di aggiungere tutor si deve capire in quali di queste partite manchino mana, colori, tempo o bersagli. Il 9% non è il valore marginale della carta. Per misurare quest’ultimo bisogna confrontare anche ciò che avrebbe fatto la sostituta, come in (13).

### 7.6 Sei terre entro il sesto turno

**Calcolo esatto sotto ipotesi ridotte.** Un comandante, 99 carte nel grimorio, una magia specifica da sei mana già nella mano iniziale di sette. Restano 98 carte, di cui $L$ terre. Si osservano le altre sei iniziali e una pescata naturale per ciascuno dei sei turni, incluso il primo. Il campione è dunque di $n=12$ carte. Un secondo scenario aggiunge due carte casuali viste in tempo utile, portando $n$ a 14.

$$
\Pr(X\ge6\mid i\text{ in mano iniziale})=
\frac{\displaystyle\sum_{j=6}^{\min(L,n)}\binom Lj\binom{98-L}{n-j}}
{\binom{98}n}.
\tag{10b}
$$

| Terre $L$ | Dodici altre carte viste | Quattordici altre carte viste | Differenza in punti percentuali |
|---:|---:|---:|---:|
| 32 | 14,95% | 27,85% | +12,90 |
| 36 | 23,97% | 40,85% | +16,88 |
| 38 | 29,23% | 47,67% | +18,44 |

La lista dell’appendice A ha 32 terre. La prima riga usa quel conteggio, ma esclude le accelerazioni della lista. Si misura l’evento «aver visto sei terre». Per produrre sei mana in tempo può essere necessario aver giocato una terra a ogni turno, disporre dei colori corretti ed evitare una sesta terra tappata. D’altra parte, un acceleratore può rendere superflua la sesta terra. La tabella non è una stima della lanciabilità effettiva del mazzo Liesa.

Le due carte extra sono qui concesse dall’esterno. Se si ottengono mediante una magia, occorre trovare quella magia, pagarla e risolverla in tempo. Se la fonte di pescata costa sei mana, usarla per giustificare la disponibilità iniziale del sesto mana costituisce un ragionamento circolare.

### 7.7 Colori e quantità sono dipendenti

**Proposizione 5 — Il prodotto delle probabilità marginali può dare una stima errata anche con terre ideali.** Consideriamo una base ipotetica con 12 terre solo bianche, 12 solo nere, 6 in grado di scegliere fra bianco e nero, 2 solo incolori e 67 carte non terra. Ogni terra produce una sola unità, entra stappata e non ha altri vincoli. Liesa è nella zona di comando. Si osservano 12 carte su 99, corrispondenti a sette iniziali e cinque pescate naturali. Nessun mulligan, acceleratore o altra spesa.

Siano $w,b,d,c$ i numeri osservati delle quattro categorie e $s=w+b+d+c$. La probabilità del campione è

$$
p_{wbdc}=
\frac{\binom{12}{w}\binom{12}{b}\binom6d\binom2c\binom{67}{12-s}}
{\binom{99}{12}},\qquad s\le12 .
\tag{10c}
$$

Il costo `{2}{W}{W}{B}` richiede congiuntamente

$$
s\ge5,\quad w+d\ge2,\quad b+d\ge1,\quad w+b+d\ge3 .
\tag{10d}
$$

**Dimostrazione.** I tre requisiti colorati devono essere attribuiti a tre terre distinte. Dopo le terre monocolore occorrono $\max(0,2-w)+\max(0,1-b)$ terre flessibili. Tale numero è al massimo $d$ esattamente quando valgono gli ultimi tre vincoli. Restano due unità generiche se vale il primo. Sommando (10c) sugli stati ammissibili si ottiene la probabilità congiunta. $\square$

| Evento nel campione | Probabilità |
|---|---:|
| Almeno cinque terre | 33,2793% |
| Almeno due fonti bianche | 68,7399% |
| Almeno una fonte nera | 92,3489% |
| Prodotto delle tre probabilità marginali | 21,1259% |
| Tutti i vincoli di (10d), enumerazione congiunta | **30,6840%** |

La differenza è di 9,56 punti percentuali arrotondando il risultato finale. Chi ha visto più terre tende anche ad avere più fonti colorate. In questo esempio il vincolo sulle tre fonti colorate distinte è già garantito da cinque terre e sole due terre incolori possibili. Rimane necessario nella formulazione generale. La direzione dell’errore non è universale.

Il 30,6840% descrive la disponibilità nel campione di un insieme di cinque fonti adatto. Può richiedere la scelta retrospettiva delle terre da giocare. Una politica che decide senza conoscere le pescate successive può lasciare in mano la terra necessaria. Per misurare l’effettivo lancio al turno cinque si simula l’ordine delle scelte.

### 7.8 Domanda simultanea, pescata e recupero

Per una sequenza desiderata $\sigma$ in una finestra senza nuova produzione intermedia siano $D_\sigma$ il mana richiesto e $M_\sigma$ il mana disponibile. Definiamo la pressione scalare e il disavanzo

$$
\Pi_\sigma=D_\sigma/M_\sigma,\qquad
\delta_\sigma=\max(0,D_\sigma-M_\sigma).
\tag{10e}
$$

Se $M_\sigma=0$ e la domanda è positiva, $\Pi_\sigma=+\infty$. Se sono entrambi nulli, riportare «nessuna domanda». Con sei mana e costi di cinque per una magia, due per un’abilità e due da riservare a una protezione, la domanda è nove, la pressione 1,5 e il disavanzo tre. Se la protezione è solo desiderabile, valutare anche il ramo in cui si rinuncia alla riserva e misurarne il rischio. La riserva non è una seconda spesa quando la protezione viene effettivamente lanciata.

$\Pi_\sigma\le1$ è condizione necessaria in questa finestra, ma colori e restrizioni possono ancora impedire l’esecuzione. Per una sequenza su più finestre si verifica ogni prefisso nello stato reale. L’accelerazione permanente cambia le disponibilità future, un rituale offre mana temporaneo, un Tesoro consumato scompare e una riduzione agisce soltanto sulle magie eleggibili. Cercare una terra e metterla in mano aumenta l’accesso, ma può non aumentare il mana di quel turno.

Il bilancio della mano per un intervallo è

$$
H_{\rm fine}=H_{\rm inizio}+D_{\rm pesca}+I_{\rm altre}-U_{\rm mano}.
\tag{10f}
$$

$D_{\rm pesca}$ conta le pescate effettive, $I_{\rm altre}$ gli altri ingressi in mano e $U_{\rm mano}$ tutte le uscite, comprese terre giocate, magie lanciate dalla mano e scarti. Ogni movimento appartiene a un solo termine. Giocare dal cimitero può fornire un’azione senza incrementare la mano. Per questo si misurano anche opzioni utilizzabili, costo residuo e turni senza azioni utili.

| Meccanismo | Esempio | Beneficio da misurare | Possibile collo di bottiglia |
|---|---|---|---|
| Pescata immediata | *Night’s Whisper* | Due carte viste, una netta dalla mano | Mana, vita e momento del lancio |
| Ricerca verso la mano | *Demonic Tutor* | Accesso mirato, saldo di mano zero se lanciato dalla mano | Mana per il tutor e per la carta cercata |
| Ricerca in cima | *Vampiric Tutor* | Identità della prossima carta | Serve ancora acquisirla e si perdono due vite |
| Selezione | Guardare carte e riordinarle | Migliore probabilità della prossima azione utile | Nessuna carta aggiuntiva garantita |
| Ricorrenza | *Muldrotha, the Gravetide* | Possibilità di riutilizzare permanenti dal cimitero | Tipi già usati, mana, zone e permessi effettivi |
| Motore automatico | *Phyrexian Arena* | Una pescata in più per proprio mantenimento osservato | Attesa, una vita, permanenza sul campo |
| Motore condizionale | *Esper Sentinel* | Pescate sui primi lanci non creatura qualificanti di ciascun avversario per turno | Frequenza dei lanci e scelta avversaria di pagare |
| Motore con pagamento | *Dawn of Hope* | Pescate per eventi di guadagno sfruttati | Due mana per ogni pagamento, in concorrenza con le altre azioni |

**Punto di pareggio.** Due motori ipotetici producono entrambi una carta per attivazione utile. Il primo costa due mana all’ingresso e due a ogni uso, il secondo quattro all’ingresso e zero per uso. A parità di $j$ utilizzi, i costi sono $2+2j$ e $4$. Si equivalgono a un uso. Dopo tre, costano otto e quattro. Se il secondo richiede eventi avversari rari, potrebbe non raggiungere mai tre utilizzi. Occorre confrontare distribuzioni di tempo e rendimento, includendo i casi a zero benefici, anziché presumere lo stesso numero di attivazioni.

<a id="utilita"></a>

## 8. Dalla lista alla funzione di utilità

### 8.1 Definire ciò che si intende misurare

Per ogni piano $g$ fissare prima della ricerca una politica di gioco e indicatori osservabili. Esempi di metriche entro $T$ sono la probabilità di lanciare il comandante nel turno previsto, la probabilità di rispondere a una minaccia prestabilita, la frequenza di una sequenza eseguita e la ripresa dopo una rimozione. Il valore medio di mana da solo non descrive nessuno di questi esiti.

Per Liesa un indicatore di sviluppo può richiedere almeno due eventi distinti di guadagno che abbiano prodotto una conseguenza utile entro il quinto turno. Un indicatore di chiusura può richiedere la vittoria effettiva contro gli avversari modellati. Il primo è diagnostico. Per confrontare piani diversi servono esiti comuni, perché il piano con la definizione di successo più facile vincerebbe artificialmente.

Sia $f_\ell(D,s,\omega)\in[0,1]$ il risultato normalizzato sulla dimensione $\ell$, con pesi $w_\ell\ge0$ di somma uno. Sia $\pi_s$ la probabilità dello scenario $s$, con $\sum_s\pi_s=1$. Si propone

$$
Y_g(D,s,\omega)=\sum_\ell w_\ell f_\ell(D,s,\omega),
\quad
\mu_s(D)=\mathbb E_\omega[Y_g(D,s,\omega)] .
\tag{11}
$$

$$
U_g(D)=(1-\rho)\sum_s\pi_s\mu_s(D)+\rho\min_s\mu_s(D),
\qquad 0\le\rho\le1 .
\tag{12}
$$

Il primo termine privilegia le prestazioni medie e il secondo protegge dallo scenario peggiore fra quelli specificati. Il parametro $\rho$ esprime un’avversione al rischio, non una costante del gioco. Le capacità imprescindibili richiedono soglie separate. Una stima campionaria incerta vicino alla soglia va segnalata.

**Esempio di inversione.** Due scenari equiprobabili danno ad A prestazioni $(1,0{,}4)$ e a B $(0{,}68,0{,}68)$. Con $\rho=0$ vince A per 0,70 contro 0,68. Con $\rho=0{,}25$ vince B per 0,68 contro 0,625. Il cambio di criterio rende visibile il prezzo della robustezza.

### 8.2 Valore marginale e complementarità

Indichiamo con $\uplus$ l’aggiunta di copie e con $\setminus$ la rimozione delle sole copie specificate. Per una sostituzione ammissibile,

$$
\Delta U(i,u\mid D)=U_g((D\setminus\{u\})\uplus\{i\})-U_g(D).
\tag{13}
$$

Un’abilità della candidata che richiede proprio la carta rimossa non genera vantaggio nel nuovo mazzo. Il calcolo sul mazzo iniziale produrrebbe una sinergia inesistente. Il recupero preliminare può usare il residuo, la decisione confronta liste complete.

Siano $D_{10},D_{01},D_{11}$ le liste che applicano la prima modifica, la seconda o entrambe, e $D_{00}$ l’originale. La complementarità è

$$
I_{12}=U_g(D_{11})-U_g(D_{10})-U_g(D_{01})+U_g(D_{00}).
\tag{14}
$$

Con valori $0{,}50$, $0{,}49$, $0{,}48$, $0{,}65$ nell’ordine $00,10,01,11$, si ottiene $I_{12}=0{,}18$. Nessuno scambio singolo migliora la lista, mentre la coppia guadagna 0,15. È un controesempio alla garanzia di ottimalità della sola ricerca locale a una sostituzione.

### 8.3 Saturazione e scarsità

Un’approssimazione semplice per un ruolo con copertura effettiva $y$ e scala positiva $\tau$ è $h_\tau(y)=1-\exp(-y/\tau)$. La derivata $\exp(-y/\tau)/\tau$ è positiva e decrescente. A $y=\tau$ si ottiene circa 0,632 e a $2\tau$ circa 0,865. Questo modello impone rendimenti decrescenti. Il guadagno improvviso dovuto al completamento di una combo va rappresentato separatamente. La complementarità positiva di (14) impedisce di assumere in generale che tutta l’utilità abbia rendimenti marginali decrescenti.

<a id="stile"></a>

### 8.4 Identità strategica e comportamento osservato

Il comandante è una fonte di evidenza particolarmente informativa, disponibile fuori dal grimorio. Il suo testo può indicare più strategie. La stessa Liesa sostiene la pressione sui lanci avversari, il vantaggio da guadagno di vita o una strategia di combattimento basata sul comandante. La lista parziale può distinguere tra queste ipotesi. Alcune carte iniziali, come terre e acceleratori generici, dicono poco sull’intenzione del giocatore.

La proposta separa tre viste, con compiti differenti.

| Vista | Rappresentazione | Decisione supportata |
|---|---|---|
| Funzionale | $P_i,R_i,F_i$ e relazioni fra abilità | Quali carte hanno il ruolo o l’interazione cercati? |
| Economica | Distribuzione delle traiettorie di risorse e dei fallimenti | Quando il mazzo può sostenere quelle azioni? |
| Strategica | Profilo desiderato $s^*$ e comportamento osservato $s(D)$ | Attraverso quali azioni si sviluppa il piano e come si cerca di vincere? |

**Ipotesi iniziali.** Con dati storici adeguati si può stimare la plausibilità di un piano $g$ dati i comandanti $K$ e le carte obbligatorie $L$.

$$
\Pr(g\mid K,L)=
\frac{\Pr(L\mid g,K)\Pr(g\mid K)}
{\sum_{g'}\Pr(L\mid g',K)\Pr(g'\mid K)} .
\tag{14a}
$$

La formula richiede ipotesi mutuamente esclusive, eventualmente includendo piani misti, e un denominatore positivo. Le caratteristiche dello stile, invece, possono coesistere. Per due piani equiprobabili con verosimiglianze 0,6 e 0,2 per la stessa lista parziale, i pesi posteriori sono 0,75 e 0,25. Sono valori illustrativi. Senza campioni affidabili si mantengono più ipotesi etichettate come tali. Moltiplicare frequenze delle singole carte come se fossero indipendenti rischia di contare più volte uno stesso pacchetto di sinergie.

Una preferenza esplicita, come «vincere per logoramento senza combo intenzionali», prevale sull’inferenza. Se la lista è parziale non si usa il suo centroide come identità definitiva. Si generano completamenti alternativi compatibili con le carte bloccate. Se esiste già un mazzo completo si può proporre il suo comportamento come riferimento, evidenziando i tratti incerti e mantenendo separati gli aspetti che il giocatore vuole correggere.

### 8.5 Misurare lo stile senza premiare le inefficienze

Distinguere due gruppi di indicatori. I primi descrivono il **mezzo strategico** che il giocatore vuole preservare. I secondi descrivono la **qualità del funzionamento** e possono migliorare senza ridefinire il piano.

| Dimensione | Esempio di misura osservabile entro $T$ | Trattamento |
|---|---|---|
| Combattimento | Quota della perdita di vita avversaria imputabile a danno da combattimento | Identità, se rilevante per il piano |
| Pressione sugli avversari | Quota della perdita di vita avversaria dovuta a inneschi su loro azioni | Identità |
| Pedine e sacrifici | Quota delle azioni del piano che richiedono pedine o sacrifici | Identità |
| Gioco reattivo | Quota di azioni rilevanti eseguite in risposta a minacce definite | Identità |
| Cimitero | Quota di utilizzi rilevanti provenienti dal cimitero | Identità |
| Vita come risorsa | Quota di azioni strategiche finanziate con pagamenti di vita | Identità se intenzionale, rischio sempre misurato a parte |
| Pescata come piano | Quota degli esiti strategici che richiedono esplicitamente eventi di pesca | Identità quando la pesca alimenta il risultato |
| Pescata di supporto | Finestre senza azioni utili per mancanza di carte o accesso | Funzionamento |
| Sostenibilità | Sequenze fallite per colori, mana, vita o costi di attivazione | Funzionamento |
| Resilienza | Recupero dopo una rimozione e perdita di prestazione senza comandante | Funzionamento, salvo diversa preferenza esplicita |

Ogni indicatore deve dichiarare numeratore, denominatore, orizzonte, politica e regola di attribuzione. Per una quota aggregata si sommano i numeratori e i denominatori su repliche comparabili prima della divisione. Con denominatore nullo la quota è indeterminata. Affiancare alle quote i volumi assoluti e la frequenza di partite prive di sviluppo. Un mazzo che ha inflitto un solo danno da combattimento su un solo danno totale non può essere promosso per il solo fatto che la quota è 100%.

Per una stessa perdita di vita attribuire l’evento una sola volta entro ogni partizione. Assi diversi possono descrivere lo stesso evento da prospettive diverse. Una magia avversaria che attiva Liesa produce pressione reattiva anche se il controllore non ha lanciato una risposta. La pressione sugli avversari e il numero di risposte lanciate sono indicatori differenti.

**Tre comandanti, tre verifiche.** Per *Liesa, Shroud of Dusk* si può misurare la pressione prodotta nel giro di tavolo e il saldo di vita residuo. Per *Krenko, Mob Boss* contano Goblin disponibili, accesso alla prima attivazione e capacità di convertire le pedine in una chiusura. Per *Muldrotha, the Gravetide* contano disponibilità nel cimitero, tipi riutilizzabili e mana per farlo. Le carte in mano sono una risorsa utile per tutti e tre, ma non rappresentano da sole l’accesso alle azioni di ciascun mazzo.

### 8.6 Vincolo di conservazione dello stile

Una distanza angolare $1-c(s(D),s^*)$ può segnalare un cambiamento di direzione. Presenta due limiti. Se il profilo è nullo manca una direzione. Inoltre i vettori $(0{,}8,0{,}4)$ e $(0{,}4,0{,}2)$ hanno distanza angolare zero pur differendo su entrambe le intensità. Per una proposta verificabile si preferiscono intervalli espliciti sulle dimensioni da preservare.

Per ogni asse protetto $j$ fissare una fascia $[\ell_j,h_j]\subseteq[0,1]$ e un peso di importanza $\alpha_j\ge0$. Definire

$$
d_j(D)=\max\{0,\ell_j-s_j(D),s_j(D)-h_j\},\qquad
d_{\rm stile}(D)=\frac{\sum_j\alpha_j d_j(D)}{\sum_j\alpha_j}.
\tag{14b}
$$

Con somma dei pesi positiva, la distanza appartiene a $[0,1]$. È nulla dentro tutte le fasce di peso positivo. Se non ci sono assi protetti si omette il vincolo. Un asse obbligatorio ha una propria soglia e non può essere compensato da altri. Un indicatore obbligatorio non osservabile resta da verificare. Vicino ai limiti si riportano intervalli di incertezza sulla base delle repliche, senza certificare ciò che i dati non distinguono.

**Esempio illustrativo.** Un profilo Liesa desidera una quota di pressione da azioni avversarie fra 0,50 e 0,80 e una quota da combattimento non oltre 0,30. Con pesi uguali, la proposta A, $(0{,}60,0{,}20)$, ha distanza zero. La proposta B, $(0{,}35,0{,}45)$, ha distanza $(0{,}15+0{,}15)/2=0{,}15$. Con tolleranza 0,05 B è esclusa anche se ha una media di vittorie stimata più alta. Queste fasce sono un esempio di preferenza, senza valore universale per Liesa.

Una modifica che aggiunge due fonti di pescata senza cambiare le quote strategiche può avere distanza zero. Se le stesse carte sostituiscono le fonti principali di pressione e spostano il mazzo verso un diverso modo di vincere, la distanza aumenta. Per evitare un riferimento mobile, congelare le fasce all’inizio della ricerca e misurare ogni proposta rispetto allo stesso profilo.

### 8.7 Quanto pescare e quando smettere

Per ogni finestra utile registrare il primo ostacolo all’azione desiderata e, separatamente, gli eventuali vincoli concomitanti. Un’azione bloccata sia dal mana sia dalla mancanza di un bersaglio non dimostra che aggiungere mana risolva il problema. La diagnosi orienta le candidate. Il confronto a parità di scenari verifica il beneficio.

| Osservazione frequente | Alternative da mettere a confronto | Verifica che può smentire la diagnosi |
|---|---|---|
| Mana libero, poche azioni utili disponibili | Pescata, selezione, tutor, ricorrenza, motori permanenti | Il mana era riservato intenzionalmente a una risposta? |
| Molte opzioni in mano, poche pagabili | Correzione dei colori, accelerazione, riduzione dei costi o della curva | Il problema era un bersaglio assente o una finestra sbagliata? |
| Risorse esaurite e poche opzioni | Carte economiche con più funzioni, fonti ripetibili, revisione del piano iniziale | La nuova fonte diventa operativa prima del blocco? |
| Mana e carte disponibili, scarsa pressione | Condizioni di vittoria, protezione, conversione di risorse in vantaggio | La lista ha già abbastanza tempo per chiudere contro quel tavolo? |
| Molte pescate, numerose carte inutilizzate | Taglio di un motore ridondante a favore del collo di bottiglia | Gli eventi di pesca sono essi stessi parte della condizione di vittoria? |

Siano $D$ il mazzo attuale e $D'$ la lista dopo aver sostituito una carta con una fonte di pescata. Se la pesca è solo supporto, la sua utilità passa per il miglioramento di esiti quali esecuzione, interazione o sopravvivenza. Attribuirle anche un premio crescente per ogni carta vista può contare due volte lo stesso vantaggio. Se invece un effetto reagisce alla pescata, si modellano gli eventi prodotti, le loro conseguenze e i limiti di attivazione. La ricerca si arresta quando gli ulteriori cambi considerati non migliorano il criterio scelto entro i vincoli. È un arresto locale, senza garanzia che esista una quota universale ottima.

**Esempio di scelta a parità di slot.** Con *Exquisite Blood* già in mano, quattro mana disponibili ora e quattro previsti nella prossima finestra, un tutor che la cercherebbe non risolve il vincolo di quel lancio. Un acceleratore permanente da due mana che produce un’unità utile dal turno successivo porta la disponibilità a cinque, purché resti il nero richiesto. Se invece il giocatore dispone di sette mana, fra cui almeno due neri, e *Exquisite Blood* è nel grimorio, *Demonic Tutor* può permettere di cercarla e lanciarla nella stessa fase, pagando prima `{1}{B}` e poi `{4}{B}`. Con sei mana la medesima linea non basta senza altri effetti. In presenza di Liesa bisogna inoltre sopravvivere ai due inneschi da due vite ciascuno, entrambi precedenti alla risoluzione di *Exquisite Blood*. La scelta fra accelerazione, tutor e supporto alla sopravvivenza dipende dal vincolo che effettivamente impedisce la sequenza.

### 8.8 Vincere senza combo

Per confrontare piani diversi si usa un esito comune quando il simulatore è in grado di rappresentarlo. Per esempio, vittoria entro $T$ secondo le regole del tavolo simulato. Si registrano separatamente il percorso di chiusura, le sconfitte, le partite ancora aperte e gli esiti non valutabili. Una partita aperta al turno $T$ è un mancato successo per «vittoria entro $T$», non una sconfitta accertata. Ripetere la valutazione a più orizzonti per non favorire automaticamente le strategie veloci.

Una lista di logoramento può vincere senza assemblare alcuna combo. Se il piano non richiede combo, la loro assenza non riceve penalità. Se il giocatore esclude determinati gruppi, si applicano divieti espliciti ai gruppi riconosciuti, documentando la copertura del catalogo. Se il piano prevede una combo, contare separatamente pezzi trovati, linea legalmente eseguibile e risultato ottenuto. Un tutor accessibile che può cercare un pezzo non equivale a quel pezzo già disponibile.

<a id="continuita"></a>

### 8.9 Quanto vale conservare una risorsa strategica

Definire l’evento da salvaguardare prima della prova. Per una creatura può essere «rimane sul campo fino al prossimo combattimento», «riesce ad attivarsi almeno una volta» oppure «il motore torna operativo entro due turni». Una creatura che entra, produce subito il proprio effetto e viene rimossa può avere svolto il compito. Un permanente che sopravvive ma perde le abilità può averlo mancato.

Per stimare la dipendenza da un permanente $p$, confrontare a partire dallo stesso stato due rami controllati. In uno $p$ rimane operativo, nell’altro viene neutralizzato con l’intervento definito dallo scenario $m$. Il valore atteso della differenza, nelle unità dell’utilità di (11), è

$$
L_{p,m}=\mathbb E[Y_g^{\rm operativo}-Y_g^{\rm neutralizzato}\mid m].
\tag{14c}
$$

Fissare la finestra, gli effetti dell’intervento e le risorse che restano ai giocatori nei due rami. Usare le stesse scelte casuali esterne e la stessa politica, libera di adattarsi allo stato. Il confronto fra partite casuali in cui il comandante è vivo e partite in cui è morto confonde la sua importanza con la forza preesistente del tavolo. Il risultato di (14c) dipende dall’intervento definito e può anche essere negativo quando una morte è vantaggiosa.

Sia $S_p$ l’evento di successo operativo prestabilito. Per una lista modificata $D'$ e una lista di riferimento $D$, definire una stima preliminare del valore preservato in scenari mutuamente esclusivi con pesi $\pi_m$ di somma uno.

$$
V_{\rm dif}(p,D',D)=
\sum_m\pi_m L_{p,m}
\big[\Pr(S_p\mid D',m)-\Pr(S_p\mid D,m)\big].
\tag{14d}
$$

Esempio ipotetico con un solo scenario rilevante di peso 0,40, perdita operativa 0,30 e aumento della probabilità di conservazione da 0,20 a 0,70. Il contributo è $0{,}40\cdot0{,}30\cdot0{,}50=0{,}06$. Questa approssimazione presume che il valore del salvataggio sia trasferibile fra le due liste. Si rompe se cambiano molto il piano, il comportamento avversario o le risorse rimaste. La decisione finale usa la differenza di utilità fra liste complete. Non sommare (14d) a un’utilità che già misura il beneficio delle difese, né contare più volte una stessa protezione di massa.

### 8.10 Continuità operativa per turno e per giro di tavolo

La richiesta «fare almeno una giocata ogni turno» diventa misurabile tenendo distinti due orologi. Il turno proprio rivela lo sviluppo proattivo. Il giro parte all’inizio di un proprio turno e termina prima del proprio turno successivo, includendo i turni avversari effettivamente avvenuti. Contare a parte le terre giocate. Una terra senza ulteriori azioni non equivale a una magia o abilità utile. Un’abilità autonoma di una terra può invece contribuire. Non attribuire credito ripetuto a tap di mana senza impiego o attivazioni che ripristinano esattamente lo stato iniziale.

Per ogni intervallo osservato $t$ registrare i seguenti indicatori binari, che possono coesistere.

| Simbolo | Domanda |
|---|---|
| $A_t$ | È esistita almeno una linea utile, legalmente eseguibile e sostenibile durante l’intervallo? |
| $J_t$ | Il giocatore ha eseguito almeno una magia o abilità utile, anche in risposta? |
| $P_t$ | Un effetto già operativo ha generato un beneficio materiale, senza nuova azione volontaria? |
| $R_t$ | È stata mantenuta una risposta effettivamente pagabile contro una classe di minacce dichiarata, durante la relativa finestra? |
| $T_t$ | È stata giocata una terra, se il piano e lo stato lo consentivano? |

La nozione di utilità richiede un obiettivo verificabile, stabilito prima della valutazione. Esempi sono avanzare lo sviluppo, procurare una risorsa necessaria, impedire una perdita o mantenere una risposta richiesta. Per $R_t$ registrare il costo che sarebbe stato pagabile e la finestra in cui la minaccia sarebbe stata contrastabile. Mana inutilizzato da solo non basta. Se la minaccia si presenta e il giocatore rinuncia a rispondere, la riserva non vale automaticamente come difesa riuscita. Una decisione di attendere può essere sopportabile oppure costosa, e va confrontata con un ramo alternativo.

Su $n$ intervalli completamente osservati, con $J_t\le A_t$, si definiscono

$$
I_t=(1-A_t)(1-P_t)(1-R_t),\quad
F_{\rm inatt}=\frac{1}{n}\sum_{t=1}^n I_t,\quad
C_{\rm op}=1-F_{\rm inatt},\quad
C_{\rm az}=\frac{1}{n}\sum_{t=1}^n J_t .
\tag{14e}
$$

$F_{\rm inatt}$ misura il blocco forzato, $C_{\rm op}$ la disponibilità operativa e $C_{\rm az}$ la frequenza delle azioni davvero eseguite. Un giocatore che rinuncia sempre ad agire pur avendone l’opportunità può ottenere $C_{\rm op}=1$ e $C_{\rm az}=0$. Perciò la prima quantità non va massimizzata da sola. Per verificare l’obiettivo di una giocata in ogni turno proprio si riporta anche la quota di partite con $J_t=1$ in **tutti** i turni propri dell’orizzonte dichiarato. Non è il prodotto dei tassi per turno, perché le mani e le risorse successive dipendono dalle precedenti.

**Controesempio su quattro giri.** Le stringhe indicano un valore per ogni giro, da sinistra a destra.

| Traccia illustrativa | $A$ | $J$ | $P$ | $R$ | $C_{\rm az}$ | $C_{\rm op}$ |
|---|---|---|---|---|---:|---:|
| Sviluppo proattivo continuo | 1111 | 1111 | 0000 | 0000 | 100% | 100% |
| Controllo, due risposte tenute senza bersaglio sopravvenuto | 1010 | 1010 | 0000 | 0101 | 50% | 100% |
| Motore già in campo che produce valore negli ultimi due giri | 1100 | 1100 | 0011 | 0000 | 50% | 100% |
| Due giri senza risorse utilizzabili | 1100 | 1100 | 0000 | 0000 | 50% | 50% |

Le ultime tre tracce hanno la stessa frequenza di azioni. La quarta ha due intervalli consecutivi di blocco. Pubblicare anche la lunghezza massima della sequenza di $I_t=1$, la probabilità di almeno un blocco e la distribuzione per turno dei motivi. Per un intervallo senza opportunità determinate a causa di regole sconosciute non inferire inattività. Mostrare esiti ignoti, intervalli incompleti e numero di partite ancora osservabili. Non prolungare una partita già finita con turni artificialmente vuoti.

## 9. Vincoli economici e ottimizzazione multiobiettivo

### 9.1 Lista legale e costo

Per ogni identità $i$ siano $l_i$ le copie bloccate nel grimorio, $m_i$ le copie massime residue dopo i comandanti e $k_i$ le copie nella zona di comando. Si impongono

$$
x_i\in\mathbb Z_{\ge0},\quad l_i\le x_i\le m_i,\quad
\sum_i x_i=N,\quad x_i=0\ \text{se }i\text{ è esclusa}.
\tag{15}
$$

Il controllo indipendente applica legalità, colori, regole sui nomi e sulle copie, coppie di comandanti e requisiti espliciti del profilo. Le terre base e le eccezioni testuali non sono variabili binarie ordinarie. Un vincolo incompatibile con una carta bloccata deve produrre una diagnosi. Per il bracket separare le condizioni verificabili dalle attese sociali e strategiche del tavolo [2]. Salvare data e versione del profilo.

Siano $p_i$ il prezzo unitario della stampa ammessa e $o_i$ le copie disponibili nella collezione. Il valore integrale e la spesa per completare il mazzo sono rispettivamente

$$
C_{\rm totale}=\sum_i p_i(x_i+k_i),\qquad
C_{\rm acquisto}=\sum_i p_i\max(0,x_i+k_i-o_i).
\tag{16}
$$

Scegliere una delle due definizioni e vincolarla a $B$. Per esempio, una carta da 500 centesimi già posseduta contribuisce 500 al valore e zero all’acquisto. Per un aggiornamento si includono nella collezione le copie conservabili della lista iniziale. I ricavi da vendite richiedono un profilo separato. Un prezzo ignoto per una copia da pagare impedisce di certificare il budget. Non corrisponde a prezzo nullo.

Per una lista iniziale della stessa dimensione con comandanti fissi,

$$
d(D,D_0)=\tfrac12\sum_i |x_i-x_i^0|\le k .
\tag{17}
$$

Il numero di copie aggiunte e quello delle copie rimosse coincidono perché le somme delle quantità sono uguali. La norma conta entrambe le operazioni, da cui il fattore $1/2$. Due carte uscenti e due entranti consumano due cambi. Una lista parziale richiede vincoli sulle copie bloccate al posto di questa distanza.

### 9.2 Modello intero per generare alternative

Per le identità singleton, $x_i$ è binaria. Per ogni gruppo $Q$ di tali identità introdurre $y_Q$ binaria, con

$$
y_Q\le x_i\quad(i\in Q),\qquad
y_Q\ge \sum_{i\in Q}x_i-|Q|+1 .
\tag{18}
$$

Se manca una carta il primo vincolo azzera $y_Q$. Quando sono tutte presenti il secondo la porta a uno. Per quantità multiple si introduce prima una variabile binaria di presenza collegata a $x_i$. Per un comandante fissato la presenza vale uno. Un gruppo obbligatorio ha $y_Q=1$, un gruppo vietato ha $y_Q=0$. Questa linearizzazione certifica la presenza, non la giocabilità.

Una funzione economica da ottimizzare nel generatore è

$$
\widetilde U_g(x)=
\sum_i a_{ig}x_i+\sum_Q b_{Qg}y_Q+
\sum_j \lambda_j v_j,\qquad
0\le v_j\le q_j,\quad v_j\le\sum_i f_{ij}x_i .
\tag{19}
$$

I coefficienti $a_{ig}$ stimano contributi individuali, $b_{Qg}$ premi o conflitti congiunti, $f_{ij}\ge0$ capacità sul ruolo $j$, $q_j$ una saturazione e $\lambda_j\ge0$ il suo peso. Con peso positivo, all’ottimo $v_j$ raggiunge il minore dei due limiti. Per esempio, cinque fonti con capacità unitaria e soglia tre contribuiscono solo per tre. I coefficienti vanno stimati su dati di sviluppo o dichiarati come euristiche. Eventuali scale intere per CP-SAT [9] devono riportare l’errore di arrotondamento.

### 9.3 Perché il budget deve essere globale

Con due slot e 10 €, le opzioni A, B, C hanno prezzi $(10,5,5)$ e benefici additivi $(9,6,6)$. È disponibile un riempitivo gratuito di beneficio nullo. La scelta del maggior beneficio individuale dà A e il riempitivo, valore 9. B e C danno 12. Anche il rapporto beneficio/prezzo può fallire. Con prezzi $(6,5,5)$ e benefici $(9,7,7)$ il rapporto massimo è $9/6$, ma l’ottimo è $7+7=14$.

### 9.4 Esempio completo con due slot

Un grimorio parziale di 97 carte include dieci produttori e due payoff disgiunti. Le altre 85 carte sono neutrali per il successo del §7. Restano 10 €. Sono disponibili un produttore da 4 €, uno da 5 € e due payoff distinti da 5 € ciascuno. Tutte le coppie rispettano colori, legalità e il profilo ipotizzato. Il criterio è solo la probabilità (8).

| Scelta | Costo minimo | Configurazione | Probabilità |
|---|---:|---:|---:|
| Due produttori | 9 € | 12 e 2 | 17,9272% |
| Un produttore e un payoff | 9 € | 11 e 3 | 24,4379% |
| Due payoff | 10 € | 10 e 4 | **29,4227%** |

Le sei coppie possibili si riducono a tre classi equivalenti per il criterio. A 10 € vince la terza. A 9 € vince la seconda. A 8 € nessuna coppia di questo insieme completa la lista. Il risultato è esatto per l’istanza ridotta. L’esempio non attribuisce prezzi reali alle carte.

**Frontiera di Pareto.** Una lista domina un’altra se è almeno altrettanto buona in ogni dimensione scelta e strettamente migliore in almeno una, minimizzando il costo e massimizzando le prestazioni. A parità di 9 € la seconda scelta domina la prima. La seconda e la terza sono entrambe efficienti rispetto a costo e probabilità. Si può produrre la frontiera ripetendo l’ottimizzazione con tetti di spesa progressivi.

<a id="vincolioperativi"></a>

### 9.5 Ottimizzazione con vincoli di risorse e di identità

Distinguiamo il budget in euro, verificabile su prezzi noti, dalla capacità di pagare azioni durante la partita, che dipende dallo stato. Siano $\mathcal F$ i vincoli del §9.1, $\varepsilon$ la tolleranza strategica e $B_j$ gli eventi di fallimento critici definiti prima del confronto. Un esempio di $B_j$ è «il costo di una protezione necessaria non è pagabile entro la finestra della minaccia». Fissare anche il denominatore, per esempio le sole repliche in cui la minaccia viene presentata secondo protocollo. Le tolleranze $\beta_j$ dipendono dal piano.

$$
\mathcal F_g^{\rm op}=
\left\{D\in\mathcal F:
d_{\rm stile}(D)\le\varepsilon,\quad
\Pr_g(B_j\mid D)\le\beta_j\ \text{per ogni }j
\right\},
\qquad
D_g^*\in\operatorname*{arg\,max}_{D\in\mathcal F_g^{\rm op}} U_g(D).
\tag{19a}
$$

Si omettono le condizioni non richieste e si aggiungono le fasce obbligatorie del §8.6. Una strategia che richiede una riserva di vita deve controllare anche il minimo raggiunto durante la sequenza. Il saldo positivo a fine turno non rende legale un pagamento precedente né annulla un’eliminazione già avvenuta.

**Esempio.** Con tolleranza massima del 20% per il fallimento di una risposta, una proposta stimata al 18% con intervallo 15–22% resta incerta. Serve un limite superiore compatibile con la soglia per certificarla al livello scelto. Una proposta con intervallo 24–29% fallisce il criterio. Le repliche condizionate richiedono un numero sufficiente di occorrenze della minaccia e un protocollo statistico prestabilito.

Il solutore può imporre conteggi di fonti, limiti di costo e presenza dei ruoli come approssimazioni. Le probabilità temporali di (19a) sono valutate sulle liste generate. Una stima grossolana serve a ordinare le proposte. Non giustifica da sola l’eliminazione definitiva di una lista, salvo limiti matematicamente validi. Se tutte le alternative valutate risultano incompatibili o incerte, riportare quali vincoli sono critici anziché rilassarli implicitamente.

<a id="algoritmo"></a>

## 10. Algoritmo di costruzione da una lista parziale

Si applicano i vincoli operativi di (19a) alle proposte complete. Il sistema tiene separati il recupero delle candidate, l’ottimizzazione dell’approssimazione (19) e la valutazione delle liste complete con (12). Il primo stadio può perdere una carta essenziale. Il secondo può scegliere combinazioni difficili da eseguire. Il terzo dipende dalla fedeltà della simulazione. Registrare per ogni carta lo stadio e il motivo dell’eventuale esclusione.

### 10.1 Strategie alternative

Estrarre dai comandanti e dalle carte bloccate sia gli eventi prodotti sia quelli utilizzabili. Per ogni famiglia di eventi cercare fonti, beneficiari e coperture mancanti. Per Liesa si possono generare ipotesi distinte basate su perdita di vita al lancio delle magie, guadagno di vita, sacrifici o controllo. Un comandante con pochi tag riceve anche un piano generico di curva, mana, risposte e vantaggio carte.

L’insieme delle candidate è l’unione delle alternative per ruolo, dei vicini nel grafo in entrambe le direzioni, dei gruppi compatibili, delle opzioni economiche, delle terre e delle carte obbligatorie. Includere insieme i componenti mancanti di una sinergia multipla evita che una soglia individuale li scarti tutti. Popolarità e somiglianza sono canali aggiuntivi. La versione offline deve poter operare senza statistiche di popolarità.

### 10.2 Procedura

**Ingressi.** Istanza del §1, dati versionati, limiti di ricerca, criteri di successo e insiemi separati di scenari di sviluppo, selezione e verifica finale.

**Uscite.** Lista o alternative ammissibili, costo, indicatori, stato della ricerca e motivazioni delle esclusioni.

```text
COSTRUISCI(istanza, dati, limiti)
    valida comandanti, copie bloccate e regole del profilo
    fissa preferenze, vie di vittoria, assi protetti e criteri di rischio
    costruisci il catalogo ammissibile e gli indici per ruolo ed evento
    se un vincolo è già contraddittorio restituisci la contraddizione
    archivio ← insieme vuoto
    per ogni piano plausibile g, entro il tempo assegnato
        candidati ← unione dei canali del §10.1
        includi fonti, correzioni dei colori e alternative di accesso per il piano
        ripeti
            risolvi il modello intero (15)–(19) sul sottoinsieme corrente
            per ogni nuova lista completa restituita
                ricontrolla i vincoli con un validatore indipendente
                valuta le traiettorie del §12.4 sugli scenari di sviluppo
                misura colli di bottiglia, distanza strategica e vie di chiusura
                verifica le risposte e i giri improduttivi (§§8.10 e 12.6)
                separa liste ammissibili, incerte e incompatibili con (19a)
                esplora sostituzioni singole e gruppi secondo il §11
                aggiungi le liste ammissibili distinte all’archivio
            amplia i canali insufficienti o il catalogo coperto
        finché restano tempo, ampliamenti o alternative da esaminare
    se archivio vuoto distingui impossibilità provata da ricerca incompleta
    confronta i finalisti con obiettivi comuni sugli scenari di selezione
    se nessuna lista supera le verifiche restituisci vincoli critici e incertezze
    congela scelta e alternative prima della verifica indipendente
    verifica i consigli congelati con il §11.2 e riporta anche gli esiti negativi
```

Per ottenere alternative dal solutore si può imporre almeno una sostituzione rispetto a ogni lista già emessa, mediante una distanza esatta o un vincolo di esclusione. Una distanza lineare ottenuta solo tramite limiti inferiori ausiliari sul valore assoluto è adatta a imporre un massimo in (17), ma non basta a imporre un minimo. Per liste binarie di taglia fissa basta limitare l’intersezione con la lista precedente.

**Arresto e garanzie.** Fissare prima del calcolo numero massimo di piani, ampliamenti, liste, simulazioni e tempo di parete. In assenza di una soluzione sul sottoinsieme, allargare le candidate finché consentito. Soltanto una prova sul dominio completo o una contraddizione necessaria permette di dichiarare impossibilità globale. Un certificato di ottimalità del solutore riguarda esclusivamente (19) e il suo dominio. In caso di timeout conservare la migliore soluzione ammissibile già validata, indicando l’eventuale divario dal limite del solutore.

## 11. Algoritmo di aggiornamento

Un aggiornamento ha tre modalità utili. Nella sostituzione funzionale si protegge il ruolo in uscita. Nell’ottimizzazione libera si possono eliminare ruoli ridondanti. Nell’aggiornamento vincolato si preservano carte o gruppi dichiarati essenziali. Il vincolo $k$ si misura sempre rispetto alla lista iniziale, anche dopo molte iterazioni.

```text
MIGLIORA(D0, k, profilo, limiti)
    congela il profilo richiesto e i limiti di variazione rispetto a D0
    base ← D0
    se D0 viola vincoli obbligatori assegna a base una riparazione entro k, se esiste
    se non esiste una base ammissibile restituisci lo stato della ricerca
    ripeti entro i limiti
        proposte ← insieme vuoto
        per ogni gruppo rimovibile U di una o più copie considerate
            residuo ← base privata di U
            individua ruoli scoperti, costi, connessioni e minacce nel residuo
            confronta interventi su accesso, costo, mana e motori ripetibili
            genera gruppi V compatibili di uguale cardinalità
            per ogni V
                nuova ← residuo con V aggiunto
                verifica distanza da D0, copie, costo, legalità e gruppi
                se ammissibile conserva nuova e stima il beneficio preliminare
        confronta le migliori proposte con base a casualità accoppiata
        verifica con (19a) stile, rischio e risorse sulle liste complete
        se nessuna proposta ammissibile migliora il criterio arresta la ricerca locale
        base ← migliore proposta ammissibile, con spareggio deterministico
    verifica scambi individuali e gruppi secondo il §11.2, con campione indipendente
    restituisci base, differenze da D0, unità della prova e rapporto del §12.5
```

Per una ricerca ripetibile, a parità di prestazione stimata preferire minore costo, poi meno cambi e infine ordine degli identificativi. Mantenere come riferimento la lista originale se è ammissibile e nessuna modifica presenta un vantaggio sostenuto. Per una riparazione obbligatoria indicare separatamente il costo di tornare entro i vincoli.

**Controllo di coerenza.** Se il mazzo contiene *Exquisite Blood* e la si rimuove per inserire *Sanguine Bond*, il collegamento fra le due non va contato. Una carta ulteriore già presente, come *Bloodthirsty Conqueror*, può invece ripristinare la relazione. Il controllo deve verificare le identità effettive del residuo prima di attribuire il beneficio.

<a id="raccomandazioni"></a>

### 11.1 Un motore, quattro domande diverse

Ogni modalità condivide il catalogo, il controllo dei vincoli, il confronto fra liste complete e la verifica indipendente. Cambiano l’insieme delle proposte lecite e il riferimento del confronto. In costruzione e completamento, ogni confronto fra carte avviene su ipotesi complete, con i comandanti e le scelte obbligatorie invariati. Le liste temporanee sono oggetti di calcolo. La loro valutazione non comporta la creazione o il salvataggio automatico di un mazzo utente.

| Richiesta | Che cosa resta fisso | Riferimento e decisione |
|---|---|---|
| Costruzione da zero | Comandanti, budget, profilo di tavolo e preferenze | Confrontare completamenti legali di strategie plausibili con esiti comuni e dichiarare il costo di ogni scelta |
| Sostituzione | Carta uscente, eventuale funzione da conservare e fascia di prezzo o potenza | Confrontare la lista modificata con quella iniziale e le alternative sulla stessa casella |
| Completamento parziale | Multinsieme obbligatorio e posti residui | Confrontare completamenti della stessa base. Per una carta libera, costruire anche una soluzione senza quella carta a parità di budget, tempo e vincoli |
| Potenziamento | Lista iniziale, blocchi, massimo di cambi, profilo e budget | Richiedere un beneficio rispetto alla lista originale. Verificare anche i gruppi che funzionano solo con inserimenti simultanei |

Per una sostituzione economica è sensato minimizzare il costo con perdita massima tollerata $\eta$ sulla metrica primaria. Per una richiesta di riduzione di potenza, avvicinarsi alla fascia desiderata mantenendo i requisiti di giocabilità. Il rispetto di un bracket non si deduce da un numero di potenza isolato. Se il riferimento è una lista incompleta, il suo punteggio grezzo non è una base di confronto valida. Una carta obbligatoria si descrive come vincolo del giocatore, senza attribuirle un beneficio misurato se non si è potuta escludere.

### 11.2 Quale prova rende presentabile un consiglio

Si recuperano molte candidate a basso costo con il §6.2. La simulazione approfondita riguarda le finaliste. Per ogni consiglio mostrato come verificato dichiarare l’unità della prova, il riferimento e il criterio. Le metriche analitiche esatte sono sufficienti a dimostrare proprietà come il risparmio a listino o il numero di fonti. Per affermare che la carta rende il piano più affidabile occorre verificare le traiettorie corrispondenti.

Sia $[l,u]$ un intervallo valido per il cambiamento della metrica primaria, con verso positivo favorevole. Siano $\delta\ge0$ il guadagno minimo rilevante e $\eta\ge0$ la perdita tollerabile, fissati prima della verifica.

| Esito da dichiarare | Condizione, oltre ai vincoli del §9.5 |
|---|---|
| Miglioramento sostenuto dai dati | $l>\delta$ per il confronto dichiarato |
| Alternativa economica entro la tolleranza | Risparmio documentato e $l\ge-\eta$ |
| Alternativa di potenza diversa | Direzione o fascia richiesta raggiunta con le verifiche di stile e funzionamento |
| Vantaggio del gruppo | Confronto favorevole solo per l’intero gruppo provato. Esplicitare le dipendenze |
| Incerto o solo analitico | Intervallo inconcludente, esiti mancanti decisivi o sola valutazione statica. Nessuna promessa di rendimento verificato |

**Esempio.** Una sostituzione risparmia 32 € e ha intervallo di variazione della prestazione da −0,018 a +0,006. Con tolleranza 0,02 soddisfa la condizione economica, ma non dimostra un aumento di prestazione. Con tolleranza 0,01 nemmeno la prima conclusione è sostenuta. Costo, direzione e incertezza restano visibili.

Per un gruppo di due cambi usare le quattro liste di (14), se tutte ammissibili. Se la proposta congiunta funziona e i due cambi separati non funzionano, presentare una dipendenza esplicita. Per gruppi più estesi rimuovere a turno ogni modifica ripristinando lo slot originario, oppure riottimizzare sotto esclusione quando il ripristino viola un vincolo. Quest’ultimo test misura il costo dell’esclusione dopo compensazione, diverso dal contributo a lista bloccata. Non trasferire al singolo cambio l’intero beneficio del gruppo.

```text
VERIFICA_CONSIGLIO(richiesta, proposta, riferimento, scenari_riservati)
    fissa prima della verifica metrica, tolleranze, orizzonte e unità di confronto
    se la richiesta è nuova o parziale costruisci un riferimento completo alternativo
    valida entrambe le liste e i costi sullo stesso archivio datato
    per ogni finalista già congelata e ogni scenario riservato
        confronta traiettorie accoppiate e registra esiti ignoti
        rileva finestre di difesa, blocchi, azioni, costo e vie di vittoria
    calcola differenze e intervalli simultanei secondo il §12.3
    classifica l’evidenza rispetto all’obiettivo della richiesta
    restituisci vantaggi, svantaggi, dipendenze, limiti e cause dei fallimenti
```

Un esito negativo sul campione riservato va pubblicato come tale. Se si riparte dalla ricerca usando questa informazione, occorre un nuovo campione indipendente per la verifica successiva. Un timeout lascia eventualmente una graduatoria preliminare e i risultati già verificati, con etichette diverse.

<a id="simulazione"></a>

## 12. Simulazione e incertezza

### 12.1 Che cosa simulare

Una simulazione minima esplicita mano iniziale, mulligan, ordine delle pescate, disponibilità di mana colorato, terre tappate, costi alternativi, azioni consentite, priorità di gioco della politica e condizioni di arresto. Ogni partita ha un limite di turni e passi interni. Una simulazione senza avversari attivi, o *goldfish*, misura soprattutto lo sviluppo autonomo.

| Scenario proposto | Intervento definito prima della prova | Esito osservabile |
|---|---|---|
| Sviluppo autonomo | Nessuna interazione avversaria | Turno di sviluppo e risorse inutilizzate |
| Comandante rimosso | Prima rimozione legale dopo la sua entrata, se possibile | Tempo di ripresa e costo del rilancio |
| Rimozione globale | Distruzione delle creature al turno prestabilito, applicando protezioni | Capacità ricostruita dopo due turni |
| Minaccia avversaria | Una minaccia definita con finestra di risposta nota | Risposta valida e mana disponibile |
| Tavolo attivo | Sequenza versionata di lanci, morti e attacchi avversari | Dipendenza dagli eventi esterni |

Se una carta richiede un meccanismo non simulato, registrare la partita come parzialmente valutata. Per un indicatore binario con $v$ successi certi, $u$ esiti ignoti e $m$ prove totali, il tasso compatibile con i dati è fra $v/m$ e $(v+u)/m$ prima dell’incertezza di campionamento. Con 60 successi e 10 ignoti su 100 prove l’intervallo di identificazione è 60–70%. Ignorare le dieci prove altererebbe il denominatore.

### 12.2 Confronto accoppiato

Per due liste fissate $D'$ e $D$, abbinare la replica $j$ al medesimo scenario e alle medesime sorgenti casuali esterne. Per esempio, assegnare alle copie condivise le stesse chiavi casuali indipendenti e ordinare le chiavi per ottenere una permutazione uniforme di ciascuna lista. Mantenere flussi separati per mischiate successive, bersagli e avversari. Lo stesso seme iniziale non garantisce lo stesso accoppiamento dopo decisioni divergenti.

Per confrontare il rendimento medio, dati $m$ esiti accoppiati indipendenti fra repliche, poniamo

$$
Z_j=Y_g(D',s_j,\omega_j)-Y_g(D,s_j,\omega_j),\qquad
\widehat\Delta=\frac1m\sum_{j=1}^m Z_j .
\tag{20}
$$

Quando gli scenari sono estratti secondo $\pi$, la media stima la differenza del termine medio di (12). Per la componente di minimo occorre stimare separatamente ogni scenario. La varianza della differenza è $\operatorname{Var}(Y')+\operatorname{Var}(Y)-2\operatorname{Cov}(Y',Y)$. L’accoppiamento aiuta se la covarianza è positiva. È utile controllarla invece di assumere una riduzione garantita.

### 12.3 Garanzia conservativa

Per esiti $Y$ in $[0,1]$ si ha $Z_j\in[-1,1]$. Dalla disuguaglianza di Hoeffding [6], per un confronto fissato e un campione di dimensione fissata,

$$
\Pr\!\left(|\widehat\Delta-\mathbb E Z|\ge\epsilon\right)
\le 2\exp(-m\epsilon^2/2),
\qquad
\epsilon_\alpha=\sqrt{\frac{2\log(2/\alpha)}{m}} .
\tag{21}
$$

Con $m=10\,000$ e $\alpha=0{,}05$ la semilarghezza è 0,02716, circa 2,72 punti percentuali su un indicatore binario. Un vantaggio stimato di 0,020 non supera questa soglia conservativa. Un vantaggio di 0,040 ha limite inferiore circa 0,01284. Questi sono esempi numerici, non prestazioni osservate di Liesa.

Per confrontare il criterio robusto con $S$ scenari e due liste, costruire intervalli simultanei sulle $2S$ medie, assegnando errore $\alpha/(2S)$ a ciascuna. Inserire gli estremi inferiori e superiori in (12), che è monotona in ciascuna media. Sottrarre il limite superiore della lista originaria dal limite inferiore della proposta per ottenere un limite inferiore sul miglioramento. Una verifica simultanea su più confronti richiede di ripartire ulteriormente il livello di errore.

**Rischio di selezione.** Se cento confronti indipendenti sotto ipotesi nulla producessero ciascuno un falso positivo con probabilità 0,05, la probabilità di almeno uno sarebbe $1-0{,}95^{100}\simeq99{,}41\%$. È un controesempio all’uso ripetuto e indiscriminato della stessa soglia. Selezionare sui dati di sviluppo, bloccare la decisione e verificare su un campione nuovo. Non interrompere liberamente le repliche appena il risultato diventa favorevole. L’intervallo quantifica il rumore casuale del modello, non i suoi errori di rappresentazione.

### 12.4 Procedura per la verifica temporale

**Ingressi.** Lista completa, piano, politica di gioco, scenario, seme e limiti. La politica conosce solo l’informazione disponibile al giocatore nella finestra corrente. Le carte future del grimorio e le scelte future degli avversari restano nascoste. Si eseguono le transizioni in ordine, con un registro che collega costi, risultati e sorgenti.

```text
VALUTA_TRAIETTORIA(lista, piano, scenario, seme, T)
    inizializza zone, vita, mano, mulligan e stato dei comandanti
    per ogni finestra fino a fine partita o al limite T
        applica eventi dovuti, scadenze, permanenti pronti e pescate
        aggiorna le opzioni accessibili dalla mano e dalle altre zone
        genera azioni rilevanti e l’opzione di attendere
        per ogni azione considerata
            enumera modi di pagamento, costi aggiuntivi e scelte alternative
            verifica fonti compatibili e risorse senza doppio impiego
            registra accesso, fattibilità e cause di eventuale blocco
        scegli con la politica fissata, includendo il valore dell’attesa
        paga i costi della scelta e aggiorna subito lo stato
        gestisci priorità, pila, risposte e bersagli secondo i §§3.8 e 12.6
        aggiorna la continuità del turno e del giro secondo il §8.10
        dopo ogni passaggio verifica eliminazioni e fine partita
        aggiorna il registro di vita, mana, zone, azioni ed esiti
        se un effetto decisivo è sconosciuto segnala l’esito indeterminato
    restituisci eventi A, F, E, H per via, esiti comuni e indicatori di stile
```

La procedura è una specifica del simulatore, non una sostituzione delle Comprehensive Rules. Il motore deve rispettare anche le finestre di priorità e le azioni generate durante la risoluzione. Una politica che spende tutto il mana ogni turno può penalizzare artificialmente il controllo. Una che conserva sempre una risposta può penalizzare l’aggressione. Confrontare politiche dichiarate, prevedendo almeno un controllo di sensibilità con priorità diverse.

**Costo computazionale.** Per una modalità fissata con $r$ requisiti unitari e $a$ archi compatibili, un algoritmo di cammini aumentanti che tenta un abbinamento per requisito costa al più $O(ra)$ sulle liste di adiacenza, oltre alla preparazione dei nodi. Il numero di modalità della sequenza può invece crescere esponenzialmente. Un limite di esplorazione esaurito produce uno stato non risolto, distinto dall’impossibilità provata. Memorizzare gli stati equivalenti solo quando risorse, vincoli e storia rilevante coincidono.

### 12.5 Rapporto di una sostituzione

Per ogni aggiornamento, mostrare il delta fra liste su scenari accoppiati. Il rapporto deve rispondere alle seguenti domande.

| Domanda | Evidenza da riportare |
|---|---|
| Quanto spesso si trova la carta in tempo? | Accesso entro la scadenza, per zona e per via |
| Quanto spesso, avendola, si può pagare? | Fattibilità condizionata e numero di prove con accesso |
| Che cosa impedisce di sfruttarla? | Colore mancante, costo di attivazione, vita, tempo, bersaglio, scelta di attendere o risposta avversaria |
| Quale altra azione si sacrifica? | Cambiamenti nelle sequenze eseguibili e nelle risposte disponibili |
| La difesa ha funzionato? | Minaccia, bersaglio, finestra, risorsa salvata, costo e vulnerabilità rimaste |
| Quanti giri sono stati persi? | Inattività forzata, riserve, azioni effettive e sequenze consecutive |
| Qual è l’unità della prova? | Carta, gruppo o completamento alternativo, con riferimento e incertezza |
| La pescata aggiunta serve? | Carte nette, finestre sbloccate, carte rimaste inutilizzate e conseguenze degli eventi di pesca |
| Il piano resta quello richiesto? | Assi protetti, distanza, fasce, incertezza e vie di vittoria osservate |
| Ne vale la pena? | Variazione dell’utilità, costo in euro, robustezza, esiti ignoti e affidabilità statistica |

<a id="finestre"></a>

### 12.6 Azioni offensive, difensive e risposte multiplayer

Il ruolo di un’azione dipende dall’obiettivo locale. Una rimozione può salvare da un attacco, liberare la strada a un attaccante o interrompere una combo. Un istantaneo di pescata può impiegare alla fine del turno precedente il mana tenuto libero per una risposta. Un permanente con lampo può sviluppare il campo o modificare la legalità di un bersaglio in pila. Si annotano le funzioni esercitate, ma si consuma la carta una sola volta.

| Finestra | Linee da confrontare | Risultato da registrare |
|---|---|---|
| Prima del lancio del comandante | Accelerare, preparare una protezione, aspettare | Ritardo, risorse residue e rischio di neutralizzazione in pila |
| Dopo la risoluzione e prima che Equip si risolva | Rispondere, lasciar risolvere, usare una difesa alternativa | Permanenza effettiva, vita e mana spesi |
| Prima del combattimento o dopo i blocchi | Rimuovere una minaccia, potenziare, proteggere, passare | Danni, scambi e sviluppo preservato |
| Durante il turno avversario | Interrompere una magia, un’abilità o una sequenza, conservare la risposta | Perdita evitata, bersagli rimasti e minacce successive |
| Ultima finestra utile prima di stappare | Spendere il mana residuo, tenere una risposta o attendere | Carte o permanenti acquisiti e rischi rimasti |

Una sola carta di risposta con due bersagli alternativi non neutralizza automaticamente due minacce. Simulare almeno scenari con una rimozione mirata, una risposta alla difesa, un effetto globale, un sacrificio, una minaccia da interrompere e un giro senza minaccia. Variare avversario attivo, ordine dei posti, turni, risorse aperte, priorità dei bersagli e politiche. Un tavolo può scegliere un altro bersaglio se la prima creatura è protetta. Separare le prove a minaccia imposta, utili per misurare la copertura, dalle prove adattive, utili per misurare il risultato del mazzo. La frequenza storica delle carte giocate non fornisce direttamente la probabilità di essere bersagliati.

**Valore dell’attesa.** Al quinto turno cinque mana possono bastare per il comandante ma non per un’ulteriore difesa da un mana. Confrontare il lancio ora e il rinvio, includendo il rischio di non trovare la sesta fonte, la pressione persa, i possibili inneschi degli avversari e il costo del rilancio. Una stima finita per azione si ottiene con simulazioni dalla stessa informazione visibile $I_t$.

$$
\widehat V_T(a\mid I_t)=\frac{1}{m}\sum_{h=1}^m Y_g(D,s_h,\omega_h\mid a,\pi_{\rm seguito}).
\tag{21a}
$$

Le $m$ continuazioni campionano stati nascosti e azioni degli avversari compatibili con le informazioni del giocatore. La politica $\pi_{\rm seguito}$ decide dopo la prima azione. Non si può scegliere a posteriori l’azione migliore conoscendo la pescata futura di ogni replica. Con esiti medi ipotetici 0,58 per il lancio immediato e 0,62 per l’attesa, il vantaggio stimato è 0,04 per quest’ultima. Valutare la politica prescelta su altre repliche. Limitare la profondità e il numero di ramificazioni, misurando la sensibilità a tali limiti.

```text
FINESTRA(stato, giocatore_con_priorità, piano)
    acquisisci solo l’informazione visibile alla politica
    genera azioni legali, inclusa la scelta di passare
    per ogni risposta controlla bersaglio, controllore, costo e tempo
    scegli l’azione secondo la politica, senza anticipare carte nascoste
    se tutti passano di seguito
        se la pila è vuota avanza alla finestra successiva
        altrimenti risolvi la cima dopo la verifica dei bersagli
    altrimenti aggiorna stato, pila, passaggi consecutivi e priorità
    prima della nuova priorità tratta azioni di stato e inneschi dovuti
    registra se l’esito utile si è ottenuto e quale opzione è stata consumata
```

Lo pseudocodice riassume i casi coperti dal §3.8. Non è un interprete integrale delle regole. Servono un limite di passi, un esito indeterminato per i comportamenti non supportati e un registro diagnostico per distinguere una risposta illegale, una risposta inefficace e una scelta strategica di passare.

## 13. Complessità e fattibilità locale

Siano $M$ il numero di carte del catalogo, $d$ i tag, $z$ le associazioni uniche, $c$ le candidate, $h$ le relazioni materializzate, $L$ le liste simulate, $m$ le repliche per lista e $A_T$ il costo medio di una traiettoria fino all’orizzonte.

| Operazione | Costo indicativo | Condizione |
|---|---|---|
| Matrice densa | $O(Md)$ spazio | Tutti gli assi allocati |
| Matrice sparsa per righe | $O(M+z)$ spazio | Tag deduplicati |
| Somma dei vettori del mazzo | $O(z_D)$ tempo | $z_D$ associazioni nella lista |
| Prodotto con tutte le candidate | $O(z_C+c)$ tempo | $z_C$ associazioni nelle candidate, accesso costante al centroide |
| Ordinamento completo | $O(c\log c)$ tempo | In alternativa, primi $k'$ con una coda di dimensione $k'$ |
| Costruzione degli archi | Proporzionale alle coppie prodotte dagli indici | Può raggiungere $O(M^2)$ per eventi comuni |
| Scambio singolo esaustivo | $O(Nc)$ proposte | Escluso il costo per valutare ogni proposta |
| Gruppi di taglia $a$ | Al più $\binom Na\binom ca$ proposte su identità distinte | Crescita combinatoria |
| Simulazione | $O(LmA_T)$ tempo | Limiti espliciti su passi, stati e ripetizioni |

Gli indici evento → produttori ed evento → beneficiari permettono di generare solo le coppie pertinenti. Archi relativi ad abilità diverse possono condividere una coppia di carte. Lo spazio del grafo già costruito è $O(M+h)$, oltre ai dati delle abilità. Una modifica locale aggiorna i conteggi e le relazioni incidenti. Le simulazioni che dipendono da tutto il mazzo richiedono una nuova valutazione.

**Misura di spazio teorico.** Con $M=32\,654$, $d=4\,611$ e $z=218\,275$ la densità è $100z/(Md)=0{,}14497\%$. Una matrice densa a 32 bit occupa $4Md/2^{20}=574{,}37$ MiB. Una matrice CSR con valori e indici a 32 bit e puntatori di riga a 32 bit occupa $(8z+4(M+1))/2^{20}=1{,}79$ MiB. Sono esclusi dizionari, oggetti del linguaggio, indici inversi e dati Oracle.

**Limite algoritmico.** La versione generalizzata con numero di slot variabile contiene lo zaino 0–1. Per ogni oggetto creare una carta con costo e valore uguali ai suoi, aggiungere riempitivi gratuiti a valore zero e fissare tanti slot quanti oggetti. Ogni sottoinsieme compatibile con il budget si completa con riempitivi e conserva il valore. Questo spiega la difficoltà del problema generalizzato. Per il formato fisso a 99 slot il numero di candidate resta comunque decisivo. Nessuna misura di velocità del coseno costituisce una garanzia per il solutore o per l’intera interfaccia.

<a id="esperimenti"></a>

## 14. Risultati su Oracle, tre liste Commander e due profili di minaccia

### 14.1 Campione e metodo

Si usano i file Oracle Cards e Oracle Tags di Scryfall [3–4], identificati nell’appendice A. I tag sono annotazioni della comunità. Un collegamento a un tag non ha lo stesso valore normativo del testo Oracle.

| Passaggio | Conteggio |
|---|---:|
| Identità Oracle con legalità Commander uguale a `legal` | 32.654 |
| Tag distinti nel catalogo | 4.611 |
| Associazioni dirette uniche fra tag e carte legali | 218.275 |
| Carte legali senza tag diretti | 196 |
| Carte legali con un solo tag diretto | 500 |
| Identità nei colori bianco, nero o incolore, escluse le terre sulla faccia principale | 12.488 |
| Carte fisiche nella lista, incluso il comandante | 100 |
| Identità distinte nella lista | 86 |
| Identità della lista nel campione filtrato, incluso il comandante | 68 |
| Candidate esterne alla lista | 12.420 |

Il filtro conserva le carte con identità di colore contenuta in $\{W,B\}$ e senza la sottostringa `Land` nella parte della riga del tipo prima di ` // `. È una convenzione di campionamento. Non esclude una carta che è terra soltanto sul retro. Non sono stati imposti prezzo, bracket o disponibilità sul mercato in questi esperimenti.

La posizione è uno più il numero di punteggi maggiori di quello in esame di oltre $10^{-10}$. La numerosità della parità include la carta stessa. Le cifre stampate sono arrotondate dopo il confronto.

### 14.2 Esperimento A — Recupero fra singole carte

Per ogni riferimento si esclude solo il riferimento stesso e si confrontano le altre 12.487 identità. La variante gerarchica aggiunge ricorsivamente tutti i tag antenati, contando ogni tag una volta.

| Riferimento | Candidata | Coseno diretto | Posizione diretta | Carte a pari merito | Posizione con antenati |
|---|---|---:|---:|---:|---:|
| Exquisite Blood | Bloodthirsty Conqueror | 0,8660 | 1 | 1 | 1 |
| Exquisite Blood | Sanguine Bond | 0,2887 | 489 | 378 | 1.391 |
| Soul Warden | Soul’s Attendant | 0,8660 | 1 | 1 | 1 |
| Soul Warden | Dawn of Hope | 0,1768 | 1.923 | 339 | 1.198 |
| Sanguine Bond | Vito, Thorn of the Dusk Rose | 0,6667 | 4 | 1 | 4 |
| Liesa, Shroud of Dusk | Exquisite Blood | 0,1741 | 757 | 228 | 95 |
| Intangible Virtue | Raise the Alarm | 0,0000 | 722 | 11.766 | 871 |

**Calcolo controllabile.** *Exquisite Blood* ha tre tag diretti, *Bloodthirsty Conqueror* quattro e tutti e tre i primi sono comuni. Si ottiene $3/\sqrt{12}=0{,}866025$. *Sanguine Bond* ha quattro tag, di cui soltanto `triggered-ability` in comune, dunque $1/\sqrt{12}=0{,}288675$. L’espansione porta la coppia rispettivamente a quattro e cinque tag con una sola intersezione, quindi $1/\sqrt{20}=0{,}223607$.

Per *Intangible Virtue* il rango 722 di *Raise the Alarm* è l’inizio di un blocco di 11.766 punteggi nulli. La posizione da sola può far sembrare informativo un risultato privo di capacità discriminante. L’aggiunta degli antenati migliora il caso di Liesa e peggiora quello della combo. Non emerge un effetto uniforme.

### 14.3 Esperimento B — Sostituzione nella lista Liesa

Si elimina ogni volta una delle 68 identità del riferimento, si sommano i vettori binari delle 67 rimaste e si valutano le 12.420 identità esterne alla lista originale. La carta rimossa resta esclusa dalle candidate. I vettori non sono normalizzati singolarmente prima della somma. Il comandante ha lo stesso peso di ogni altra identità.

| Uscente | Candidata | $R$ | $A$ | Rango per ruolo | Rango per centroide | Parità al centroide |
|---|---|---:|---:|---:|---:|---:|
| Exquisite Blood | Bloodthirsty Conqueror | 0,8660 | 0,2887 | 1 | 1.436 | 43 |
| Sanguine Bond | Defiant Bloodlord | 0,8944 | 0,3458 | 1 | 501 | 24 |
| Blood Artist | Vengeful Bloodwitch | 0,7500 | 0,2356 | 1 | 3.044 | 82 |
| Wrath of God | Day of Judgment | 0,8944 | 0,2250 | 2 | 3.531 | 56 |

Le coppie sono state selezionate come casi diagnostici. *Vengeful Bloodwitch* non osserva le morti delle creature avversarie come fa *Blood Artist*. *Day of Judgment* differisce da *Wrath of God* rispetto alla rigenerazione. Le somiglianze non rendono le carte intercambiabili in tutti gli scenari.

### 14.4 Esperimento C — Sensibilità al peso del centroide

Si ricalcola (5) per sei valori di $w$. Le colonne riportano i ranghi, non i punteggi.

| Candidata | 0 | 0,25 | 0,50 | 0,75 | 0,90 | 1 |
|---|---:|---:|---:|---:|---:|---:|
| Bloodthirsty Conqueror | 1 | 1 | 1 | 11 | 296 | 1.436 |
| Defiant Bloodlord | 1 | 1 | 1 | 2 | 84 | 501 |
| Vengeful Bloodwitch | 1 | 1 | 3 | 80 | 1.017 | 3.044 |
| Day of Judgment | 2 | 2 | 1 | 37 | 984 | 3.531 |

Per *Bloodthirsty Conqueror* a $w=0{,}75$ si ottiene $0{,}25\cdot0{,}866025+0{,}75\cdot0{,}288675\simeq0{,}433013$. Dieci candidate hanno un valore superiore e due condividono il suo punteggio, inclusa la candidata.

Ogni punteggio varia linearmente con $w$, ma il rango cambia a gradini. Per due candidate con differenze $\delta_R$ e $\delta_A$ fra i rispettivi punteggi, l’ordine può invertirsi a $w^*=\delta_R/(\delta_R-\delta_A)$ se il denominatore è diverso da zero e la soglia è interna all’intervallo. Quando molte carte hanno valori vicini, piccole variazioni dei pesi possono quindi cambiare l’insieme mostrato all’utente.

### 14.5 Esperimento D — Tempo di recupero

La prima esplorazione, con 20 ripetizioni a caldo, aveva rilevato mediane di 22,83 ms sui tag diretti e 27,16 ms sui tag espansi. Per la presente replica è stato fissato il protocollo seguente. I dati sono già in memoria, l’espansione degli antenati è già calcolata e la lista è intatta. Si ricostruisce il centroide delle 68 identità, si calcolano i 12.420 coseni e si ordinano tutti i risultati per punteggio decrescente e Oracle ID crescente. Dopo una prova di riscaldamento si misurano 31 ripetizioni con orologio monotono ad alta risoluzione. Ambiente Windows ARM64, CPython 3.12.10, singolo processo.

| Variante | Minimo | Mediana | 95º percentile empirico | Massimo |
|---|---:|---:|---:|---:|
| Tag diretti | 22,42 ms | 27,56 ms | 33,89 ms | 34,39 ms |
| Inclusi gli antenati | 29,33 ms | 34,92 ms | 41,35 ms | 41,64 ms |

Il percentile usa il 30º valore ordinato su 31. Le due serie non costituiscono un confronto controllato fra versioni. Non si misurano caricamento, prezzi, solutore, simulazione, GUI o peggior caso su altri computer. La misura sostiene la fattibilità del solo recupero locale sul campione osservato.

### 14.6 Portata dei risultati A–D

I tempi e le classifiche A–D si riferiscono al recupero vettoriale della versione 1.0. I nuovi calcoli sui costi dei §§7.6–7.7 usano modelli combinatori espliciti. La valutazione temporale delle risorse del §12.4 e le preferenze di stile del §8.6 sono proposte da sottoporre alle prove del §15.3.

Le classifiche descrivono l’intero insieme filtrato per queste coppie, scelte intenzionalmente. Non stimano la precisione media su tutti i comandanti. Per stimare quest’ultima occorrono un campione indipendente e giudizi di rilevanza distinti per sostituibilità e complementarità. Nessuna prova del §14 ha confrontato tassi di vittoria reali.

<a id="tremazzi"></a>

### 14.7 Esperimento E — Tre liste e tre profili di interazione

**Misura replicata il 19 dicembre 2026.** Si confrontano la lista Liesa dell’appendice A e due liste ufficiali *Wilds of Eldraine* [14]. *Virtue and Valor* incentiva Aure e combattimento con Ellivere. *Fae Dominion* offre molte azioni in turni avversari con Tegwyll. Il test esamina la disponibilità potenziale di azioni rapide. Non misura quante risposte siano effettivamente valide.

Escludere il comandante da ciascuna lista. Una copia appartiene all’insieme rapido se la sua riga di tipo Oracle contiene `Instant` in almeno una faccia o se `Flash` appartiene alle sue parole chiave. Contare l’unione una sola volta. Per $K_f$ copie fra le 99 e dieci carte osservate casualmente, la probabilità è $1-\binom{99-K_f}{10}/\binom{99}{10}$.

| Lista e comandante | Terre sul fronte | Instant su almeno una faccia | Flash | Unione $K_f$ | Almeno una nelle prime 10 |
|---|---:|---:|---:|---:|---:|
| Virtue and Valor — Ellivere | 39 | 2 | 1 | 3 | 27,60% |
| Liesa, Shroud of Dusk | 32 | 10 | 1 | 11 | 71,03% |
| Fae Dominion — Tegwyll | 39 | 21 | 8 | 28 | 97,04% |

*Brazen Borrower* ha lampo e un’Avventura istantaneo, perciò la somma 21 + 8 sovrastima l’unione di una copia. Considerando soltanto il fronte si troverebbero 17 istantanei in *Fae Dominion*. Il denominatore di questa misura è il grimorio intero, distinto dalla quota di interazioni rapide del programma, calcolata sulle sole carte interattive (§17.2).

**Controllo dei falsi negativi.** *Timely Ward* può essere lanciata come se avesse lampo se bersaglia un comandante. *Tegwyll’s Scouring* richiede, per il permesso analogo, di tappare tre creature stappate con volare controllate dal giocatore oltre agli altri costi. Nessuna delle due entra nell’unione di base. Includendole come opportunità condizionali si sale rispettivamente a quattro e 29 copie, ossia 35,14% e 97,45% di vederne almeno una. Queste percentuali non verificano il predicato di lancio. Persino un istantaneo già in mano può mancare di mana, bersagli o utilità.

**Conclusione limitata.** Due liste da 39 terre hanno profili di tempo profondamente diversi. Un limite universale sugli istantanei o sulle magie nel turno proprio rischierebbe di favorirne una per costruzione. Per stabilire quale lista mantenga meglio la continuità del §8.10 occorre un test temporale, che qui non è stato eseguito.

### 14.8 Esperimento F — Quando due protezioni simili sono troppe?

**Modello esatto ridotto.** Fissiamo due slot difensivi in una lista con 99 carte e comandante già operativo. A comprende *Swiftfoot Boots* e *Lightning Greaves*. B comprende *Swiftfoot Boots* e *Flawless Maneuver*. Le altre 97 carte sono identiche e, per isolare il confronto, non contribuiscono alla difesa considerata. Si vedono dodici carte uniformemente senza reinserimento. Se è stato trovato un Equipaggiamento si è già potuto assegnarlo senza interferenze. Una *Flawless Maneuver* trovata rimane in mano e si può risolvere in tempo. Il giocatore sopravvive a eventuali inneschi. Il comandante è l’oggetto da preservare.

Si verifica una sola fra due minacce esterne, indipendente dal campione. Con probabilità $p$ arriva un esilio mirato avversario. Con probabilità $1-p$ arriva una distruzione globale. Si misura la probabilità di avere una difesa che preservi il comandante contro quella richiesta, inclusi i casi in cui un bersaglio protetto impedisce già il lancio contro di lui.

La probabilità di vedere una particolare difesa è $q_1=12/99=12{,}1212\%$. Quella di vederne almeno una fra due è $q_2=1-\binom{97}{12}/\binom{99}{12}=22{,}8819\%$. In A entrambe coprono l’esilio mirato e nessuna la distruzione globale. In B ciascuna copre una sola delle due minacce.

$$
S_A(p)=p\,q_2,\qquad
S_B(p)=p\,q_1+(1-p)q_1=q_1,\qquad
S_A>S_B\iff p>\frac{q_1}{q_2}\simeq0{,}5297 .
\tag{21b}
$$

| Quota di esilio mirato $p$ | A, due Equipaggiamenti | B, difese diverse | Migliore nel modello |
|---:|---:|---:|---|
| 35% | 8,01% | 12,12% | B |
| 75% | 17,16% | 12,12% | A |

La soglia è interna a questo esempio. Non è una percentuale stimata del metagame. Una rimozione in risposta a Equip, l’esilio globale, un effetto di sacrificio, una seconda minaccia, il valore della rapidità e i conflitti di velo cambiano la decisione. Se la minaccia arriva prima di poter equipaggiare, A può perdere tutta la copertura considerata. Questo controesempio spiega perché non si possono rendere obbligatori i due Equipaggiamenti per ogni comandante.

<a id="falsificazione"></a>

## 15. Controtesi e protocollo di falsificazione

### 15.1 Obiezioni da prendere sul serio

| Controtesi | Esperimento che può sostenerla | Conseguenza per il progetto |
|---|---|---|
| Il coseno basta per sostituzioni semplici | Confrontare alternative a parità di funzione, costo e condizioni | Usare il metodo più economico se il grafo non migliora i risultati |
| La popolarità incorpora esperienza che il modello ignora | Confrontare su comandanti e date non usati nella taratura | Conservare il segnale collaborativo dove dimostra vantaggi |
| Il grafo premia troppi legami senza rendimento | Misurare quante interazioni previste risultano eseguibili | Ridurre il peso degli archi teorici |
| Le simulazioni favoriscono le carte meglio interpretate | Separare gli esiti per copertura semantica e analizzare gli ignoti | Sospendere la classifica se dipende dagli esiti mancanti |
| L’ottimizzatore sfrutta difetti della politica simulata | Cambiare politica, turni d’intervento e comportamento del tavolo | Ridimensionare le conclusioni se la graduatoria si inverte |
| Il filtro iniziale scarta i pezzi decisivi | Confrontare catalogo ridotto e completo su istanze piccole | Ampliare il recupero prima di aumentare la precisione del solutore |
| Un approccio più complesso costa troppo | Confrontare qualità a tempo uguale e tempo a qualità uguale | Eliminare le componenti dominate |

### 15.2 Benchmark proposto, non ancora eseguito

Fissare dati, budget, regole, dotazione di carte, combinazioni di comandanti e limiti di calcolo prima dell’esperimento. Separare i comandanti di taratura da quelli di valutazione. Una prima matrice di prova può includere Liesa, Krenko, Muldrotha, Yuriko, Atraxa e Isshin, specificando per ognuno l’Oracle ID della versione esatta. Incrociare più budget, profili di tavolo e tre ingressi, dal solo comandante alla lista parziale fino al mazzo da aggiornare.

| Modello | Metodo da confrontare |
|---|---|
| A | Popolarità contestuale su dati locali datati |
| B | Coseno dei ruoli e centroide |
| C | Formula pesata con popolarità, costo e penalità fissati in sviluppo |
| D | Grafo, gruppi e ottimizzazione intera |
| E | D con simulazione, ricerca locale e verifica indipendente |

Per rendere confrontabili i metodi, usare lo stesso validatore, gli stessi prezzi, le stesse carte bloccate e un valutatore finale comune. Per la generazione da zero dichiarare come B e C inizializzano il riferimento, per esempio con il comandante e la lista obbligatoria. Dove manca il segnale di popolarità, riportare il dato mancante e ripetere il confronto sui casi coperti. Non imputare a una carta appena pubblicata una bocciatura della comunità.

**Misure di recupero.** Costruire due insiemi di giudizi indipendenti, uno per alternative funzionali e uno per complementi. Misurare per ciascuna domanda il richiamo nei primi $k'$ risultati, pari alla quota delle alternative giudicate rilevanti che vengono recuperate. Per esempio, tre su cinque equivalgono a 0,60. Dichiarare i casi privi di etichette e l’effetto delle parità al confine.

**Misure di lista.** Pubblicare legalità, costo, quota di istanze risolte, percentuale di esiti ignoti, accesso ai colori, prestazioni per scenario, velocità, memoria e sensibilità ai pesi. Riportare anche gli insuccessi. Le repliche di uno stesso mazzo stimano il rumore di quel caso, non la varietà dei comandanti. Aggregare prima per istanza e poi per comandante.

**Decisione.** Fissare prima del test metrica primaria, soglia pratica $\delta$ e livello di errore. Il modello E giustifica il costo aggiuntivo rispetto a D solo se il vantaggio supera $\delta$ con l’incertezza prevista, rispetta i vincoli e rientra nel tempo assegnato. In assenza di differenza conclusiva dichiarare l’incertezza. Una conferma sul simulatore richiede ulteriore validazione su partite o valutazioni umane indipendenti prima di promettere una percentuale di vittoria.

### 15.3 Prove specifiche per risorse e stile

La validazione deve distinguere i benefici dovuti alla rappresentazione da quelli dovuti a un maggiore tempo di calcolo. Sullo stesso insieme di liste e con gli stessi scenari, confrontare progressivamente il valore di mana, la stima marginale per colore, l’assegnazione congiunta delle fonti e la simulazione temporale. Separatamente, confrontare ricerca libera e ricerca con assi di stile protetti. Contabilizzare in entrambi i casi anche il costo di opportunità della carta rimossa.

| Ipotesi sotto esame | Prova avversa | Criterio di fallimento |
|---|---|---|
| Una carta costosa migliora il mazzo perché è molto sinergica | Ricostruire gli stessi turni con una carta più economica oppure con un acceleratore | Il guadagno teorico scompare quando si contano le finestre reali |
| Più pescata è sempre utile | Inserire una fonte di pescata per volta in una lista limitata dal mana | Aumentano le carte viste, ma peggiorano le sequenze utili o le chiusure |
| Un motore passivo è sempre preferibile | Ridurre i lanci avversari o aumentare la frequenza dei pagamenti contro *Esper Sentinel* | Si inverte la convenienza rispetto alla pescata autonoma |
| Pagare vita equivale a ridurre mana | Accoppiare scenari a vita alta e bassa, con e senza possibilità di guadagno | Il sistema propone una linea che elimina il giocatore prima del beneficio |
| Il comandante determina da solo il piano | Usare lo stesso comandante con due liste parziali orientate a strategie differenti | Il sistema forza le stesse scelte ignorando carte bloccate e obiettivi |
| Il vincolo di stile protegge l’identità | Migliorare le fonti di colore senza cambiare la via di chiusura, poi cambiare la via mantenendo la curva | La prima modifica è respinta senza motivo o la seconda sfugge al controllo |
| Le combo sono indispensabili | Includere liste che vincono per combattimento o logoramento | Un successo osservato viene ignorato perché non è stata assemblata una combo |

La verifica completa di queste ipotesi è futura. I §§7.6–7.7 contengono calcoli esatti su modelli ridotti, mentre i tassi ipotetici dei §§7.5, 8.6 e 9.5 servono a rendere replicabili le decisioni di esempio.

### 15.4 Prove avverse per difesa e continuità

Usare almeno una strategia proattiva di combattimento, una reattiva e una a valore passivo. Ripetere le quattro richieste del §11.1 su comandanti tenuti fuori dalla taratura. Variare tipo e istante della minaccia separatamente dal numero delle minacce. Confrontare prima a risorse fissate, poi con mani e costi realistici. Per ogni lista pubblicare il tasso di risposta legale, il tasso di difesa riuscita, i casi in cui non si è presentata alcuna minaccia, il tempo di ripresa e la continuità nelle due scale temporali.

Si confuta il vantaggio del nuovo criterio se aumenta il numero di azioni ma peggiorano gli esiti comuni, se una protezione inefficace riceve credito solo perché presente o se la graduatoria dipende dai casi sconosciuti. Ripetere il confronto rimuovendo a turno la matrice di difesa, la politica di attesa e il vincolo di stile, mantenendo lo stesso limite di calcolo. Le tabelle del §14.7 non sostituiscono questo benchmark.

## 16. Estensione a carte e meccaniche future

Separare il catalogo Oracle dalle regole di interpretazione e dalla valutazione matematica. Aggiungere una carta che crea pedine quando un avversario guadagna vita richiede di collegare un evento di guadagno, il predicato «avversario» e un’azione di creazione già noti. Non occorre riservare una coordinata distinta a ogni combinazione.

Una meccanica inedita richiede invece una semantica verificata. Classificare ogni abilità come riconosciuta, parziale o sconosciuta. Conservare il testo di origine e la versione della regola applicata. Al cambio di una regola invalidare le interpretazioni e le stime dipendenti. Un cambio di listino aggiorna i vincoli economici senza alterare automaticamente la semantica.

**Test di estensione.** Congelare il classificatore a una data e valutarlo sulle espansioni successive. Misurare la copertura per abilità, i falsi riconoscimenti e il richiamo delle interazioni. Un embedding testuale opzionale può recuperare candidate sconosciute. Vincoli, negazioni, costi e compatibilità vanno comunque verificati. Il percorso di base funziona con dati locali e senza un modello linguistico a runtime.

## 17. Applicabilità a MTG.tool

La ricognizione del codice considera la revisione `dfd43e5a1dec46aa69b8c16bdc80c50da5d2b2e5`. La tabella distingue le funzioni osservate dalle estensioni suggerite. Il presente documento non modifica il programma.

| Componente | Base osservata | Estensione da verificare |
|---|---|---|
| `classify/mechanics.py` | Regole di produzione e consumo | Legare ogni effetto alla sua abilità e alle condizioni effettive |
| `metrics/synergy.py` | Mappe sparse, interazioni direzionali, saturazione e peso del comandante | Distinguere intensità, frequenza, accessibilità e risorse condivise |
| `optimize/candidates.py` | Raccolta e valutazione preliminare delle carte | Misurare il richiamo dei complementi e valutare il residuo |
| `optimize/solver.py` | Modello intero con HiGHS e opzione CP-SAT | Confrontare l’obiettivo approssimato con metriche indipendenti |
| `sim/goldfish.py` | Simulazione semplificata e indicatore di combo assemblata | Distinguere presenza, sequenza eseguibile e vittoria osservata |

### 17.1 Scostamenti rilevanti fra modello e programma

| Componente | Comportamento osservato nella revisione esaminata | Verifica proposta |
|---|---|---|
| `metrics/castability.py` | Combina probabilità marginali di colore e quantità, con un contributo stimato del ramp economico | Confrontare con (10c)–(10d) e con una politica temporale |
| `domain/parsing.py` | Attribuisce peso 0,5 a un simbolo phyrexiano per il conteggio dei requisiti | Separare la stima aggregata dalle modalità reali di pagamento |
| `sim/goldfish.py` | Usa una tassa in mana per i lanci successivi e non conserva un saldo dinamico di vita nella partita simulata | Provare la sostituzione obbligatoria di Liesa e i rischi del §3.6 |
| `sim/goldfish.py` | Approssima i motori di pesca ripetibili con un incremento configurato e i tutor con la disponibilità di pezzi chiave | Distinguere bersagli, zona di arrivo, ritardo e costo per uso |
| `metrics/playstyles.py` | Gli stili scelti dall’utente modificano pesi e obiettivi | Mantenere la scelta esplicita e controllare il comportamento risultante con (14b) |

La ricognizione descrive il codice esaminato. I risultati numerici del §7.7 non sono stati ottenuti eseguendo quel simulatore sulla lista reale. La costruzione da una lista incompleta può lavorare su ipotesi temporanee di completamento. Una lista incompleta resta un vincolo d’ingresso. Solo una proposta completa e validata è confrontabile con una versione giocabile. Le regole correnti richiedono la scelta esplicita dell’utente per ogni modifica salvata.

Per l’uso in un’applicazione desktop, la ricerca lunga deve poter restituire progresso, annullarsi e conservare l’ultima soluzione valida. Un aggiornamento del catalogo durante la ricerca non deve mescolare due versioni dei prezzi o delle regole. Il rapporto finale dovrebbe indicare cambiamenti, costo, stime con incertezza, dipendenze guadagnate o perse, dati non interpretati e versione del modello.

<a id="motore-attuale"></a>

### 17.2 Dal punteggio corrente alla verifica proposta

I numeri di questa sezione documentano la configurazione predefinita della revisione citata, verificata su `config/default.toml` e sulle funzioni in `src/mtgtool`. Non costituiscono una nuova taratura. I pesi effettivi possono dipendere dalla configurazione locale e dagli obiettivi attivi.

**La base vettoriale esiste già.** Per ciascuna meccanica $m$ il programma rappresenta intensità di produzione $p_{im}$ e di consumo $r_{im}$. Nei totali $P_m,R_m$ il comandante ha moltiplicatore 2. Per una carta già presente si toglie il suo contributo dai totali di confronto. Per una candidata esterna i totali sono quelli della lista iniziale $D_0$. Il valore grezzo è la somma sulle meccaniche di $p_{im}R_m+r_{im}P_m$ con questa convenzione. Lo si trasforma con la funzione di saturazione $h_k(x)=1-\exp(-\max(0,x)/k)$ e $k=3$. La metrica complessiva di sinergia del mazzo combina il 60% di sinergia interna e il 40% del segnale EDHREC normalizzato. Il coseno del §14 è un esperimento di confronto. Il motore attuale non ordina l’intero catalogo in base al coseno del mazzo.

**Lanciabilità e ruoli.** La stima analitica moltiplica le probabilità marginali di trovare i requisiti di colore e la quantità di mana, con un contributo approssimato dell’accelerazione. Il singolo termine ipergeometrico è esatto per il suo campione. Il prodotto può essere inesatto, come nel §7.7. Per i ruoli si sommano le quantità per intensità per radice quadrata della lanciabilità stimata, con convenzione uno per le terre. Due copie equivalenti di intensità uno e lanciabilità 0,81 contribuirebbero per 1,8 unità efficaci, se ammesse dalle regole.

**Interazione.** Indicando con $r,w,c,p$ i conteggi efficaci di rimozioni, rimozioni globali, neutralizzazioni e protezioni, e con $i$ la frazione di carte interattive rapide, il pilastro corrente vale

$$
I=100\,[0{,}40 h_8(r)+0{,}20 h_{2{,}5}(w)+0{,}15 h_4(c)+0{,}15 h_4(p)+0{,}10 i].
\tag{21c}
$$

Il denominatore di $i$ conta le copie non terra delle 99 con almeno uno dei quattro ruoli, una sola volta per copia. Il numeratore fra queste conta tipo Instant o keyword Flash. Se il denominatore è nullo, la frazione è zero. Il programma registra anche l’interazione con il cimitero nella tabella dei ruoli, senza aggiungere un quinto termine dedicato alla (21c). A parità del resto, passare da tre a quattro protezioni efficaci porta il termine di protezione da 7,91 a 9,48 punti su 100. Il guadagno di 1,57 punti non dimostra che la nuova carta salvi il comandante contro la minaccia più frequente.

**Controllo sul classificatore attuale.** Con la revisione del §17, i file di configurazione predefiniti e i dati Oracle dell’appendice A, si sono classificati in memoria alcuni casi diagnostici. Per replicare, raccogliere per ciascuna etichetta configurata le identità della sua discendenza con le esclusioni di `[tags]`, poi passare le etichette risultanti a `Classifier.classify` insieme alla carta. Sono state usate le regole e le eccezioni locali, senza corrispondenze sui sottotipi tribali. Il ruolo e l’indicatore di velocità si leggono prima della ponderazione per lanciabilità.

| Carta | Intensità PROTECTION | Velocità istantaneo rilevata | Distinzione rilevante per la difesa |
|---|---:|---|---|
| Swiftfoot Boots | 0,8 | No | Anti-malocchio dopo Equip da un mana |
| Lightning Greaves | 0,8 | No | Velo dopo Equip da zero, conflitto con i propri bersagli |
| Flawless Maneuver | 0,8 | Sì | Indistruttibile collettivo, costo alternativo se si controlla un comandante |
| Teferi’s Protection | 0,8 | Sì | I permanenti del controllore vanno fuori fase |
| Loran’s Escape | 0,8 | Sì | Una creatura o un artefatto bersaglio ottiene anti-malocchio e indistruttibile |
| Timely Ward | 0,8 | No | Il permesso di lancio istantaneo dipende dal bersaglio comandante |

Questi risultati riguardano il solo ruolo e la velocità. Le altre componenti del punteggio possono distinguere carte della stessa riga funzionale. In particolare i due Equipaggiamenti hanno sia lo stesso costo di lancio sia lo stesso contributo al ruolo, ma costi di assegnazione e vincoli di bersaglio diversi. Un controllo negativo su *Wrath of God* restituisce il ruolo BOARD_WIPE con intensità 0,9 e nessun ruolo PROTECTION. Usare soltanto gli slug diretti del §14.2 per questa replica perderebbe il collegamento fra i tag specifici e la categoria superiore di protezione.

**Potenza.** I quattro pilastri su scala 0–100 sono consistenza, efficienza, interazione e capacità di chiudere. Se valgono $C,E,I,W$, la base su scala 0–10 è $(0{,}30C+0{,}30E+0{,}15I+0{,}25W)/10$. Seguono bonus, penalità, limiti inferiori e superiori. Il pilastro di chiusura assegna attualmente peso 0,35 all’accesso alle combo, 0,25 alle chiusure, 0,25 al drain e 0,15 alla sinergia normalizzata. Non è una percentuale di vittoria. Nella proposta il contributo di una combo va giustificato in rapporto al piano e al risultato realmente eseguibile.

**Recupero e selezione.** Per le non terre il valore preliminare somma i contributi dei ruoli (peso del ruolo per intensità per radice quadrata della lanciabilità), inclusione EDHREC con coefficiente 2, sinergia EDHREC positiva con coefficiente 3, appartenenza al tema con coefficiente 2, sinergia interna saturata con coefficiente 1,5 e indicatore Game Changer con coefficiente 0,5. Le terre usano una valutazione propria di fonti, accesso ai colori, ingresso tappato e altri ruoli. Le candidate provengono dalla lista iniziale, dai profili del comandante e dei temi, da alternative economiche per ruolo e da terre non base. Il limite configurato del gruppo è 1.500, con conservazione delle carte di partenza e gestione separata delle terre base.

Il modello intero seleziona una combinazione sotto vincoli. La ricerca locale rivaluta gli scambi con una funzione che somma potenza non arrotondata, 0,02 per la somma pesata dei pilastri e 2 per la somma dei punteggi degli obiettivi attivi, sottraendo 0,05 per cambio. La simulazione iniziale viene riutilizzata nella ricerca. La lista finale complessiva viene rianalizzata con una nuova simulazione goldfish (impostazioni predefinite di 5.000 partite, dieci turni e seme fisso). I delta individuali dei suggerimenti sono calcolati applicando il singolo cambiamento alla lista iniziale e riutilizzandone la simulazione. Non sono simulazioni indipendenti di ciascuna sostituzione.

| Stadio | Comportamento osservato | Estensione da verificare |
|---|---|---|
| Classificazione | Ruoli, meccaniche e velocità dichiarata | Abilità collegate a bersagli, costi e permessi condizionali |
| Ricerca | Valore rispetto alla lista iniziale | Canali distinti di sostituzione, complementarità e deficit sul residuo |
| Simulazione | Goldfish con mulligan, terre, risorse e lanci secondo priorità predefinite | Finestra di risposta, scelta di attendere, vita, minacce e continuità |
| Evidenza | Ricalcolo analitico dei singoli e simulazione del risultato complessivo | Verifica accoppiata alla stessa granularità del consiglio, con incertezza |
| Uso | Aggiornamento di una lista esistente su scelta del giocatore | Confronto di ipotesi complete anche da una base parziale, se previsto da una futura specifica |

<a id="sviluppo"></a>

### 17.3 Sequenza di validazione per lo sviluppo

1. **Semantica.** Verificare su casi piccoli gli abbinamenti fra eventi, costi, bersagli e risposte dei §§3.5–3.8 e dell’appendice B.7. Confrontare con lettura Oracle e regole. Misurare separatamente i casi non coperti.
2. **Recupero.** Conservare come riferimento la graduatoria esistente. Misurare quali alternative e quali complementi aggiunge la ricerca sulle viste del §6.2. Controllare anche ciò che si perde restringendo il gruppo.
3. **Sequenze.** Verificare i conteggi combinatori, le finestre di spesa e i casi avversi prima delle prove Monte Carlo. Eseguire confronti accoppiati con ordine degli avversari e politiche differenti.
4. **Raccomandazioni.** Confrontare a parità di tempo generatore attuale e metodi candidati nelle quattro modalità del §11.1. Pubblicare l’evidenza di ciascun consiglio e il costo delle prove. Separare le regressioni di copertura dai cambiamenti di prestazione.

Questa sequenza è una proposta per definire le future specifiche di sviluppo. Le regole di prodotto, le interfacce e la configurazione correnti rimangono quelle del progetto fino a una decisione esplicita.

## 18. Conclusioni

La proposta separa la capacità di rispondere dall’effetto della risposta. Una protezione che arriva dopo la rimozione non salva il permanente. Un turno senza magie proprie può aver preservato un’opzione decisiva. Per questo la verifica deve identificare azione, bersaglio, risorsa e momento, oltre alla presenza della carta. Il beneficio attribuito a un singolo consiglio deve riferirsi proprio a quel confronto.

Il risultato più utile del caso Liesa è la divergenza fra due domande. «Quale carta replica questa funzione?» favorisce *Bloodthirsty Conqueror* come alternativa a *Exquisite Blood*. «Quale carta sfrutta ciò che la prima produce?» può portare a *Sanguine Bond*. Un solo ordinamento di vicinanza non risolve entrambe le domande.

Il teorema di bilanciamento quantifica un secondo limite. Se una strategia richiede due famiglie disgiunte, la carta marginalmente più utile può appartenere alla famiglia meno rappresentata. La disponibilità del comandante, le restrizioni di mana e i ruoli sovrapposti cambiano il risultato. L’ottimizzazione deve esplicitare tali ipotesi.

L’analisi economica modifica anche la raccomandazione pratica. Una carta non giocata può essere rimasta nel grimorio, essere arrivata senza i colori necessari oppure essere stata trattenuta per difendere il tavolo. Questi esiti richiedono interventi diversi. Un tutor migliora l’accesso, una fonte flessibile può correggere il pagamento e un motore passivo può liberare mana nei turni successivi. La verifica decisiva è quanto la lista completa riesca a eseguire il piano scelto, compresi quelli che vincono senza combo.

La proposta è quindi verificabile su tre livelli. Le identità combinatorie si controllano esattamente. Le classifiche si replicano sullo snapshot indicato. L’efficacia del generatore completo si deve ancora confrontare con alternative più semplici. La domanda aperta decisiva è quanto della qualità aggiuntiva stimata dal modello sopravviva a politiche di gioco diverse e a tavoli reali.

---

<a id="appendici"></a>

## Appendice A — Dati e impronte di controllo

Le due fonti sono file JSON Lines compressi con gzip. Le impronte SHA-256 si riferiscono ai byte compressi originali. Se uno snapshot storico non è più disponibile al collegamento, il controllo dell’impronta richiede la copia archiviata. Un aggiornamento del catalogo può cambiare legittimamente ranghi e conteggi.

| Risorsa | Identificazione |
|---|---|
| [Oracle Cards, 17 dicembre 2026](https://data.scryfall.io/oracle-cards/oracle-cards-20261217220203.jsonl.gz) | 22:02:03 UTC · 25.592.068 byte |
| [Oracle Tags, 17 dicembre 2026](https://data.scryfall.io/oracle-tags/oracle-tags-20261217220033.jsonl.gz) | 22:00:33 UTC · 6.168.488 byte |
| Lista di controllo | `liesa_v1.txt` · 86 identità · 100 copie |

```text
Oracle Cards   AA41DDE07C0A668C83BE0E09CC7A2F121761E2C0B5C3A768BB8A297D2639F8E9
Oracle Tags    B2FC4D578A98968D2316B55111E74F8737A9CD7BB14AFFDFC5C6DDA79797156B
liesa_v1.txt   984ABF40A39093D8CC4C9C7F107D4C29EA334D445E7E1C38DCD58500083B2647
```

L’impronta della lista riguarda il file di origine. Terminatori di riga e codifica possono cambiare copiando il blocco seguente. Per la replica semantica verificare quantità e nomi dopo la lettura. La prima riga identifica il comandante.

```text
1 Liesa, Shroud of Dusk

1 Sol Ring
1 Arcane Signet
1 Orzhov Signet
1 Talisman of Hierarchy
1 Mind Stone
1 Fellwar Stone
1 Commander's Sphere
1 Thought Vessel
1 Swords to Plowshares
1 Path to Exile
1 Vindicate
1 Anguished Unmaking
1 Despark
1 Utter End
1 Wrath of God
1 Damnation
1 Toxic Deluge
1 Farewell
1 Blood Artist
1 Zulaport Cutthroat
1 Vito, Thorn of the Dusk Rose
1 Sanguine Bond
1 Exquisite Blood
1 Bastion of Remembrance
1 Mirkwood Bats
1 Cruel Celebrant
1 Falkenrath Noble
1 Pitiless Plunderer
1 Viscera Seer
1 Carrion Feeder
1 Phyrexian Altar
1 Ashnod's Altar
1 Skullclamp
1 Reveillark
1 Karmic Guide
1 Teysa Karlov
1 Kambal, Consul of Allocation
1 Elenda, the Dusk Rose
1 Sheoldred's Edict
1 Demonic Tutor
1 Vampiric Tutor
1 Enlightened Tutor
1 Imperial Seal
1 Phyrexian Arena
1 Read the Bones
1 Night's Whisper
1 Sign in Blood
1 Reanimate
1 Animate Dead
1 Unburial Rites
1 Sun Titan
1 Mikaeus, the Unhallowed
1 Archangel of Thune
1 Lyra Dawnbringer
1 Gray Merchant of Asphodel
1 Dictate of Erebos
1 Martyr's Bond
1 Grave Pact
1 Butcher of Malakir
1 Syr Konrad, the Grim
1 Ayara, First of Locthwain
1 Smothering Tithe
1 Kaya, Ghost Assassin
1 Austere Command
1 Bloodline Necromancer
1 Teferi's Protection
1 Flawless Maneuver
1 Command Tower
1 Godless Shrine
1 Orzhov Basilica
1 Isolated Chapel
1 Caves of Koilos
1 Scoured Barrens
1 Concealed Courtyard
1 Shattered Sanctum
1 Fetid Heath
1 Mortuary Mire
1 Bojuka Bog
1 Reliquary Tower
1 Urborg, Tomb of Yawgmoth
1 Cabal Coffers
1 Vault of the Archangel
1 Marsh Flats
8 Plains
8 Swamp
```

## Appendice B — Pseudocodice per la replica

### B.1 Preparazione del campione

```text
carte ← record Oracle Cards con legalities.commander uguale a "legal"
indicizza le carte per oracle_id e risolvi i nomi della lista
per ogni tag leggi id, slug e parent_ids
per ogni associazione in taggings
    se oracle_id è nelle carte aggiungi lo slug al suo insieme di tag
per ogni carta senza associazioni usa un insieme vuoto
per ogni carta visita tutti gli antenati, saltando gli id già visitati
P ← carte con color_identity contenuta in {W, B}
    e senza "Land" prima del primo separatore " // " di type_line
D ← insieme delle identità dell’appendice A
B ← intersezione di D e P
C ← P privato di D
controlla dimensioni P = 12488, B = 68, C = 12420
```

Le lettere locali nei blocchi di replica indicano insiemi, in particolare `B` qui è il riferimento statistico. Il budget economico non entra negli esperimenti A–D.

### B.2 Classifiche e sensibilità

```text
RANGO(valori, riferimento)
    superiore ← numero di valori maggiori di riferimento + 10^(-10)
    parità ← numero di valori distanti dal riferimento al massimo 10^(-10)
    restituisci (1 + superiore, parità)

per ogni coppia (a, b) della tabella A del §14.2
    per ogni versione dei tag, diretti e inclusivi degli antenati
        calcola il coseno fra a e ogni elemento di P eccetto a
        restituisci punteggio di b e RANGO dei valori rispetto a b

per ogni coppia (u, i) del §14.3
    centro ← somma dei vettori diretti delle identità in B eccetto u
    per ogni candidata j in C
        ruolo[j] ← coseno fra j e u
        piano[j] ← coseno fra j e centro
    per w in {0, 0.25, 0.50, 0.75, 0.90, 1}
        valori ← (1 − w) per ruolo più w per piano, elemento per elemento
        emetti RANGO dei valori rispetto a valori[i]
```

Per il tempo del §14.5 usare l’intero riferimento `B`, la somma delle frequenze di tag come centro e l’ordinamento indicato. Usare il primo elemento delle 31 durate ordinate per il minimo, il sedicesimo per la mediana, il trentesimo per il percentile e il trentunesimo per il massimo.

### B.3 Calcolo numerico stabile e controlli

Per piccoli interi conviene usare coefficienti binomiali esatti prima della divisione finale. Per quantità più grandi si può valutare $Q_N(q,n)$ come prodotto dei rapporti $(N-q-j)/(N-j)$ per $j=0,\ldots,n-1$, restituendo subito zero se $n>N-q$. La differenza fra numeri prossimi a uno in (8) può perdere precisione. Una forma alternativa somma solo termini non negativi.

$$
p(e,r)=
\frac{\displaystyle\sum_{a=1}^{\min(e,n)}
\binom ea\left[\binom{N-e}{n-a}-\binom{N-e-r}{n-a}\right]}
{\binom Nn}.
\tag{22}
$$

Si sceglie esattamente $a$ produttori e si escludono dai restanti posti le combinazioni senza payoff. Per $N=4$, $e=r=1$, $n=2$ esistono sei coppie equiprobabili e solo una è favorevole. Sia (8) sia (22) danno $1/6$.

| Controllo minimo | Esito atteso |
|---|---|
| $n=0$ oppure un gruppo vuoto, con gruppi disgiunti | Probabilità congiunta zero |
| $n=N$ e gruppi entrambi presenti | Probabilità uno |
| Scambio dei due gruppi disgiunti | Stessa probabilità |
| Una sola carta comune, nessun altro pezzo, due copie distinte richieste | Probabilità zero |
| Nessun tag su una carta | Punteggio convenzionale zero e informazione mancante segnalata |
| Costo ignoto per una copia necessaria da acquistare | Budget non certificabile |
| $k=0$ e lista iniziale ammissibile | Identiche quantità finali |
| Unico produttore rimosso | Nessun beneficio residuo attribuito a quel produttore |
| Gruppo di tre carte con un elemento assente | Variabile di presenza del gruppo uguale a zero |
| Ciclo con un mana consumato per iterazione e tre mana iniziali | Al massimo tre iterazioni in assenza di altre risorse |
| Dieci inneschi opzionali da due mana con due mana totali | Al massimo un pagamento |
| Effetto sconosciuto determinante per l’esito | Esito indeterminato incluso nel rapporto |

### B.4 Replica dei calcoli di mana

Per la tabella del §7.6, calcolare la somma (10b) per $L\in\{32,36,38\}$ e $n\in\{12,14\}$. Le 98 carte escludono la magia iniziale conosciuta. Per il §7.7 usare invece 99 carte perché il comandante è sempre esterno al grimorio. Le 32 terre della seconda prova hanno una distribuzione ipotetica esplicita, indipendente dalle abilità delle terre della lista in appendice A.

```text
denominatore ← binomiale(99, 12)
totale ← 0
favorevoli ← 0
per w da 0 a 12, b da 0 a 12, d da 0 a 6, c da 0 a 2
    s ← w + b + d + c
    se s > 12 passa alla combinazione successiva
    modi ← binomiale(12,w) × binomiale(12,b) × binomiale(6,d)
    modi ← modi × binomiale(2,c) × binomiale(67,12−s)
    totale ← totale + modi
    accumula separatamente modi per ciascuna condizione marginale vera
    se s ≥ 5 e w+d ≥ 2 e b+d ≥ 1 e w+b+d ≥ 3
        favorevoli ← favorevoli + modi
verifica totale = denominatore
restituisci favorevoli / denominatore e i tre tassi marginali
```

Come controllo indipendente, ripetere la somma sostituendo le tre disuguaglianze sui colori con il test di insufficienza delle terre monocolore $\max(0,2-w)+\max(0,1-b)\le d$. I conteggi favorevoli devono coincidere senza arrotondamento.

### B.5 Casi di controllo sulle risorse

| Stato iniziale e azione | Risultato da verificare |
|---|---|
| Una fonte bianca o nera e una solo incolore, una unità ciascuna | `{W}{B}` impossibile, `{1}{B}` possibile |
| Due fonti solo bianche | `{2}` possibile, `{1}{C}` impossibile |
| Terzo lancio di Liesa dalla zona di comando | Cinque mana con due bianchi e un nero, quattro vite per la tassa prima di altri modificatori |
| Liesa sul campo, due vite, lancio di *Night’s Whisper* | Senza interferenze il giocatore perde prima della pescata |
| *Dismember*, un solo mana incolore spendibile, cinque vite e bersaglio valido | Modalità da un mana e quattro vite legalmente pagabile, resta una vita prima di altri effetti |
| Sei mana, magia da cinque e protezione da due da preservare | Pagare la magia lascia una sola unità, la riserva è insufficiente |
| Tutor che mette in cima senza ulteriore acquisizione in tempo | La carta cercata non è automaticamente in mano |
| Rianimazione diretta sul campo | Aggiornare le zone senza aggiungere una pescata o un lancio inesistente |
| Stile protetto e sostituzione che aumenta solo l’accesso | Nessuna penalità per il puro aumento di carte viste |
| Chiusura valida senza combo | Registrare il successo e la via effettiva di vittoria |

<a id="replica-interazioni"></a>

### B.6 Replica delle prove di interazione

Per l’esperimento E scaricare o recuperare dall’archivio locale le due liste Wizards [14] nella composizione pubblicata. Usare *Ellivere of the Wild Court* e *Tegwyll, Duke of Splendor* come comandanti. Per *Virtue and Valor* normalizzare il nome stampato «Armont, the Redeemer» nella lista web verso l’identità Oracle *Syr Armont, the Redeemer*. Risolvere le facce doppie per nome completo o, se univoco, per nome della faccia anteriore. Fermarsi in presenza di ambiguità. Non considerare carte da esposizione o pedine. Conservare le ripetizioni delle terre base.

```text
per ogni lista
    espandi le quantità e controlla che vi siano 100 carte incluso il comandante
    rimuovi il comandante designato
    per ogni copia nelle 99
        I ← la riga di tipo completa contiene Instant
        F ← Flash compare nell’insieme delle parole chiave
        somma I, F e (I oppure F) in tre contatori distinti
        annota separatamente i permessi condizionali nel testo Oracle
    calcola 1 − binomiale(99 − unione, 10) / binomiale(99, 10)
    confronta con la tabella del §14.7 e verifica le carte fuori dal filtro
```

**Impronte delle liste.** Ordinare lessicograficamente le 99 stringhe Oracle ID, con duplicati. Unirle con un singolo LF, senza LF finale, codificare in UTF-8 e calcolare SHA-256. Queste impronte descrivono le identità delle carte, indipendentemente da stampa e ordine.

```text
Ellivere  d2e4e7b013f30f5a9eb32e345719517cb1b32f9416545a1b83005b7fd6aa170a
Liesa     2e779f6a88ee6048ef505a2bb9644bb9d4d5f2fbed5cd49e3b0e2f0b0d0296a0
Tegwyll   6e96235a5370dc1d299247b29144a6a54e2e2b0c969f4b951556dd44637f1bcd
```

Per il §14.8 un controllo indipendente evita il complemento. I campioni che vedono esattamente una delle due difese sono $2\binom{97}{11}$, quelli che le vedono entrambe sono $\binom{97}{10}$. Sommando e dividendo per $\binom{99}{12}$ si deve ottenere $q_2$. Per il portafoglio B, i campioni con entrambe le carte vanno contati una sola volta per la minaccia osservata.

### B.7 Casi di controllo per il futuro simulatore

| Stato e intervento | Risultato atteso |
|---|---|
| Equip già risolto, avversario cerca di bersagliare la creatura con Swords | Bersaglio non valido con entrambi gli Equipaggiamenti, salvo eccezioni |
| Swords in risposta a Equip, nessun altro effetto salva la creatura | L’esilio precede l’assegnazione anche se Equip è gratuito |
| Una propria Aura lanciata sulla creatura equipaggiata | Anti-malocchio lo consente. Velo lo impedisce |
| Equip già risolto, *Wrath of God* o *Farewell* in modalità creature | Né velo né anti-malocchio salvano la creatura |
| *Sheoldred’s Edict*, modalità creatura non pedina, unico sacrificabile il comandante | Il comandante viene sacrificato anche con velo, anti-malocchio o indistruttibile |
| Un solo bersaglio della magia resta legale su due scelti | Ricontrollare le istruzioni sul bersaglio valido senza scartare l’intera magia per il solo bersaglio perso |
| *Timely Ward* in mano fuori dalla propria fase principale | Verificare che il bersaglio sia un comandante legale e che il giocatore abbia priorità e mana |
| *Tegwyll’s Scouring* con solo due creature volanti stappate | Il permesso condizionale non è utilizzabile |
| Due minacce successive, una sola risposta monouso | La risorsa già consumata è assente nella seconda finestra |
| Turno con sola terra, senza opzioni, riserva o motore | Registrare terra giocata e inattività forzata per le altre azioni |
| Risposta valida tenuta disponibile, nessuna minaccia intervenuta | Riserva verificata, zero risposte eseguite e zero salvataggi osservati |
| Due cambi migliorano solo insieme | Evidenza di gruppo, nessun beneficio individuale inventato |
| Carta non interpretabile decisiva per una risposta | Esito indeterminato incluso nel denominatore dichiarato |

## Appendice C — Glossario essenziale

| Termine | Significato adottato |
|---|---|
| Accesso | Presenza della carta in una zona utilizzabile tramite una via specifica |
| Fattibilità | Esistenza di una finestra utile con pagamento e requisiti legali |
| Pressione sul mana | Rapporto tra domanda di una sequenza e disponibilità nella stessa finestra |
| Ricorrenza | Recupero o riutilizzo di carte già impiegate, in particolare dal cimitero |
| Identità strategica | Insieme dei comportamenti e delle vie di vittoria che si intende preservare |
| Continuità operativa | Quota degli intervalli senza blocco forzato, distinta dalle azioni effettive |
| Finestra di risposta | Momento in cui il giocatore può intervenire secondo priorità, costi e regole |
| Copertura difensiva | Possibilità di preservare una risorsa contro una classe di minacce definita |
| Unità della prova | Singolo scambio, gruppo o lista cui si riferisce l’evidenza presentata |
| Centroide | Media dei vettori delle carte di riferimento |
| Produttore, o *enabler* | Carta che fornisce un evento o una risorsa utile |
| Payoff | Carta che converte un evento o una risorsa in un risultato utile |
| Ruolo | Funzione richiesta alla lista, per esempio pescata o interazione |
| Sinergia diretta | Compatibilità fra ciò che un’abilità produce e ciò che un’altra usa |
| Complementarità | Guadagno congiunto oltre la somma dei guadagni individuali |
| Iperarco | Relazione che richiede più premesse contemporanee |
| Bracket | Profilo di aspettative e restrizioni di una partita Commander |
| Goldfish | Simulazione dello sviluppo senza avversari attivi |
| Frontiera di Pareto | Insieme delle soluzioni che nessun’altra soluzione domina |
| Solutore | Algoritmo che cerca soluzioni sotto vincoli espliciti |
| Campione di verifica | Dati indipendenti tenuti fuori dalla taratura e dalla scelta |
| Punto percentuale | Differenza assoluta tra due percentuali, per esempio da 20% a 23% sono tre punti |

<a id="fonti"></a>

## Bibliografia e fonti primarie

1. **Wizards of the Coast.** [Magic: The Gathering — Comprehensive Rules](https://magic.wizards.com/en/rules). In particolare, regole su vita, danno, abilità innescate, lifelink e Commander. Per replicare una valutazione normativa conservare la revisione usata.
2. **Wizards of the Coast.** [Commander Format, Brackets e Game Changers](https://magic.wizards.com/en/formats/commander). Regole di costruzione e aspettative del formato.
3. **Scryfall.** [Oracle Cards — metadati del catalogo](https://api.scryfall.com/bulk-data/oracle-cards). Fonte delle identità, dei testi, dei colori e delle legalità usati nel campione. File specifico in appendice A.
4. **Scryfall Tagger.** [Oracle Tags — metadati del catalogo](https://api.scryfall.com/bulk-data/oracle-tags). Fonte delle associazioni comunitarie e della gerarchia di tag. File specifico in appendice A.
5. **Commander Spellbook.** [Exquisite Blood + Sanguine Bond](https://commanderspellbook.com/combo/690-3966/). Prerequisiti e sequenza dell’interazione.
6. **Hoeffding, W.** (1963). [Probability Inequalities for Sums of Bounded Random Variables](https://doi.org/10.1080/01621459.1963.10500830). *Journal of the American Statistical Association*, 58(301), 13–30.
7. **Hau, R., Plotkin, E., Tran, H.** (2012). [Magic: The Gathering — Deck Performance Prediction](https://cs229.stanford.edu/proj2012/HauPlotkinTran-MagicTheGatheringDeckPerformancePrediction.pdf). Progetto CS229, Stanford University.
8. **DeNichilo, B.** (2025). [Building a Collaborative Recommender System for Magic the Gathering](https://www.ramapo.edu/dmc/wp-content/uploads/sites/361/2025/06/2025-02-MSDS-DeNichilo.pdf). Tesi di Master of Science in Data Science, Ramapo College of New Jersey.
9. **Google OR-Tools.** [CP-SAT Solver](https://developers.google.com/optimization/cp/cp_solver). Variabili e coefficienti interi, stati di soluzione e distinzione fra ammissibilità e ottimalità.
10. **Wizards of the Coast.** [Commander Legends Release Notes — Liesa, Shroud of Dusk](https://magic.wizards.com/en/news/feature/commander-legends-release-notes-2020-11-06). Sostituzione della tassa del comandante e ordine dell’abilità di perdita di vita.
11. **Wizards of the Coast.** [Oath of the Gatewatch Mechanics — The Colorless Mana Symbol](https://magic.wizards.com/en/news/feature/oath-gatewatch-mechanics-2015-12-28). Differenza fra requisiti generici e mana specificamente incolore.
12. **Wizards of the Coast.** [Comprehensive Rules del 6 novembre 2026](https://media.wizards.com/2026/downloads/MagicCompRules%2020261106.pdf). Regole 115, 117, 303.4, 601–603, 608, 702.6, 702.10–12, 702.16, 702.18, 702.26 e 704 per bersagli, pila, Equip, rapidità, difese e azioni di stato.
13. **EDHREC.** [All Tags](https://edhrec.com/tags). Temi e tipologie dei mazzi Commander. Consultazione del 19 dicembre 2026. La pagina è dinamica e non fornisce un interprete delle regole delle carte.
14. **Wizards of the Coast.** [Wilds of Eldraine Commander Decklists](https://magic.wizards.com/en/news/announcements/wilds-of-eldraine-commander-decklists). Liste di *Virtue and Valor* e *Fae Dominion* usate nel §14.7. Normalizzazione e impronte nell’appendice B.6.
