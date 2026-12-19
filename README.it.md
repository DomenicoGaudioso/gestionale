<img src="assets/logo.svg" alt="" width="96" height="96">

# Gestionale

[English](README.md) | **Italiano**

[![Collaudo](https://github.com/DomenicoGaudioso/gestionale/actions/workflows/tests.yml/badge.svg)](https://github.com/DomenicoGaudioso/gestionale/actions/workflows/tests.yml)
[![Licenza: MIT](https://img.shields.io/badge/licenza-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](#installazione)

Il gestionale delle commesse che **si compila da solo mentre lavori con l'IA**.

Lavori come sempre, in Claude Code, Codex, Gemini CLI o altri strumenti. Il gestionale legge i registri che questi salvano sul computer, capisce su quale commessa e su quale attività stavi lavorando, conta le ore di ognuna e prepara offerta e rendiconto con il tuo logo. Non c'è nessun cronometro da avviare e nessun modulo da riempire.

Va bene per qualsiasi mestiere: progettazione, software, grafica, consulenza, testi, formazione. Parla italiano, inglese, spagnolo, francese, tedesco e portoghese, e [qualsiasi altra lingua](#lingue) aggiungi.

![Cruscotto delle commesse](docs/cruscotto-esempio.png)

## Cosa succede da solo

1. **Riconosce commesse e attività.** Richiesta per richiesta: in una stessa sessione puoi passare dalla relazione al sito e dal sito al preventivo, e ogni cosa finisce al suo posto.
2. **Conta le ore** di ogni attività, comprese quelle delle sessioni già presenti sul computer.
3. **Tiene il giornale**: le attività di ogni giorno, pronte per un rendiconto.
4. **Propone ciò che non può decidere**: cliente, scadenza, revisione chiesta, spesa, incasso, consegna avvenuta. Rispondi «conferma tutte» oppure «scarta la 3».
5. **Ti saluta una volta al giorno** con il lavoro del giorno prima, le scadenze e ciò che puoi fatturare.

Tutto questo costa [pochi token, o nessuno](#quanti-token-consuma).

E quando ti serve: offerta, rendiconto e prospetto di fattura, con logo, recapiti e colore dell'azienda o del professionista.

<img src="docs/offerta-esempio.png" alt="Esempio di offerta con logo" width="460">

## Installazione

Serve Python 3.9 o più recente. Non ci sono pacchetti da installare.

**Claude Code**
```
/plugin marketplace add DomenicoGaudioso/gestionale
/plugin install gestionale@gestionale
```

**Codex**
```
codex plugin marketplace add DomenicoGaudioso/gestionale
codex plugin add gestionale@gestionale
```
Al primo avvio Codex chiede di approvare gli automatismi del plugin: scegli «Trust all and continue».

**Gemini CLI**
```
gemini extensions install https://github.com/DomenicoGaudioso/gestionale
```

**Cursor, GitHub Copilot, Cline, Windsurf, Kimi Code, Qwen Code, OpenCode e altri** (serve Node.js)
```
npx skills add DomenicoGaudioso/gestionale --global
```
Poi chiedi una volta «attiva il gestionale»: la raccolta viene affidata al sistema operativo e gira ogni ora, qualunque strumento tu usi.

Se usi più strumenti puoi installarlo su tutti: il registro è uno solo, in `.gestionale` nella tua cartella utente.

## Uso

Chiedi a parole tue:

- «Quanto tempo su ogni attività questa settimana?»
- «Cosa devo confermare?»
- «Quanto posso chiedere per la relazione?»
- «Prepara l'offerta con il mio logo»
- «Quello di ieri era per il sito nuovo, non per il muro»
- «Apri il cruscotto»
- «Quanto mi resta da fatturare?»
- «Ho sforato o avevo sbagliato il preventivo?»
- «Per la perizia mi hanno pagato 700 euro, è il saldo»
- «Quanto ho usato il computer questo mese?»
- «Quanto abbonamento si è preso il ponte Rossi?»
- «Quanti token servono per un lavoro di 20 ore?»
- «Il ponte Rossi lo faccio con Luca: chi ha fatto cosa, e come dividiamo il compenso?»

Tutti i comandi sono in [comandi.md](docs/it/comandi.md). Funzionano anche senza IA: `python skills/gestionale/scripts/gestionale.py cruscotto --apri`.

## Lingue

Il gestionale usa la lingua del computer. Per cambiarla chiedilo nella tua lingua, oppure lancia `lingua en`.

- **Pronte**: italiano, inglese, spagnolo, francese, tedesco, portoghese. Cruscotto, documenti, saluto e proposte sono tradotti per intero. I messaggi tecnici della riga di comando sono in italiano e inglese: li legge il tuo assistente, che ti risponde nella tua lingua.
- **Qualsiasi altra**: chiedi all'assistente «aggiungi il giapponese al gestionale». Scrive i testi da tradurre, li traduce e li carica. Non c'è codice da toccare.
- **Cliente straniero**: chiedi «i documenti per Dupont in francese». Cambiano solo i suoi.
- **Importi, date e imposte** seguono la lingua e le impostazioni: valuta, nome e aliquota dell'imposta.

Per condividere una traduzione con tutti vedi [CONTRIBUTING.md](CONTRIBUTING.md).

## Scegli tu il criterio

Ogni commessa ha il suo, e si cambia quando vuoi.

| Criterio | Il prezzo nasce da | Esempio |
|---|---|---|
| Prodotto | ciò che consegni | progetto, marchio, programma |
| Ore | il tempo che dedichi | assistenza, consulenza, lezioni |
| Entrambi | le consegne, più le ore fuori dall'accordo | brochure più servizio fotografico |

Con il criterio del prodotto il cliente vede cosa riceve e a che prezzo. Le ore restano un dato tuo, utile per sapere quanto rende il lavoro. I calcoli sono spiegati in [metodo.md](docs/it/metodo.md).

Il prospetto di fattura segue le regole italiane: regime ordinario e forfettario, cassa professionale o INPS, IVA, ritenuta e bollo. Per chi lavora altrove c'è `regime semplice`, con una sola imposta. È indicativo: verificalo con il tuo commercialista.

## Budget sforato o preventivo sbagliato?

Quando una commessa va oltre, il gestionale ti dice quale delle due cose è successa:

- **Preventivo sbagliato**: il prezzo non copriva le ore previste, o il lavoro previsto ne ha chieste di più. Da correggere nel prossimo.
- **Budget sforato**: le ore in più vengono da revisioni, extra e correzioni che nel preventivo non c'erano.

Ti avvisa all'80% delle ore, quando c'è ancora tempo per parlarne con il cliente. Se l'importo si conosce solo alla fine, segni l'incasso e vedi quanto ha reso davvero. Dopo due commesse finite ti dice anche di quanto correggere le stime. Basta chiedere: «ho sforato o avevo sbagliato il preventivo?».

## Un preventivo, più persone

Tu lavori con Claude, il collega con GPT, e il cliente ha ricevuto un preventivo solo. Ognuno installa il gestionale sul suo computer, e la commessa somma il lavoro di tutti e due:

```text
imposta persona "Luca"                        # come ti vedono i colleghi
imposta cartella_comune "D:/OneDrive/Studio"  # una cartella che avete già in comune
commessa "Ponte Rossi" --condivisa sì         # solo le commesse che scegli tu
gruppo "Ponte Rossi"                          # chi ha fatto cosa, e la quota di ognuno
```

| Persona | Strumenti | Ore | Quota | Compenso |
|---|---|---|---|---|
| Anna | Claude Code | 14 | 68% | 2.730,77 € |
| Luca | Codex | 11 | 32% | 1.269,23 € |

- **Le ore si contano con le stesse regole qualunque sia l'IA**, quindi si possono confrontare. I token di fornitori diversi no, e non entrano mai nella divisione.
- **Ore previste e avvisi di sforamento guardano tutti.** Se il preventivo è di 30 ore, 14 tue e 11 di Luca ne lasciano 5.
- **Il compenso si divide secondo ciò che è stato fatto**: ogni consegna va a chi ci ha lavorato, in proporzione alle ore. Con il criterio `ore` conta il valore delle ore. `commessa "Ponte Rossi" --persona Luca --tariffa 45` dà a una persona una tariffa sua.
- **Il preventivo lo tiene uno solo.** Nel registro degli altri risultano da fatturare solo le loro ore.

Niente cartella comune? `gruppo "Ponte Rossi" --esporta FILE` scrive un file da mandare, e `importa FILE` lo aggiunge. Se il collega usa ChatGPT nel browser, importa le chat esportate nel suo gestionale. Se non vuole usarlo, segna tu le sue ore: `registra "Ponte Rossi" 3 --persona Luca --attivita "Tavole"`.

Nel file ci sono i totali di ogni giornata, mai richieste, note, clienti, tariffe o importi.

## Anche il computer è un costo

Un computer non è eterno e consuma corrente, anche mentre l'IA lavora da sola. Il gestionale conta le ore d'uso per ogni commessa e, se gli dai prezzo, potenza e costo dell'energia, ne ricava usura e corrente:

```text
imposta pc_prezzo 1800        # quanto lo hai pagato
imposta pc_watt 150           # potenza media mentre lavori
imposta prezzo_energia 0,30   # €/kWh, dalla bolletta
pc --mese                     # ore, usura ed energia per commessa
```

Questi costi abbassano la resa e alzano la soglia sotto cui il lavoro non conviene. Li vedi solo tu: nei documenti per il cliente non compaiono.

## Quanto abbonamento prende ogni commessa

Due commesse lunghe uguali possono usare l'IA in modo molto diverso. Il gestionale conta i token di ogni richiesta, agenti secondari compresi, e ti dice quanta parte dell'abbonamento si è presa ogni commessa e quanta ne prenderà una nuova:

```text
token --mese              # token e quota di ogni commessa
token "Ponte Rossi"       # una commessa: attività, mesi, quanto serve per finire
token --ore 20            # previsione per 20 ore di lavoro nuovo
```

| | Da dove viene |
|---|---|
| Token di ogni commessa e attività | misurati, dai registri |
| Parte del tuo uso dell'IA, e il suo costo se imposti `abbonamenti_mensili` | calcolata: rileggere pesa poco, scrivere molto |
| Percentuale del limite settimanale | dichiarata da Claude Code e Codex, poi divisa fra le commesse |
| Lavoro nuovo | stimato dal ritmo delle commesse passate, con il minimo e il massimo |

Con gli altri strumenti hai token e quota. Se lo strumento ti mostra una percentuale, dilla all'assistente: «ho usato il 62% della settimana, riparte mercoledì alle 10».

Tutto questo **non costa token** e, come gli altri costi tuoi, non compare mai nei documenti per il cliente.

## Con quali strumenti

| Strumento | Legge le ore | Automatismi del plugin | Capisce le attività da solo | Provato con |
|---|---|---|---|---|
| Claude Code (terminale) | sì | sì | sì | 2.1.352 |
| Codex | sì | sì | sì | 0.179.0 |
| Gemini CLI | sì | sì | sì | 0.74.1 |
| GitHub Copilot CLI | sì | con `attiva` | dagli indizi ¹ | 1.0.128 |
| Qwen Code | sì | con `attiva` | dagli indizi ¹ | 0.30.6 |
| Kimi Code | sì | con `attiva` | dagli indizi ¹ | 2.9.1 |
| OpenCode | sì | con `attiva` | dagli indizi ¹ | 1.19.6 |
| Cursor, Cline, Windsurf | con un [hook](docs/it/aggiungere-uno-strumento.md) | con `attiva` | dagli indizi ¹ | eventi di prova |
| Chat di claude.ai e ChatGPT | con `importa` sul file esportato | | dagli indizi ¹ | file di prova |

¹ Nome del ramo, numero del ticket, file modificati. Per avere anche nomi chiari e proposte: `imposta analisi_con claude` (o `codex`, `gemini`) se hai uno di questi programmi.

Di norma Claude Code cancella i registri dopo 30 giorni. Il gestionale li raccoglie a ogni sessione, quindi le ore restano.

## Quanti token consuma

Ore, attività, token di ogni commessa, cruscotto, saluto e documenti li calcola il programma sul tuo computer: **0 token**.

L'IA serve solo per due cose: dare un nome chiaro a un lavoro mai visto prima, e notare un cliente, una scadenza o una spesa nelle tue richieste. Ogni lavoro riceve il nome una volta sola; da lì in poi il programma lo riconosce da sé. Un giro parte al massimo una volta al giorno, solo se c'è qualcosa di nuovo, con il modello più leggero dello strumento che usi.

| Un giro | Claude Code | Codex | Gemini CLI |
|---|---|---|---|
| Niente di nuovo | 0 | 0 | 0 |
| Giornata tipica: 3 lavori nuovi, 2 richieste da controllare | circa 950 | circa 1.300 | circa 700 |
| Primo giorno: 40 lavori, 12 richieste | circa 2.700 | circa 3.100 | circa 2.500 |

Per confronto, un solo messaggio in un progetto vuoto invia circa 10.000 token con gli stessi strumenti. Sono stime a 4 caratteri per token, fatte su ciò che il programma invia davvero; il tuo consumo reale è in `stato`.

- **Tetto mensile**: 50.000 token, poi si ferma fino al mese dopo. Si cambia con `imposta token_al_mese 20000`.
- **Senza IA**: «spegni l'analisi automatica», oppure `imposta analisi no`. Ore e attività continuano a essere riconosciute dagli indizi.
- **Un altro modello**: `imposta modello_analisi NOME`.
- Quando chiedi qualcosa sulle tue commesse, l'assistente legge circa 1.600 token di istruzioni, come per qualsiasi skill.

## Dati e riservatezza

- **Il registro resta sul tuo computer**, in `.gestionale` nella cartella utente. Il gestionale non ha un server e il suo codice non apre connessioni di rete.
- **L'analisi automatica usa il tuo abbonamento.** Ogni richiesta torna solo allo strumento che l'ha ricevuta: quelle fatte a Claude a Claude, quelle fatte a Codex a Codex. Se scegli `analisi_con`, vanno tutte allo strumento scelto.
- **Cosa legge l'analisi**: per ogni lavoro nuovo, l'inizio di due richieste e i nomi di tre file; i primi 160 caratteri delle richieste che sembrano citare un cliente, una data o un importo; i nomi di commesse e attività. Mai il contenuto dei file.
- **Cosa può fare**: solo rispondere con un testo, che il programma controlla. Parte senza strumenti e non può modificare nulla.
- **Cosa viene salvato**: per ogni richiesta l'orario, i primi 160 caratteri, la cartella, il ramo e i nomi dei file toccati. Compaiono nel cruscotto e nella scheda interna, mai nei documenti per il cliente.
- **Percentuale dell'abbonamento**: qualche volta al giorno il programma lancia il comando `/usage` del tuo Claude Code, che non interroga il modello. `imposta limiti no` lo spegne.
- **Commesse condivise**: solo per quelle che scegli, un file con i totali di ogni giornata va nella cartella che hai in comune con i colleghi. Non passa dai nostri server: non ce ne sono.
- **Puoi cancellare tutto** quando vuoi: basta togliere la cartella `.gestionale`. I dettagli sono nella [pagina sulla privacy](PRIVACY.md#in-italiano).
- Fai una copia di `.gestionale`: è la base delle tue fatture. Non caricarla in una repo pubblica. Per spostarla imposta la variabile `GESTIONALE_HOME`.

## Contribuire

Traduzioni, strumenti nuovi e segnalazioni sono benvenuti: parti da [CONTRIBUTING.md](CONTRIBUTING.md). Per i problemi di sicurezza vedi [SECURITY.md](SECURITY.md). Le novità sono in [CHANGELOG.md](CHANGELOG.md).

## Licenza

[MIT](LICENSE) © 2026 Domenico Gaudioso. Puoi usarlo, modificarlo e ridistribuirlo, anche per lavoro, purché resti la nota di copyright.
