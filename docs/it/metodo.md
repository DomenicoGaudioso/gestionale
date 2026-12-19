# Come si arriva ai numeri

English: [method.md](../../skills/gestionale/references/method.md)

## Di chi è ogni richiesta

La **commessa** viene dalla cartella in cui si lavora, o da cartelle e parole associate con `commessa`.

L'**attività** si decide per ogni singola richiesta. Vale la prima indicazione disponibile:

1. ciò che ha deciso l'utente;
2. il nome già dato a quel pezzo di lavoro, riconosciuto da cartella o file modificati;
3. gli indizi così come sono: nome del ramo, numero del ticket, cartella o file;
4. se non c'è nulla, l'attività della richiesta vicina nella stessa sessione, poi il titolo della sessione, poi «Varie».

Le ore delle attività sommate danno sempre le ore della commessa.

## Quando si usa l'IA, e quanto costa

Ore, commesse e attività si riconoscono senza IA. Al modello si chiedono solo due cose:

| Cosa | Quando |
|---|---|
| un nome chiaro per un pezzo di lavoro nuovo («src.py» diventa «Verifiche») | una volta sola: da lì in poi lo riconosce il programma |
| cliente, scadenza, revisione, spesa, incasso o consegna scritti in una richiesta | solo per le richieste che contengono parole come «cliente», «entro», «speso», al massimo 12 per giro |

Se non c'è nulla di nuovo non parte nessuna chiamata. Altrimenti parte **al massimo una volta al giorno**, con un modello leggero, senza strumenti e senza le istruzioni che il programma aggiungerebbe di solito. Legge il lavoro dell'ultimo mese; per il resto c'è `analisi --tutto`.

`stato` mostra i token usati nel mese, come li dichiara il programma. Raggiunto `token_al_mese` l'analisi automatica si ferma fino al mese dopo, e le ore continuano a essere contate.

Il modello propone soltanto: cliente, scadenze, spese, incassi, revisioni e consegne vanno confermati. Ciò che ha scritto l'utente non viene mai cambiato. Nei documenti per il cliente compaiono solo nomi dati da te o dall'analisi, mai i nomi dei file.

## Valore del prodotto

La commessa si scompone in consegne, come le voci di un computo.

- Una consegna vale **prezzo unitario × quantità**. Se il prezzo manca, vale le **ore di riferimento × quantità × tariffa**: le ore di riferimento sono quelle che un lavoro così richiede di norma nel mestiere, non quelle impiegate.
- Gli **adeguamenti** sono percentuali sul totale delle consegne, ognuna con un motivo: urgenza, responsabilità, diritti ceduti, cliente abituale. Si sommano fra loro.
- Se c'è un **prezzo concordato**, vale quello. Nei documenti con `--con-prezzi` viene ripartito sulle consegne in proporzione al loro valore.

Esempio: relazione 500 €, due tavole da 3 ore a 50 €/ora, urgenza +10%. 500 + 300 = 800 €, più 80 € fanno 880 €.

## I tre criteri

| Criterio | Compenso |
|---|---|
| `ore` | ore fatturabili × tariffa, più la quota abbonamenti se `addebita_ia` è attivo |
| `prodotto` | prezzo concordato o valore delle consegne, più le revisioni oltre quelle comprese |
| `entrambi` | come `prodotto`, più le ore di tipo `extra` × tariffa |

Le spese da addebitare si aggiungono sempre a parte. Con `prodotto` le ore extra non si fatturano: il cruscotto avvisa se ce ne sono.

## Soglia interna e resa

Servono a te, non al cliente.

- **Soglia interna** = il maggiore fra ore fatturabili e ore previste × tariffa, più quota abbonamenti, costi del computer e spese a tuo carico. Sotto questa cifra il lavoro rende meno della tua tariffa.
- **Resa per ora** = (compenso − quota abbonamenti − costi del computer − spese a tuo carico) ÷ ore. Usa il maggiore fra ore lavorate e ore previste.
- **Rientro per il cliente**, se conosci il beneficio annuo = compenso ÷ beneficio di un mese. È un argomento a sostegno del prezzo.

## Preventivo e consuntivo

`consuntivo` dice se si è andati oltre e perché. Sono problemi diversi, con rimedi diversi.

| Esito | Quando | Rimedio |
|---|---|---|
| Preventivo basso | il prezzo non copre le ore previste, o il lavoro ha preso più ore di quelle che il prezzo copre | il prossimo prezzo |
| Preventivo sottostimato | il lavoro previsto ha preso più ore di quelle stimate | la prossima stima |
| Budget sforato | le ore in più vengono soprattutto da revisioni, extra e correzioni | concordare prima come si pagano |
| Pagato meno del dovuto | l'incasso finale è sotto l'importo dovuto | condizioni e cliente |
| Resa bassa | l'incasso rende meno della tua tariffa, senza altre cause | |

