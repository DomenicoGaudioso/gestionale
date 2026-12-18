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
| cliente, scadenza, revisione, spesa o consegna scritti in una richiesta | solo per le richieste che contengono parole come «cliente», «entro», «speso», al massimo 12 per giro |

Se non c'è nulla di nuovo non parte nessuna chiamata. Altrimenti parte **al massimo una volta al giorno**, con un modello leggero, senza strumenti e senza le istruzioni che il programma aggiungerebbe di solito. Legge il lavoro dell'ultimo mese; per il resto c'è `analisi --tutto`.

`stato` mostra i token usati nel mese, come li dichiara il programma. Raggiunto `token_al_mese` l'analisi automatica si ferma fino al mese dopo, e le ore continuano a essere contate.

Il modello propone soltanto: cliente, scadenze, spese, revisioni e consegne vanno confermate. Ciò che ha scritto l'utente non viene mai cambiato. Nei documenti per il cliente compaiono solo nomi dati da te o dall'analisi, mai i nomi dei file.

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

- **Soglia interna** = il maggiore fra ore fatturabili e ore previste × tariffa, più quota abbonamenti e spese a tuo carico. Sotto questa cifra il lavoro rende meno della tua tariffa.
- **Resa per ora** = (compenso − quota abbonamenti − spese a tuo carico) ÷ ore. Usa il maggiore fra ore lavorate e ore previste.
- **Rientro per il cliente**, se conosci il beneficio annuo = compenso ÷ beneficio di un mese. È un argomento a sostegno del prezzo.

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

Il costo mensile si divide fra tutte le commesse, interne comprese, in proporzione alle ore passate con l'IA in quel mese. Per il mese in corso si conta solo la parte maturata.

## Avvisi del cruscotto

| Avviso | Quando |
|---|---|
| Scadenza | mancano 7 giorni o meno, oppure è passata, e restano consegne |
| Ore previste | usate all'80%, oppure superate |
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
