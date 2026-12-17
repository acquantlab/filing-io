# filing.io v0.2: un portale (Home, Confronta, Chiedi, Archivio)

Data: 17 dicembre 2026. Stato: in attesa di approvazione.

## Perché

Oggi filing.io fa una cosa sola: legge un bilancio alla volta, con la lente sulle pagine e una citazione per ogni
cifra. Le richieste sono quattro:

- rendere l'app più facile da navigare e più accattivante;
- trasformarla in un portale con più servizi ("un multi task tool");
- confrontare due o più società, sia scegliendo i dati sia con una domanda libera all'AI, e scaricare il confronto
  come file;
- togliere il pulsante "Chiudi filing.io": l'app si chiude quando si chiude la sua pagina.

Alla fine va pubblicata la nuova versione. Il README va aggiornato con quello che l'app mostra.

## Obiettivi

- **Portale.** Una barra con le sezioni Home, Confronta, Chiedi e Archivio, raggiungibili con un clic da ogni schermata.
- **Confronta.** Da 2 a 8 società. I dati si scelgono con regole, senza AI, scrivendoli nelle 9 lingue o scegliendo
  un gruppo pronto.
- **Chiedi.** Una domanda libera. L'AI dell'utente risponde usando solo le cifre lette, e ogni numero della risposta
  viene verificato.
- **Download** di ogni confronto e di ogni risposta: Excel, PDF, PowerPoint con grafici modificabili e CSV.
- **La promessa resta.** Ogni numero nel confronto viene da un bilancio letto ed è citato alla sua pagina, e la
  pagina si apre con un clic.
- **Pulsante di chiusura.** "Chiudi filing.io" sparisce dalle Impostazioni, in tutte le lingue.
- **Copertura.** Tutto funziona nelle 9 lingue, con i temi chiaro e scuro e sulle finestre strette.
- **README** con le nuove schermate. Viene pubblicata la versione v0.2.0.

## Non obiettivi (per ora)

- Storico pluriennale, con l'API `companyfacts` della SEC. Potrà venire dopo.
- Conversione tra valute.
- Watchlist o avvisi di nuovi bilanci. È un possibile servizio successivo.
- Una finestra nativa: l'app resta una pagina del browser.

## Anti-obiettivi (fallimento anche se "funziona")

- Un numero nel confronto che non sia stato letto da un bilancio, o che non si possa ricondurre alla sua pagina.
- L'AI che scrive un numero che non è tra le cifre lette.
- Un peggioramento del lettore con la lente, o della sicurezza: token, controllo dell'origine, solo `127.0.0.1`.
- Un passo di build per il front-end. Resta HTML, CSS e JavaScript semplici, e i grafici sulla pagina sono SVG
  scritti a mano.

## Approcci

**Da dove vengono i dati del confronto**

| | Approccio | Pro | Contro |
|---|---|---|---|
| A ✅ | L'ultimo bilancio di ogni società (10-K/20-F/40-F, oppure 10-Q), letto dal motore che c'è già | Ogni numero ha la sua pagina. Sono gli stessi numeri del lettore. La cache viene riusata. | Solo due periodi. La prima lettura di una società richiede qualche secondo. |
| B | L'API `companyfacts` della SEC | Molti anni di storico, veloce | Nessuna pagina citata. È una seconda fonte, che può dare numeri diversi da quelli del lettore. |
| C | A più B | Storico e citazioni insieme | Più complesso. Si può fare dopo. |

Scelto A, che mantiene la promessa dell'app.

**Come si interroga.** Si può fare solo con regole, solo con l'AI, oppure con **entrambi** (✅, scelta tua). Senza
un'AI collegata, Confronta funziona comunque e Chiedi rimanda alle Impostazioni.

**La struttura del portale.** Due possibilità:
- ✅ **Schede nella barra in alto.** Il lettore resta a tutto schermo.
- **Barra laterale.** Toglie larghezza alla pagina sotto la lente, quindi è scartata.

## Il design, come lo incontra l'utente

### La barra (in ogni schermata)

```
[◆ filing.io]  Home  Confronta  Chiedi  Archivio            ● Claude API   IT ▾   ⚙ Impostazioni
```