- Il **limite** sono le ore previste. Se mancano, le ore che il prezzo copre: (prezzo − costi tuoi) ÷ tariffa. Se nemmeno il prezzo si conosceva, quelle coperte dall'**incasso**, che puoi segnare anche solo alla fine.
- Ore oltre il limite = **sottostimate** (lavoro previsto oltre il limite) + **aggiunte** (il resto). L'esito nomina la parte più grande.
- Le ore che il cliente paga a parte non consumano il preventivo.
- **Resa effettiva**, a commessa conclusa = (incasso − spese addebitate − costi tuoi) ÷ ore lavorate. Se non c'è un incasso segnato si usa il fatturato.
- Una stima superata può anche voler dire che ti sei dilungato. Se capita in più commesse è la stima; se capita in una sola, guarda le ore delle attività.

Esempio: 10 ore previste, 13 lavorate. Se 3 sono correzioni, il budget è stato sforato. Se sono tutte di lavoro previsto, la stima era bassa.

## Ore della persona

Ogni registro diventa una sequenza di turni: una richiesta scritta da una persona e il lavoro dell'IA che ne segue.

1. **Mentre l'IA lavora** contano al massimo i primi 10 minuti di ogni richiesta (`presidio_max_min`). Il resto è elaborazione automatica e non è tempo tuo.
2. **Tra la risposta e la richiesta successiva** il tempo conta se non supera 15 minuti (`pausa_max_min`): è lettura, prova, ragionamento. Oltre è una pausa e non conta per niente.
3. **All'inizio e alla fine** di ogni periodo di lavoro si aggiungono 2 minuti (`margine_min`).
4. **Sessioni in parallelo**: il tempo si divide in parti uguali fra le attività in corso in quel momento. Un'ora di orologio resta un'ora.
5. **Richieste automatiche** (script, attività pianificate, agenti) non contano come presenza.
6. Il tempo a cavallo della mezzanotte va diviso fra i due giorni.

Esempio: richiesta alle 10:00, risposta alle 10:05, nuova richiesta alle 10:15, risposta alle 10:18. Fanno 2 + 18 + 2 = 22 minuti.

È una stima prudente: il lavoro fuori dall'IA va aggiunto con `registra`.

Le **ore fatturabili** sono arrotondate al quarto d'ora più vicino per giornata, commessa e tipo (`arrotonda_min`). Non si fatturano le commesse interne e i tipi `correzione` e `non fatturabile`.

## Quota degli abbonamenti

Il costo mensile si divide fra tutte le commesse, interne comprese, in proporzione ai token usati in quel mese. Per il mese in corso si conta solo la parte maturata.

I token non sono tutti uguali, quindi si pesano con le proporzioni dei listini pubblici: letti per la prima volta 1, riletti dalla memoria della conversazione 0,1, scritti 5.

Esempio: la commessa A ha 200.000 token nuovi, 4.000.000 riletti e 40.000 scritti: 200 + 400 + 200 = 800 mila. La commessa B pesa 200 mila. A si è presa l'80% del mese: con 100 € di abbonamenti, 80 €.

Il lavoro senza conteggio dei token, come le chat importate, si stima dalle ore, al ritmo medio del mese. Se non si conosce nessun token, si divide secondo le ore.

## Percentuale dell'abbonamento

Claude Code e Codex dichiarano quanto del limite settimanale è usato: Codex nei suoi registri, Claude Code con il comando `/usage`. Il confronto con i token usati negli stessi giorni dice quanto vale il limite intero e quanta parte se n'è presa ogni commessa.

Esempio: è usato il 40% e il lavoro della settimana pesa 1.000 mila. Il limite intero vale 2.500 mila, e la commessa A si è presa il 32% di uno. Oltre il 100% la commessa ha preso più di una settimana.

- È una stima: nessun fornitore pubblica come conta, e i modelli pesano in modo diverso.
- Se usi lo stesso abbonamento anche altrove, nelle chat o su un altro computer, parte della percentuale è loro, e i valori delle commesse risultano alti.
- Usa le ultime quattro settimane lette, e parte da un 3% usato, perché gli strumenti arrotondano ai numeri interi.

## Previsione

Token per ora delle commesse passate × ore di quella nuova. Una commessa con almeno tre ore sue si prevede al suo stesso ritmo. Minimo e massimo vengono dalle singole commesse; da cinque in su si lasciano fuori i due estremi.

La parte di un mese confronta la previsione con il tuo uso abituale: la media degli ultimi tre mesi, quando c'è almeno una settimana di lavoro.

