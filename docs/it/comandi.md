# Comandi

Ogni comando, opzione e impostazione funziona anche in inglese: vedi [commands.md](../../skills/gestionale/references/commands.md).

Date: `18/12/2026`, `2026-12-18`, `oggi`, `ieri`. Ore: `1,5`, `1:30`, `45m`. Importi: `1.234,56` o `1234.56`.
`C` è il nome della commessa, anche scritto in parte se non è ambiguo. Una commessa nasce da sola quando si lavora in una cartella, oppure con `commessa NOME`.

Periodo, dove indicato: `--oggi`, `--settimana`, `--mese`, `--mese 2026-11`, `--dal DATA --al DATA`.
`--fermo` usa il registro com'è, senza rileggere gli strumenti.

## Attività e proposte

| Comando | Cosa fa |
|---|---|
| `attivita [C] [periodo] [--json]` | ore, quota e richieste di ogni attività |
| `attivita C --rinomina "DA" "A"` | cambia nome; se il nuovo esiste già le unisce. Vale anche per il futuro |
| `attivita C --sposta "ATTIVITÀ" "COMMESSA"` | porta l'attività su un'altra commessa, anche per il futuro |
| `proposte [--json]` | ciò che aspetta una conferma, con il numero |
| `conferma NUMERO...` o `conferma tutte` | accetta: cliente, scadenza, revisione, spesa, incasso o consegna vengono registrati |
| `scarta NUMERO...` o `scarta tutte` | rifiuta; la stessa proposta non torna |
| `analisi [--tutto]` | dà subito un nome ai lavori nuovi; con `--tutto` anche a quelli più vecchi di un mese |
| `analisi --domanda` | stampa istruzioni e materiale, perché risponda l'IA in uso |
| `analisi --risposta FILE` | registra la risposta JSON alla domanda |

## Il lavoro e il prodotto

| Comando | Cosa fa |
|---|---|
| `lavoro C [periodo] [--richieste] [--json]` | cosa c'è nelle cartelle, cosa è cambiato, giornate e richieste |
| `prodotto C [--json]` | mostra la scheda del prodotto con i valori |
| `prodotto C --da FILE` | carica la scheda da un file JSON, sostituendo quella presente |
| `consegna C "VOCE" [opzioni]` | aggiunge o aggiorna una consegna |
| `listino [--cerca TESTO]` | prezzi già applicati, per restare coerenti |

Opzioni di `consegna`: `--dettaglio`, `--quantita`, `--um`, `--prezzo` (unitario), `--ore-riferimento`, `--motivo`, `--stato "da fare|in corso|pronta|consegnata"`, `--data`, `--togli`.

Formato della scheda. Tutti i campi sono facoltativi tranne `nome`:

```json
{
  "problema": "Cosa serviva al cliente",
  "descrizione": "Cosa gli viene consegnato, in due frasi",
  "consegne": [
    {
      "nome": "Relazione di calcolo",
      "dettaglio": "Pronta per il deposito",
      "quantita": 1,
      "um": "a corpo",
      "prezzo": 450,
      "ore_riferimento": null,
      "stato": "consegnata",
      "data_consegna": "2026-12-16",
      "motivo": "Responsabilità della firma"
    }
  ],
  "adeguamenti": [{"motivo": "Consegna urgente", "percentuale": 10}],
  "escluso": ["Indagini geologiche"],
  "condizioni": ["Pagamento a 30 giorni"],
  "beneficio_annuo": null,
  "beneficio_motivo": ""
}
```

Una consegna vale `prezzo × quantita`. Senza prezzo vale `ore_riferimento × quantita × tariffa`. `motivo` e `adeguamenti` compaiono solo nella scheda interna.

## Prezzo e documenti

| Comando | Cosa fa |
|---|---|
| `prezzo C [--json]` | compenso secondo ore, prodotto ed entrambi; soglia interna e resa |
| `consuntivo [C] [--json]` | preventivo contro lavoro svolto: ore oltre, causa, resa; con due o più commesse finite, quanto correggere la prossima stima |
| `offerta C [--validita 30] [--con-prezzi] [--lingua L] [--uscita CARTELLA]` | offerta per il cliente |
| `rendiconto C [--con-prezzi] [--con-ore] [--interno] [--lingua L] [--uscita CARTELLA]` | documento a lavoro svolto, o scheda riservata |
| `fattura C [--al DATA] [--importo N --spese N]` | prospetto con cassa, IVA, ritenuta |
| `fatturato C IMPORTO [--fino-a D] [--numero N] [--data D]` | segna una fattura emessa, senza cassa e IVA |
| `incasso C IMPORTO [--saldo] [--data D] [--nota T]` | segna quanto è entrato, senza cassa e IVA; `--saldo` chiude la commessa e mostra la resa effettiva |

