# Mettere online filing.io

Servono quattro cose: un server, un dominio, un progetto Supabase per gli account e una chiave OpenRouter per l'AI.
Il sito gira in un container Docker dietro Caddy, che gestisce HTTPS da solo.

## 1. Supabase: gli account

Supabase gestisce registrazione, login, email di conferma e reset della password. Il nostro server non tocca le
password: riceve dal browser un "token" firmato da Supabase e controlla la firma con le chiavi pubbliche del progetto
(`auth.py`).

1. Crea un progetto su [supabase.com](https://supabase.com). Il piano gratuito basta per iniziare.
2. **Chiavi di firma asimmetriche.** Vai in *Project Settings → JWT Keys*. La chiave in uso deve essere di tipo
   **ECC (P-256)** o **RSA**, non "Legacy HS256 (shared secret)". I progetti nuovi le hanno già. In un progetto
   vecchio, crea una chiave standby e poi ruotala. Con la chiave legacy il server rifiuta tutti i login, perché la
   pagina delle chiavi pubbliche resta vuota.
   ([docs](https://supabase.com/docs/guides/auth/signing-keys))
3. *Authentication → Sign In / Providers → Email*:
   - lascia attivo **Confirm email**;
   - lascia disattivati gli **anonymous sign-ins**. Il server li rifiuta comunque.
4. *Authentication → URL Configuration*: imposta **Site URL** a `https://filing.io`. Senza questo, i link di
   conferma e di reset della password non tornano al sito.
5. **Email.** Il servizio email incluso in Supabase ha limiti molto bassi ed è pensato per le prove. Prima di aprire
   il sito al pubblico, collega un SMTP tuo (ad esempio Resend o Postmark) in *Authentication → Emails → SMTP
   Settings*. ([docs](https://supabase.com/docs/guides/auth/auth-smtp))
6. In *Project Settings → API* copia:
   - **Project URL** in `SUPABASE_URL`;
   - la chiave **anon / publishable** in `SUPABASE_ANON_KEY`. È pubblica per progetto: la pagina la usa per il login.

   Non copiare mai la chiave **service_role / secret**: al server non serve.
7. **Il tuo account admin.** Registrati sul sito, poi in *Authentication → Users* copia il tuo **User UID** e mettilo
   in `FILINGIO_ADMIN_IDS`. L'admin è deciso solo da questa variabile sul server: nessun dato modificabile da un utente
   può renderlo admin.
8. **Abbonamento pro**, per ora a mano e in attesa dei pagamenti. Nel *SQL Editor* esegui:

   ```sql
   update auth.users
   set raw_app_meta_data = raw_app_meta_data || '{"plan":"pro"}'::jsonb
   where email = 'cliente@esempio.com';
   ```

   L'utente non può cambiare `app_metadata`: lo può fare solo chi amministra il progetto. Il nuovo piano vale dal
   token successivo, al massimo dopo un'ora o dopo un nuovo login.
9. **Più avanti, per l'app iOS:** Apple richiede "Sign in with Apple" se offri anche altri login social. Si attiva in
   *Authentication → Providers → Apple*. Lo stesso server e gli stessi token servono anche l'app.

## 2. OpenRouter: l'AI

1. Su [openrouter.ai](https://openrouter.ai) crea una chiave e mettila in `OPENROUTER_API_KEY`.
2. **Imposta un limite di credito sulla chiave** (*Keys → Edit → Credit limit*). Ti protegge anche se il server
   avesse un bug.
3. Il modello si sceglie con `FILINGIO_AI_MODEL` (predefinito `deepseek/deepseek-chat`). Il server chiede a
   OpenRouter solo provider che non conservano i dati (`data_collection: deny`).
4. `FILINGIO_AI_DAILY_USD` fissa la spesa massima del sito al giorno, admin compreso. Superata la soglia, l'AI si
   ferma fino alla mezzanotte UTC.

## 3. Il server

Va bene una piccola VPS Linux con 2 vCPU e 4 GB di RAM, ad esempio Hetzner o DigitalOcean, con Docker installato.

1. Nel DNS del dominio crea due record A (`filing.io` e `www.filing.io`) che puntano all'IP del server.
2. Sul server:

   ```bash
   git clone <questo repository> filing-io && cd filing-io
   cp .env.example .env
   nano .env            # compila tutti i valori
   docker compose up -d --build
   ```

3. Caddy chiede da solo il certificato HTTPS. Controlla che il sito risponda su `https://filing.io/healthz`.

Aggiornare: `git pull && docker compose up -d --build`. Analisi e quote stanno nel volume `data` e restano intatte.

### Regole di sicurezza da non rompere

- La porta 8000 dell'app **non va mai esposta**. Solo Caddy deve raggiungerla, ed è già così in `compose.yaml`.
- Il file `.env` resta solo sul server: non va mai committato né condiviso.
- `FILINGIO_SECRET` è una stringa lunga e casuale (`openssl rand -hex 32`). Se la cambi, i link alle analisi private
  già condivisi smettono di funzionare.
- Un solo processo (`--workers 1`): code di lavoro e limiti per IP vivono in memoria.

## Limiti attuali

| | Gratis | Pro | Admin |
|---|---|---|---|
| Letture al giorno (ricerca SEC, upload, indirizzo incollato, cambio lingua) | 5 | `FILINGIO_PRO_READINGS` (100) | illimitate |
| Contesti AI al giorno | 3 | `FILINGIO_PRO_AI` (30) | illimitati, ma dentro il tetto di spesa giornaliero |

Le richieste fallite non vengono contate, tranne un contesto AI che OpenRouter ha già fatturato. Da uno stesso
indirizzo IP passano al massimo 30 letture e 10 contesti AI all'ora, anche con account diversi. Cercare non consuma quota, ma richiede un account. Il link di un'analisi
si apre anche senza account: così si può condividere.