- La scheda attiva è sottolineata in blu.
- Nel lettore le schede restano. I comandi della lettura restano nella pillola in basso.
- Sotto i 640 px le schede diventano icone.
- Il tasto `/` mette il cursore nel campo di ricerca della sezione in cui sei.
- **Lingua dell'interfaccia** (`IT ▾`): un menu compatto nella barra, sempre visibile. Sostituisce il piè di pagina
  di oggi.
- **Tema e lingua dei report** vanno nelle Impostazioni, in una sezione "Aspetto". La lingua del report resta anche
  nel menu "Altro" del lettore.

### Home

```
             Cosa vuoi fare oggi?
  ┌──────────────────────────────────────────────────────────┐
  │ 🔍  Società, ticker o indirizzo di un documento           │
  └──────────────────────────────────────────────────────────┘
  Prova:  AAPL   MSFT   NVDA   Ford vs GM          oppure trascina un PDF

  ┌ Leggi ────────┐ ┌ Confronta ─────┐ ┌ Chiedi ─────────┐ ┌ Archivio ──────┐
  │ Un bilancio,  │ │ 2–8 società,    │ │ Una domanda      │ │ Tutto ciò che   │
  │ cifra per     │ │ i dati che      │ │ libera all'AI,   │ │ hai letto e     │
  │ cifra         │ │ scegli          │ │ numeri verificati│ │ confrontato     │
  └───────────────┘ └─────────────────┘ └──────────────────┘ └─────────────────┘

  Riprendi
  [Apple 10-K FY2026]  [Confronto: AAPL·MSFT·GOOGL – margini]  [NVIDIA 10-Q Q3]
```

- **Il campo** fa quello che fa oggi: una società, un indirizzo o un file.
- **Ogni società nei risultati** ha tre azioni: *Leggi l'ultimo bilancio*, *Tutti i documenti ▾* e *+ Confronta*.
  L'ultima aggiunge la società al confronto.
- **I suggerimenti "Prova"** partono con un clic. "Ford vs GM" apre Confronta con le due società.
- **"Riprendi"** mostra come schede gli ultimi documenti letti e gli ultimi confronti e domande. Sono salvati nel
  browser, come i "recenti" di oggi.

### Confronta (`/compare?c=AAPL,MSFT&m=net_margin,debt&p=annual`)

```
  Società   [Apple ✓] [Microsoft ●●○ 60%] [Alphabet ✓]  [+ Aggiungi]      Periodo: (Annuale) Trimestrale
  ┌──────────────────────────────────────────────────────────────────────────────────────┐
  │ Cosa vuoi confrontare?  es. margine netto, debito, FCF — oppure fai una domanda       │
  └──────────────────────────────────────────────────────────────────────────────────────┘
  Gruppi:  Dimensione  Crescita  Redditività  Solidità  Cassa      Scelti: [Margine netto ×] [Debito ×]

  Margine netto                                   FY sett. 2026 · FY giu. 2026 · FY dic. 2025
  Apple      ███████████████████████  26,9 %  (+1,2 pt)   p. 28
  Microsoft  ██████████████████████████ 35,8 % (−0,6 pt)  p. 47
  Alphabet   ███████████████████  28,6 %  (+4,6 pt)       p. 52
  …
  [Tabella]  [Grafici]                           Scarica ▾  Excel · PDF · PowerPoint · CSV
```

**Le società**
- Le aggiungi in due modi:
  - cercandole su SEC EDGAR;
  - **dall'Archivio**, cioè qualsiasi documento già letto, compreso un PDF caricato (per esempio una società
    europea).
- Ogni scheda mostra l'avanzamento della lettura. Una società già letta compare subito.
- In caso di errore la scheda è rossa, con il motivo e "Riprova".

**Il periodo**
- *Annuale* (predefinito): 10-K, 20-F o 40-F.
- *Trimestrale*: 10-Q.

