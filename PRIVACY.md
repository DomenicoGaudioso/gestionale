# Privacy

[Italiano](#in-italiano)

Gestionale runs on your computer. It has no server, no account and no statistics, and its author receives none of your data.

## What it reads

The logs that your AI tools already keep on your computer, such as those of Claude Code, Codex and Gemini CLI. You can also give it a file of chats exported from claude.ai or ChatGPT. When you ask your assistant to describe or price a job, it also looks inside the folders of that job: names and dates of the files, the beginning of the README, what each code file says it does, the messages of the Git versions and, on request, the start of your requests (300 characters at most). It shows them to the assistant and does not save them.

## What it saves

In the `.gestionale` folder of your home directory, or in the one set with `GESTIONALE_HOME`:

- for each request: the time, how long the AI worked, the tokens, the first 160 characters, the branch and the names of the files touched;
- for each session: the tool, the folder, the title and where its log is;
- the percentage of the plan used, as declared by the tools, and when it resets;
- what you add or confirm: jobs, clients, activities, hours, expenses, quotes, invoices and payments;
- your settings, logo included, and the documents you create.

These texts may contain personal data, yours or of your clients. You decide what to write, and you are responsible for the data of your clients.

## What it passes to others

- **Nothing to the author**, and no network connection is opened by the program.
- **The automatic analysis** starts the AI program already installed on your computer and passes it the names of jobs, activities and files, and the start of some requests. That program sends them to its own provider, under the account and the terms you already have with it. Each request goes back only to the tool that received it, unless you choose another with `analysis_with`. `set analysis no` turns the analysis off.
- **The percentage of your plan**: a few times a day, if you use Claude Code, the program runs its `/usage` command. Claude Code asks its provider and answers; nothing about your jobs is passed. `set limits no` turns it off.
- **Your colleagues**, only for the jobs you share: the program writes a file into the folder you chose, or where you export it. It contains your name, the name of the job and, for each day, hours, number of requests, activity names, AI tools and tokens; also planned hours, deadline and names of the deliverables completed. Never the text of requests, notes, files, clients, rates or amounts. `job NAME --shared no` removes the file. Those who can open the folder can read it, and the service that hosts it has its own terms.
- **Your assistant** reads what the program prints when you ask it something about your jobs.

## Working with others

Sharing is a choice of each person, made on their own computer. Gestionale is not meant for watching over people. If you want to use it with employees, check first the rules on remote monitoring of workers: in Italy, article 4 of law 300/1970.

## How long it keeps the data

Until you delete them. `delete NUMBER` removes one entry you added by hand; deleting the `.gestionale` folder removes everything. Uninstalling the plugin does not delete the folder, so you do not lose the basis of your invoices by mistake.

## Children

Gestionale is a work tool and is not meant for people under 18.

## Questions

Open an [issue](https://github.com/DomenicoGaudioso/gestionale/issues), without personal data in it. For a security problem use the [private form](https://github.com/DomenicoGaudioso/gestionale/security/advisories/new). Changes to this page are listed in the [history of the file](https://github.com/DomenicoGaudioso/gestionale/commits/main/PRIVACY.md).

Domenico Gaudioso, author and maintainer.

---

# In italiano

Il gestionale gira sul tuo computer. Non ha un server, un account o statistiche, e chi lo ha scritto non riceve nessuno dei tuoi dati.

## Cosa legge

I registri che i tuoi strumenti IA salvano già sul computer, per esempio quelli di Claude Code, Codex e Gemini CLI. Puoi anche dargli un file di chat esportate da claude.ai o ChatGPT. Quando chiedi all'assistente di descrivere o valutare un lavoro, guarda anche dentro le cartelle di quella commessa: nomi e date dei file, l'inizio del README, cosa dichiara di fare ogni file di codice, i messaggi delle versioni Git e, se richiesto, l'inizio delle tue richieste (300 caratteri al massimo). Li mostra all'assistente e non li salva.

## Cosa salva

Nella cartella `.gestionale` della tua cartella utente, o in quella indicata con `GESTIONALE_HOME`:

- per ogni richiesta: l'orario, quanto ha lavorato l'IA, i token, i primi 160 caratteri, il ramo e i nomi dei file toccati;
- per ogni sessione: lo strumento, la cartella, il titolo e dove si trova il suo registro;
- la percentuale dell'abbonamento usata, come la dichiarano gli strumenti, e quando riparte;
- ciò che aggiungi o confermi: commesse, clienti, attività, ore, spese, preventivi, fatture e incassi;
- le tue impostazioni, logo compreso, e i documenti che crei.

Questi testi possono contenere dati personali, tuoi o dei tuoi clienti. Decidi tu cosa scrivere, e dei dati dei tuoi clienti rispondi tu.

## Cosa passa ad altri

- **Nulla a chi lo ha scritto**, e il programma non apre connessioni di rete.
- **L'analisi automatica** avvia il programma IA già installato sul tuo computer e gli passa i nomi di commesse, attività e file, e l'inizio di alcune richieste. Quel programma li invia al proprio fornitore, con l'account e le condizioni che hai già con lui. Ogni richiesta torna solo allo strumento che l'ha ricevuta, a meno che tu ne scelga un altro con `analisi_con`. `imposta analisi no` spegne l'analisi.
- **La percentuale dell'abbonamento**: qualche volta al giorno, se usi Claude Code, il programma ne lancia il comando `/usage`. Claude Code la chiede al proprio fornitore e risponde; delle tue commesse non viene passato nulla. `imposta limiti no` lo spegne.
- **I tuoi colleghi**, solo per le commesse che condividi: il programma scrive un file nella cartella che hai scelto, o dove lo esporti. Contiene il tuo nome, quello della commessa e, per ogni giornata, ore, numero di richieste, nomi delle attività, strumenti IA e token; inoltre ore previste, scadenza e nomi delle consegne completate. Mai i testi delle richieste, le note, i file, i clienti, le tariffe o gli importi. `commessa NOME --condivisa no` toglie il file. Lo legge chi può aprire la cartella, e il servizio che la ospita ha le sue condizioni.
- **Il tuo assistente** legge ciò che il programma stampa quando gli chiedi qualcosa sulle tue commesse.

## Lavorare con altri

Condividere è una scelta di ognuno, fatta dal proprio computer. Il gestionale non serve a sorvegliare le persone. Se vuoi usarlo con dei dipendenti, verifica prima le regole sui controlli a distanza: in Italia, l'articolo 4 della legge 300/1970.

## Per quanto tempo

Finché non li cancelli. `elimina NUMERO` toglie una voce inserita a mano; cancellare la cartella `.gestionale` toglie tutto. Disinstallare il plugin non cancella la cartella, così non perdi per sbaglio la base delle tue fatture.

## Minori

Il gestionale è uno strumento di lavoro e non è pensato per chi ha meno di 18 anni.

## Domande

Apri una [segnalazione](https://github.com/DomenicoGaudioso/gestionale/issues), senza scrivere dati personali. Per un problema di sicurezza usa il [modulo riservato](https://github.com/DomenicoGaudioso/gestionale/security/advisories/new). Le modifiche a questa pagina sono nella [cronologia del file](https://github.com/DomenicoGaudioso/gestionale/commits/main/PRIVACY.md).

Domenico Gaudioso, autore e responsabile del progetto.