I token si contano dalla versione 0.8, e prima fin dove arrivano i registri ancora sul computer: Claude Code di norma li tiene 30 giorni. Copilot dichiara i token letti solo alla chiusura della sessione.

## Lavoro di più persone

Ognuno tiene il suo registro. Per le commesse condivise il programma scrive, nella cartella in comune, un file a persona con i totali di ogni giornata; gli altri li sommano.

- Le ore di due persone si sommano anche se contemporanee: sono due ore di lavoro. Le sessioni parallele di una stessa persona si dividono il tempo, come sempre.
- Le ore sono confrontabili se le pause si contano allo stesso modo: `gruppo` avvisa quando `pausa_max_min`, `presidio_max_min` o `margine_min` sono diversi.
- **Quota con il criterio `ore`** = valore delle proprie ore fatturabili ÷ valore di quelle di tutti. Ognuno con la sua tariffa, se c'è.
- **Quota con `prodotto` ed `entrambi`**: il prezzo di ogni consegna si divide fra chi ha lavorato all'attività con lo stesso nome, in proporzione alle ore. Una consegna a cui non risulta nessuno segue il valore di tutte le ore. Le ore pagate a parte vanno a chi le ha fatte.
- Il **compenso** diviso è quello dovuto, senza spese; per una commessa conclusa, quello incassato.
- Token, abbonamenti e costi del computer restano di ognuno: non si condividono e non cambiano la divisione.
- Ore previste, scadenza e giri di revisione sono della commessa: quelli di chi tiene il preventivo valgono per tutti.
- Le consegne segnate da un collega diventano proposte da confermare.

Esempio: relazione da 3.000 € fatta da Anna da sola, tavole da 1.000 € con 2 ore di Anna e 6 di Luca. Ad Anna 3.000 + 250 = 3.250 €, a Luca 750 €.

Se la cartella non si raggiunge vale l'ultima copia ricevuta. La divisione è una proposta: decidetela insieme, perché le ore non dicono tutto, a partire dalla responsabilità.

## Costi del computer

- **Ore d'uso**: il tempo in cui eri al lavoro con l'IA, più quello in cui l'IA lavorava da sola. Due attività insieme se lo dividono: un'ora resta un'ora. Le ore aggiunte con `registra` contano solo con `--pc`.
- **Usura** = prezzo ÷ ore di vita previste × ore d'uso.
- **Energia** = potenza media ÷ 1000 × ore d'uso × prezzo al kWh.

Esempio: un computer da 1.800 € previsto per 10.000 ore costa 0,18 € all'ora di usura. Con 150 W e 0,30 €/kWh se ne aggiungono 0,045. Per 40 ore d'uso fanno 9 €.

- La potenza media cambia molto: in genere poche decine di watt per un portatile, 100–200 per un fisso, di più se la scheda grafica lavora, per esempio con modelli IA in locale. Un misuratore da presa dà il valore vero.
- Sono costi tuoi: entrano in soglia interna, resa e consuntivo, mai nei documenti per il cliente.
- L'uso registrato parte dai primi registri raccolti: il tempo passato al computer senza IA non c'è.
- Prezzo e potenza valgono per tutte le commesse, anche passate: se cambi computer, si ricalcolano tutte con i valori nuovi.

## Avvisi del cruscotto

| Avviso | Quando |
|---|---|
| Scadenza | mancano 7 giorni o meno, oppure è passata, e restano consegne |
| Ore | usate all'80% di quelle previste o coperte dal prezzo |
| Preventivo o budget | un esito del consuntivo, vedi sopra |
| Prezzo | manca, oppure rende meno della tariffa |
| Ore extra | ci sono ore extra con il criterio `prodotto` |
| Revisioni | oltre quelle comprese |
| Da fatturare | tutto pronto o consegnato, o commessa conclusa, con un importo residuo |
| Ferma | nessuna attività da 10 giorni |

## Prospetto di fattura

Con `regime semplice` si aggiunge una sola imposta, con nome e aliquota scelti da te, al totale di compenso e spese. Serve a chi lavora fuori dall'Italia. Gli altri due regimi sono italiani:

| | Ordinario | Forfettario |
|---|---|---|
| Cassa professionale | su compenso e rimborsi | su compenso e rimborsi |
| Rivalsa INPS 4% | sul compenso | sul compenso |
| IVA | su compenso, rimborsi e cassa | no |
| Ritenuta 20% | sul compenso (e sulla rivalsa INPS), non sui rimborsi analitici | no |
| Bollo 2 € | no | oltre 77,47 € |

I rimborsi delle spese sono trattati come analitici e documentati. I rimborsi chilometrici forfettari seguono un'altra regola: vanno nel compenso. È un prospetto indicativo per l'Italia, da verificare con il commercialista.