**I dati: il campo "Cosa vuoi confrontare?"**
- Mentre scrivi, propone le voci del catalogo. Riconosce i sinonimi nelle 9 lingue e le sigle (FCF, EPS, ROE).
- Le voci scelte diventano chip. I gruppi pronti aggiungono più voci insieme.
- **Se il testo è una domanda** (finisce con "?", oppure nessuna voce corrisponde), compare il pulsante
  **Chiedi all'AI**, che manda la domanda a Chiedi con le società di questo confronto.

**Il catalogo**
- Le circa 33 voci di oggi (`analyst/financials.py` `METRICS`).
- Gli indici di oggi (`derive`): margini, FCF, copertura degli interessi, current ratio, debito/attivo…
- La crescita anno su anno.
- Quattro indici nuovi, calcolati con regole dalle stesse cifre: ROE, ROA, debito netto, debito/patrimonio.
- Ogni indice cita le pagine delle cifre da cui è calcolato.

**Il risultato**
- **Una voce:** una classifica a barre. Ogni riga ha il valore, la variazione sul periodo precedente e la pagina.
- **Più voci:** una tabella società × voci. Il valore migliore e il peggiore di ogni voce sono evidenziati
  (il verso "migliore" dipende dalla voce). La vista *Grafici* mostra un piccolo grafico per voce.
- **La pagina citata** ("p. 28") apre il documento di quella società nel lettore, già su quella pagina.

**Le note sopra il risultato**
- Il periodo di ogni società.
- Le valute diverse: un avviso, e nessuna conversione. Gli indici in percentuale restano confrontabili.
- Una voce che un bilancio non riporta compare come "—", con una nota.

**Lingua.** Le società vengono lette nella lingua del report scelta, la stessa del lettore, così un documento
già letto non viene riletto. Le cifre non cambiano con la lingua.

**L'indirizzo** contiene società, voci e periodo, quindi si può salvare nei preferiti. L'ultimo confronto va in
"Riprendi" e in Archivio.

**I download**, nella lingua del report:
- **Excel:**
  - un foglio per il confronto, con il link al documento di ogni cella;
  - un foglio di dettaglio per ogni società, con cifra, periodo e pagina;
  - celle scritte come testo o numero, mai come formula (la regola di oggi).
- **PDF:** titolo, tabella, un grafico per voce e le fonti (documento, data, pagine).
- **PowerPoint:** copertina, una slide per voce con il grafico a barre modificabile, una slide con la tabella.
- **CSV:** la tabella.

### Chiedi (`/ask`)

```
  Fai una domanda sulle società
  ┌──────────────────────────────────────────────────────────────────────────────┐
  │ Chi ha il margine operativo più alto tra Apple, Microsoft e Alphabet?        │
  └──────────────────────────────────────────────────────────────────────────────┘
  Esempi: "Chi è più indebitato tra Ford e GM?" · "Come cresce NVIDIA rispetto ad AMD?"

  ① Capisco la domanda  ② Leggo 3 bilanci  ③ Scrivo la risposta          (passi con avanzamento)

  Risposta  · scritta da Claude API, numeri verificati sui bilanci
  Microsoft ha il margine operativo più alto, 45,6 % [p. 47], davanti ad Alphabet …
  ─ tabella e grafico delle voci usate (lo stesso componente di Confronta)
  [Apri in Confronta]                                Scarica ▾  Excel · PDF · PowerPoint · CSV
```

1. **Capire la domanda.** L'AI restituisce un JSON con le società nominate, le voci del catalogo (solo chiavi
   valide) e il periodo.
   - Se arrivi da Confronta, le società di quel confronto sono già incluse.
   - Ogni società viene cercata su SEC e si prende la prima corrispondenza. La risposta mostra
     "Ho inteso: Apple Inc. (AAPL)", con un link per cambiarla.
2. **Leggere i bilanci** con lo stesso motore di Confronta.
3. **Rispondere.** L'AI riceve la domanda e le cifre: etichette, valori, periodi, pagine. Scrive una risposta breve
   e qualche punto, ognuno con le sue citazioni.
4. **Verifica.** Ogni numero della risposta deve comparire tra le cifre date. Una frase che non supera il controllo
   viene tolta. È la stessa regola del contesto AI di oggi (`reader.py`).
