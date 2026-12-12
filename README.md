# MTG.tool

Tool locale per costruire, analizzare e ottimizzare mazzi Magic: The Gathering Commander.

- Statistiche deterministiche (curva, mana, castabilità, tutor, drain, sinergia, 4 pilastri, power level con motivazioni, bracket)
- Simulazione Monte Carlo "goldfish"
- Delta a ogni modifica, versioning locale con note
- Ricostruzione a budget mantenendo il tema
- Import/export testo compatibile Moxfield

Dati da Scryfall, EDHREC, Commander Spellbook, CardTrader, Cardmarket (solo durante `mtgtool sync`); tutto il calcolo è offline.

Per sviluppatori e agenti: leggere `AGENTS.md` e la specifica in `docs/`.
