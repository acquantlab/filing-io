# filing.io

Reads a US company's SEC filings figure by figure and cites the page of every one. Built for analysts who need the
numbers of a 10-K, 10-Q, 8-K or S-1 checked and in a report in minutes, not hours.

By AC Quant Lab. Proprietary: see [LICENSE](LICENSE).

## What it does

1. **Find the document.** Search a company on SEC EDGAR (10-K, 20-F, 40-F, 10-Q, 8-K results releases, S-1/F-1
   prospectuses), paste the address of a PDF or HTML document, or upload one.
2. **Read it.** A lens moves over the original pages and highlights every figure it reads. Inline XBRL filings are
   read from their tags. Untagged PDFs and HTML are read from their tables, and scans with OCR.
3. **Check it.** Revenue, net income, diluted EPS and free cash flow are compared with the prior period, and the
   arithmetic checks are run that the figures allow (assets = liabilities + equity, the cash-flow bridge, EPS × shares,
   …). Every figure links to its page.
4. **Report it.** Download a PDF report, a PowerPoint deck with editable charts, an Excel workbook with the statements
   and formulas, or the original filing. Reports come in nine languages: English, Italian, Spanish, French, German,
   Portuguese, Russian, Chinese and Japanese.
5. **AI context (optional).** A short summary, key points by theme with their pages, and recent news with links. A
   language model writes it through OpenRouter. A number it quotes must appear in the document or in a news item it
   cites, otherwise the point is dropped.

## Accuracy

`bench/accuracy.py` reads the 269 10-K PDFs of [FinanceBench](https://github.com/patronus-ai/financebench) by rules,
with no AI. It compares every statement figure with the value the company filed in XBRL with the SEC
([companyfacts API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces)).

| Documents | Figures equal to the filed value | Main lines found |
|---|---|---|
| 269 10-K PDFs (2015–2023, 32 companies) | 100% (11,851 / 11,851) | 100% (8,214 / 8,214) |
| 54 10-Qs and earnings releases | 100% (1,959 / 1,959) | 100% (1,353 / 1,353) |
| 47 10-Ks never seen before | 100% (1,874 / 1,874) | 99.8% (1,308 / 1,310) |
| 27 releases read only with OCR | 100% (825 / 825) | 100% (567 / 567) |

Measured on 11 December 2026. FinanceBench also lists two PG&E 8-Ks as earnings releases: they report other
events and hold no statements, so they are not counted.

Here "100%" means no error is left on these documents. It does not mean no error is possible: an unusual layout can
still leave a line unread. The page of every figure is shown so that it can be checked.

## Accounts and limits

Sign-in is through [Supabase Auth](https://supabase.com/docs/guides/auth). The server only verifies the access token's
signature with the project's public keys, so it never stores a password.

| | Free | Pro | Admin |
|---|---|---|---|
| Readings a day (SEC filing, upload, pasted address, new report language) | 5 | configurable | no limit |
| AI contexts a day | 3 | configurable | no limit |

A failed request is not counted, unless it is an AI call that was already billed. Days reset at midnight UTC.
One IP address gets at most 30 readings and 10 AI contexts an hour, whatever the accounts. Anyone with the link to
an analysis can open it, with or without an account. On top of the per-user limits there is one cap on the whole
site's AI spend per day.

## Security

- **Secrets stay on the server.** The OpenRouter key and the signing secret are read only from the environment. They
  never reach the page, a log or an error message.
- **Admin rights come from the server's configuration** (`FILINGIO_ADMIN_IDS`), never from data a user can edit.
- **Tokens:** a token is refused unless all of these hold:
  - its signature checks out with Supabase's public keys (ES256, RS256 or EdDSA);
  - its audience, issuer and expiry are valid;
  - it does not belong to an anonymous user.
- **Privacy between users.** Uploads and pasted addresses become private analyses with unguessable addresses. They
  are deleted 7 days after their last use. A user's AI context is visible only to that user.
- **No server-side request forgery.** Before connecting, the server resolves every pasted address. Private, loopback,
  link-local and cloud-metadata addresses are refused. The connection goes to the checked IP, and each redirect is
  checked again. SEC downloads go only to `sec.gov` over HTTPS.
- **Documents are data, never code.** Filings are sanitised and shown in a sandboxed frame under a strict Content
  Security Policy. Excel cells are stored as text, never as formulas.
- **Caps** on upload size, PDF pages, image pixels, OCR pages, download time, queued jobs and requests per IP.

`tests/test_security.py` tests each of these points.

## Layout

```
server.py            web server (FastAPI): pages, API, limits, security headers
auth.py              verifies Supabase access tokens
usage.py             daily quotas, AI spend, per-IP rate limits (SQLite)
analyst/             the engine: sources (SEC, safe downloads), iXBRL/PDF/OCR reading, tables, statements,
                     financials and checks, AI context, PDF/PowerPoint/Excel exports, nine languages
web/                 the page: plain HTML, CSS and JavaScript modules, no build step
tests/               offline tests on synthetic documents (made-up companies and numbers)
bench/               accuracy benchmarks on real filings (need the network)
docs/design/logo/    the logo and the icons (build.js writes them)
```

## Run locally

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn server:app --reload
```

Then open http://127.0.0.1:8000. If `SUPABASE_URL` is not set, the page shows sign-in as unavailable and the API
answers "Sign in to continue." Copy `.env.example` and fill it in to sign in locally.

## Tests

```bash
.venv/bin/pip install pytest
.venv/bin/python -m pytest -q
```

## Deploy

See [DEPLOY.md](DEPLOY.md), in Italian. It covers Docker with Caddy for HTTPS, the Supabase project and the OpenRouter
key.