5. **Il risultato:** la risposta, poi la tabella e il grafico delle voci usate, "Apri in Confronta" e i download.
   Nei file la risposta è una sezione marcata "AI".

- **Senza AI collegata:** un messaggio, il link alle Impostazioni e il link a Confronta.
- **Cosa riceve l'AI:** solo la domanda e le cifre, non il testo dei documenti. La sezione Privacy del README lo
  dice.

### Archivio (`/library`)

- **Tutti i documenti letti su questo computer**, raggruppati per società: documento, periodo, lingua, data di
  lettura. Il server li elenca da `~/.filing-io`:
  - i documenti SEC pubblici;
  - i documenti privati di questo utente (caricati o incollati), che seguono la regola dei 30 giorni di `KEEP_PRIVATE_DAYS`.
- **Azioni:** Apri, + Confronta, Scarica, Rimuovi. Rimuovi cancella dalla cache, e un documento SEC si può
  rileggere.
- **Confronti e domande recenti**, salvati nel browser.
- Un campo per filtrare.

### Aspetto (tutte le schermate)

- **Stessa identità:** Geist, il blu come unico colore d'accento, temi chiaro e scuro.
- **Rifinitura:**
  - le schede di servizio hanno un'icona e una riga di testo, e si sollevano leggermente al passaggio del mouse;
  - stati vuoti con un'icona, una frase e un'azione;
  - righe scheletro durante il caricamento al posto della schermata vuota;
  - una scala di spaziature unica;
  - transizioni brevi, spente con `prefers-reduced-motion`.
- **Contrasto AA** nei temi chiaro e scuro.

### Chiusura dell'app

- Il pulsante "Chiudi filing.io" sparisce dalle Impostazioni, e con lui i testi `set_quit` e `quit_done` nelle
  9 lingue.
- La chiusura quando si chiude l'ultima pagina c'è già dalla v0.1.3 (`server.should_quit`, circa 10 s). Resta com'è
  ed è coperta da un test.
- `/api/quit` resta, perché lo usano l'installer e "Aggiorna ora".

## Vincoli

- Python 3.12, FastAPI, nessuna dipendenza nuova. Le esportazioni usano reportlab, python-pptx e XlsxWriter, che ci
  sono già.
- Sicurezza come oggi. Ogni endpoint nuovo passa da `guard` (token e origine). Gli input sono validati:
  - al massimo 8 società;
  - solo chiavi del catalogo;
  - una domanda di al massimo 1000 caratteri.
- SEC: il limite di richieste e lo user agent di oggi. Le letture vanno in parallelo nel pool che c'è
  (`config.WORKERS`).
- Testi nuovi in 9 lingue: interfaccia in `web/i18n.js`, report in `analyst/locales/*.json`.
- I test esistenti restano verdi. CI su macOS, Windows e Linux.

## Rilascio

1. Test locali.
2. Push del branch e CI verde.
3. Merge su `main`.
4. "Publish a version" con **v0.2.0**: è una funzione nuova, quindi cambia la versione minore.
5. Controllo che la release esista su GitHub.

## Lasciato a chi costruisce

- I nomi interni (`analyst/compare.py` per catalogo, sinonimi e tabella; i builder di esportazione del confronto) e
  la forma degli endpoint (`/api/compare…`, `/api/ask`, `/api/library`).
- Il collegamento diretto a una pagina nel lettore (`/a/<id>?p=N`).
- Lo schema JSON delle due chiamate AI.
- I valori esatti di spaziature e misure, dentro la scala esistente (4 dimensioni di testo).

## Scelte fatte da me (da controllare)

- Quattro schede (Home, Confronta, Chiedi, Archivio). Chiedi è una sezione a sé, per farla trovare.
- Da 2 a 8 società. Annuale come predefinito.
- Quattro indici nuovi (ROE, ROA, debito netto, debito/patrimonio).
- La lingua dell'interfaccia nella barra, il tema nelle Impostazioni.
- I confronti recenti salvati nel browser, non sul server.
- Le schermate del README fatte con dati SEC reali. Chiedi viene mostrato solo nello stato iniziale: qui non ho
  un'AI collegata, e non metto una risposta inventata.