Con il criterio `ore` il rendiconto parte dal giorno dopo l'ultima fattura e accetta un periodo; `--tutto` ricomincia dall'inizio. Con gli altri criteri mostra tutta la commessa e toglie il già fatturato.

## Seguire le commesse

| Comando | Cosa mostra |
|---|---|
| `cruscotto [--apri] [--uscita FILE]` | pagina con ogni commessa, giorno per giorno |
| `riepilogo [--commessa C] [periodo] [--json]` | ore, spese e importi per commessa |
| `pc [C] [periodo] [--json]` | ore d'uso del computer, usura ed energia per commessa |
| `token [C] [periodo] [--ore N] [--json]` | token, parte del tuo uso dell'IA e del limite settimanale per commessa; con una commessa anche le attività e quanto serve per finire; `--ore N` prevede un lavoro nuovo |
| `token --usato PERCENTUALE --riparte DATA [--strumento NOME]` | salva la percentuale del limite settimanale mostrata da uno strumento; con l'ora: `2026-12-23T10:00` |
| `gruppo [C] [--json]` | chi ha lavorato a ogni commessa condivisa, con ore, quota e compenso; con una commessa anche le attività di ognuno |
| `gruppo C --esporta FILE` | scrive le tue ore sulla commessa in un file, per chi non ha la cartella comune: lo aggiunge con `importa FILE` |
| `gruppo C --togli PERSONA` | toglie ciò che un collega ha mandato come file |
| `giornate [--commessa C] [periodo]` | ore giorno per giorno, con l'attività |
| `sessioni [--commessa C] [--senza-commessa] [periodo]` | sessioni raccolte, con il codice |
| `voci [--commessa C]` | ore, spese, revisioni, fatture e incassi inseriti a mano, con il numero |
| `stato` | cartella dei dati, ultima raccolta, impostazioni, cose da capire, token usati nel mese, ultimo problema |

## Registrare

| Comando | Effetto |
|---|---|
| `aggiorna` | raccoglie le sessioni nuove |
| `registra C ORE [--data D] [--attivita A] [--nota T] [--tipo TIPO] [--persona P] [--pc]` | ore svolte senza IA; `--persona` per un collega che non usa il gestionale, `--pc` se il computer era in uso |
| `spesa C IMPORTO DESCRIZIONE [--data D] [--non-addebitare]` | spesa di commessa |
| `assegna CODICE... [--commessa C] [--attivita A] [--tipo TIPO]` | sposta sessioni intere, o ne cambia attività e tipo |
| `revisione C [--nota T] [--data D]` | apre un giro di revisione |
| `revisione C --chiudi [--data D]` | lo chiude; la data è l'ultimo giorno compreso |
| `descrivi C DATA "TESTO"` | testo della giornata; senza testo lo toglie |
| `descrivi C --da FILE` | più giornate insieme, da un JSON `{"2026-12-01": "testo"}` |
| `elimina NUMERO` | toglie una voce inserita a mano |
| `importa FILE` | chat esportate da claude.ai o ChatGPT (`conversations.json` o `.zip`), oppure le ore mandate da un collega |
| `attiva [--ogni ORE]` / `attiva --togli` | raccolta e cruscotto periodici a cura del sistema, anche a strumenti chiusi |
| `automatico` | chiamato dagli hook del plugin: saluta e avvia il giro in sottofondo |
| `lavora` | il giro in sottofondo: raccolta, cruscotto, analisi se serve |
| `evento utente\|ia --strumento NOME` | per gli hook di altri strumenti |

Tipi: `lavoro`, `revisione`, `extra` (fuori dalle consegne), `correzione` e `non fatturabile` (restano solo nel registro).

## Lingua

| Comando | Effetto |
|---|---|
| `lingua` | lingua in uso e lingue disponibili |
| `lingua CODICE` | la sceglie; `lingua auto` torna a quella del computer |
| `lingua CODICE --modello FILE` | scrive i testi da tradurre per una lingua nuova |
| `lingua CODICE --carica FILE` | li carica e li usa |

## Commessa

`commessa NOME` con una o più opzioni:

