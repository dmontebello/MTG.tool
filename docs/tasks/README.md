# docs/tasks — task da eseguire alla lettera

Regole (valgono per ogni file `Txx-*.md` di questa cartella):

1. Esegui i passi **nell'ordine scritto**, senza saltarne e senza aggiungerne.
2. Il task dà la specifica: file, funzioni, firme, comportamento, test. Scrivi il codice minimo che
   la rispetta, nei file indicati e con i nomi indicati. Se il task contiene un blocco di codice o una
   stringa esatta, copiala così com'è. Cambia solo ciò che il task indica.
3. Non rinominare, non riorganizzare, non "migliorare" altro codice.
4. Se un passo non si può eseguire come scritto (file diverso, nome che non esiste, test che fallisce
   per un motivo non previsto): **fermati**, scrivi il problema in `docs/OPEN_QUESTIONS.md` con
   il numero del task e del passo, e riportalo nella PR. Non improvvisare una soluzione.
5. Alla fine esegui i comandi della sezione "Verifica" e incolla il loro output nella PR.
6. Un branch e una PR per task, con il nome indicato nel task. **Non mergiare, non creare tag, non cancellare
   branch**: vedi AGENTS.md «Workflow git».
7. Scrivi i test elencati nella sezione del task (nomi e casi), nessuno in più e nessuno in meno.
8. I file dei task già mergiati si eliminano: quando il Passo 0 lo indica, `git rm` di quei file
   (restano nella storia git). `README.md` e `S00-README.md` restano.