| Opzione | Significato |
|---|---|
| `--cliente TESTO` | nome sui documenti |
| `--lingua CODICE` | lingua dei documenti per questo cliente |
| `--criterio ore\|prodotto\|entrambi` | da cosa nasce il prezzo |
| `--prezzo N` / `--senza-prezzo` | prezzo concordato per le consegne, oppure ritorno al loro valore |
| `--ore-previste N` | ore che prevedi di dedicarci: servono agli avvisi, alla soglia interna e al consuntivo |
| `--revisioni-incluse N` | giri compresi nel prezzo |
| `--scadenza DATA` | giorno di consegna |
| `--stato "in corso\|in attesa\|conclusa"` | le commesse concluse escono dal cruscotto principale |
| `--tariffa N` | diversa da quella generale |
| `--interna sì` | lavoro tuo, non si fattura |
| `--ritenuta no` | il cliente non trattiene la ritenuta d'acconto |
| `--cartella PERCORSO` | le sessioni aperte lì dentro vanno su questa commessa; si può ripetere |
| `--parola TESTO` | lo stesso per le chat con quella parola nel titolo; si può ripetere |
| `--condivisa sì\|no\|NOME` | mette in comune le ore con i colleghi; con un nome se loro chiamano la commessa in un altro modo |
| `--persona NOME --tariffa N` | tariffa di una persona su questa commessa |
| `--capofila sì\|no` | chi tiene il preventivo di una commessa condivisa; se non è indicato, chi ne ha scritto prezzo, ore previste o valore delle consegne |
| `--cartella-comune PERCORSO` | cartella per i colleghi di questa sola commessa |
| `--logo FILE`, `--studio TESTO`, `--recapiti TESTO` | intestazione diversa da quella generale |
| `--elimina` | toglie le impostazioni, non le ore |

## Impostazioni generali

`imposta CHIAVE VALORE`

| Chiave | Partenza | Significato |
|---|---|---|
| `lingua` | quella del computer | `it`, `en`, `es`, `fr`, `de`, `pt` o una aggiunta da te |
| `studio` | | nome dell'azienda o del professionista |
| `recapiti` | | indirizzo, email, partita IVA: righe separate da `\|` |
| `logo` | | file PNG, JPG, SVG, WebP o GIF fino a 2 MB; `no` per toglierlo |
| `colore` | #0f5c6e | colore di titoli e cruscotto, scurito o schiarito se serve per leggerlo |
| `persona` | | il tuo nome, come lo vedono i colleghi nelle commesse condivise |
| `cartella_comune` | | cartella che avete già in comune (OneDrive, Dropbox, Google Drive, disco di rete); `no` per toglierla |
| `criterio` | ore | criterio delle commesse nuove |
| `tariffa` | 0 | €/ora |
| `abbonamenti_mensili` | 0 | costo totale al mese degli strumenti IA |
| `addebita_ia` | sì | con il criterio `ore` aggiunge la quota abbonamenti |
| `pc_prezzo` | 0 | prezzo del computer, senza IVA se la detrai |
| `pc_ore_vita` | 10000 | ore d'uso dopo cui prevedi di cambiarlo: circa 5 anni a tempo pieno |
| `pc_watt` | 0 | potenza media assorbita mentre lavori, monitor compresi |
| `prezzo_energia` | 0 | costo al kWh, dalla bolletta |
| `pausa_max_min` | 15 | pausa più lunga che conta ancora come lavoro |
| `presidio_max_min` | 10 | minuti per richiesta in cui stai seguendo l'IA |
| `margine_min` | 2 | minuti per scrivere la prima richiesta e leggere l'ultima risposta |
| `arrotonda_min` | 15 | passo delle ore fatturabili per giornata; 0 per non arrotondare |
| `regime` | nessuno | `ordinario`, `forfettario`, `semplice` (una sola imposta sul totale, per chi lavora fuori dall'Italia), `nessuno` |
| `nome_imposta` | IVA | nome dell'imposta nei documenti |
| `cassa` | nessuna | nome della cassa (`Inarcassa`, `Cassa Forense`…), `inps` o `nessuna` |
| `aliquota_cassa`, `aliquota_iva`, `aliquota_ritenuta` | 4%, 22%, 20% | da cambiare secondo il caso |
| `ritenuta` | sì | `no` per le società e per chi lavora con privati |
| `nota_ia` | no | riga sull'uso dell'IA in offerta e rendiconto |
| `valuta` | € | simbolo |
| `analisi` | sì | `no` per spegnere l'analisi automatica |
| `token_al_mese` | 50000 | tetto mensile dell'analisi automatica: oltre si ferma; 0 per nessun tetto |
| `limiti` | sì | chiede a Claude Code quale percentuale dell'abbonamento è usata, qualche volta al giorno e senza token; `no` per spegnerlo |
| `modello_analisi` | | nome di un modello, se non vuoi quello leggero scelto da solo |
| `analisi_con` | | `claude`, `codex` o `gemini` per farla fare sempre allo stesso; `stesso` per tornare allo strumento che ha ricevuto la richiesta |
| `saluto` | sì | riepilogo una volta al giorno all'apertura dello strumento |
