# filing.io

**Reads US companies' SEC filings figure by figure, cites the page of every figure, and compares companies side by
side.**

filing.io has four services:
- **Read.** Open a 10-K: in a few seconds every figure is read and marked on the real pages, next to the statements.
  Click a line and the page goes to where its number is printed. The statements are checked, and you can download
  them as a PDF report, slides or an Excel workbook, with every number linked to its page.
- **Compare.** Put 2 to 8 companies side by side, on the figures you name or pick. Every figure is cited to its page,
  and the comparison downloads as Excel, PDF, PowerPoint or CSV.
- **Ask.** Ask a question in your own words, to the AI you bring. Every number in its answer is checked against the
  filings.
- **Library.** Everything read on this computer, ready to open, compare or remove.

It runs on your own computer, needs no account, and is open source.

<p align="center"><img src="docs/screenshots/reading.gif" width="820" alt="Apple's 10-K read in about a second: the steps of the reading, then its pages with every figure marked beside the statements; clicking Net income takes the page to it"></p>

[![tests](https://github.com/acquantlab/filing-io/actions/workflows/test.yml/badge.svg)](https://github.com/acquantlab/filing-io/actions/workflows/test.yml)
[![licence: Apache-2.0](https://img.shields.io/badge/licence-Apache--2.0-blue)](LICENSE)
![macOS · Windows · Linux](https://img.shields.io/badge/runs%20on-macOS%20%C2%B7%20Windows%20%C2%B7%20Linux-lightgrey)

## Install

You paste one line into a terminal, once. After that, filing.io is an app like any other, and you never need the
terminal again.

**macOS and Linux** (Terminal):

```bash
curl -LsSf https://raw.githubusercontent.com/acquantlab/filing-io/main/install.sh | sh
```

**Windows** (PowerShell):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://raw.githubusercontent.com/acquantlab/filing-io/main/install.ps1 | iex"
```

The installer opens filing.io when it finishes. After that, open it like any other app:

- **macOS:** Launchpad or Spotlight
- **Windows:** the Start menu or the desktop
- **Linux:** the applications menu

It opens in your browser at `http://127.0.0.1:8765`, an address only your computer can reach. When you close its page,
it closes itself a few seconds later (after it finishes a document it is still reading): there is nothing else to quit.

**What you need first:** nothing. The installer gets its own Python with [uv](https://github.com/astral-sh/uv), and it
checks uv's download against its SHA-256.

**Where it goes:** everything goes into one folder, `~/.filing-io` (on Windows, `%USERPROFILE%\.filing-io`). It takes
about 700 MB.

**Systems:** macOS 13 or later, Windows 10 and 11, and Linux on x64 or arm64.

**Updates:** automatic. The install line installs the latest version published on GitHub
([Releases](https://github.com/acquantlab/filing-io/releases)). After that, filing.io looks for a newer version at most
twice a day while it runs, and at once with Settings → Check for updates. A new version is downloaded in the
background, and a note at the top of the page says it is ready. It is installed when you close filing.io, or at once
with Settings → Update now, which then opens filing.io again. If an update fails, the version you have stays. Settings
shows the version you have.

**Will macOS or Windows block it?** Usually no. Gatekeeper on macOS and SmartScreen on Windows check programs that a
browser downloaded, because the browser marks them as "downloaded from the internet". The install line downloads with
`curl` and PowerShell, which add no such mark, so there is nothing for Gatekeeper or SmartScreen to check
([Apple](https://support.apple.com/guide/security/sec5599b66df),
[Palo Alto Networks Unit 42](https://unit42.paloaltonetworks.com/gatekeeper-bypass-macos)). CI tests every change on
macOS, Windows and Linux: it installs the app, checks that no installed file carries that mark, and opens the app
from its icon.

There is one exception. Windows 11's **Smart App Control** blocks any program without a publisher's signature, whether
or not it was downloaded ([Microsoft](https://support.microsoft.com/en-us/topic/what-is-smart-app-control-285ea03d-fa88-4d56-882e-6698afdb7003)).
Python and its packages carry no such signature. If Smart App Control is on, the installer warns you, and filing.io
may not open. It is off on most computers. You can check in Windows Security → App & browser control.

**Uninstall:** on macOS and Linux, run this line:

```bash
curl -LsSf https://raw.githubusercontent.com/acquantlab/filing-io/main/install.sh | sh -s -- --uninstall
```

On Windows, run `$env:FILINGIO_UNINSTALL = 1` first, then the install line, in the same window.

## What it does

<p align="center"><img src="docs/screenshots/home.png" width="820" alt="The Home page: search a company, or pick up what you opened last"></p>

The bar at the top leads to the four services: Home (where you read a filing), Compare, Ask and Library. Each one has
its own address, so the browser's back button and bookmarks work.

### Read a filing

<p align="center"><img src="docs/screenshots/search.png" width="49%" alt="Search a company"> <img src="docs/screenshots/statements.png" width="49%" alt="The statements beside the page, each line with its page"></p>

1. **Find the document.** Search a company on SEC EDGAR. You can open these filings:
   - annual reports: 10-K, 20-F and 40-F
   - quarterly reports: 10-Q
   - results releases filed as 8-K
   - IPO prospectuses: S-1 and F-1

   You can also paste the address of a PDF or HTML document, or drop a file on the page.
2. **Read it.** While it reads, the screen lists each step as it happens. Then every figure is marked on the
   original pages, and each line of the statements takes you to its number on the page. How a figure is read depends
   on the document:
   - **Inline XBRL filings:** from their tags.
   - **PDF and HTML:** from their tables.
   - **Scans:** with OCR, run on your computer.
3. **Check it.** Revenue, net income, diluted EPS and free cash flow are compared with the prior period. Every check
   the figures allow is run, such as these:
   - assets = liabilities + equity
   - the cash-flow bridge
   - EPS × shares

   Every figure links to its page.
4. **Report it.** You can download any of these:
   - a PDF report
   - a PowerPoint deck with editable charts
   - an Excel workbook with the statements and their formulas
   - the original filing

   Reports come in nine languages: English, Italian, Spanish, French, German, Portuguese, Russian, Chinese and
   Japanese. The interface comes in the same nine.

The figures are read by rules, with no AI, so the same document always gives the same numbers.

### Compare companies

<p align="center"><img src="docs/screenshots/compare.png" width="820" alt="Apple, Microsoft and Alphabet compared on revenue, net margin, ROE and debt to equity, each figure with its page"></p>

1. **Add the companies**, 2 to 8 of them. Search SEC EDGAR by name or ticker, or pick a document you already read.
   You can choose the annual or the quarterly report. On Home, **+ Compare** next to a search result adds that
   company.
2. **Choose the figures.** Type them in your own words, in any of the nine languages, such as "net margin, debt".
   Or pick a group: Size, Growth, Profitability, Financial strength or Cash. There are 54 figures:
   - lines of the statements, such as revenue, net income, debt and free cash flow
   - margins, ROE, ROA, net debt, debt to equity, the current ratio and interest coverage
   - growth on the prior period
3. **Read the comparison**, as a table or as charts. The best value of each figure is in green. With three
   companies or more, the worst is in red. Each figure shows its change on the prior period, and its page: **p. 32**
   opens that company's filing at that page. A ratio cites the pages of the figures it comes from.
4. **Download it** as one of these:
   - an Excel workbook: the values, the page of every figure, and the sources
   - a PDF report, with a chart for each figure
   - a PowerPoint deck, with a chart for each figure
   - a CSV file

A note says when the companies' periods differ. Currencies are never converted: a note names them, and amounts in
different currencies are not ranked. A company whose filing has no statements shows "—", and a note names it.

The address keeps the comparison, for example `/compare?c=AAPL,MSFT&m=net_margin,debt`, so you can bookmark it.

### Ask a question

Type a question such as "Who is more profitable, Apple or Microsoft, and who carries more debt?". Then this happens:

1. The AI you connected (see [AI context](#ai-context-bring-your-own)) chooses the companies and the figures.
2. filing.io finds the companies on SEC EDGAR and reads their filings by rules, as Compare does.
3. The AI answers from those figures only. Every number in its answer must be one of them, and a sentence with any
   other number is dropped.

The answer comes with the comparison it rests on, with every page, and you can open that comparison in Compare.
The Excel, PDF and PowerPoint downloads include the answer. A company that cannot be found or read is named under
the answer. Without an AI, Ask shows how to connect one, and Compare gives the same figures for the companies and
figures you pick.

### Library

<p align="center"><img src="docs/screenshots/library.png" width="820" alt="The Library: the documents read on this computer, by company"></p>

The Library lists the documents read on this computer, by company. You can open a document, add it to a comparison,
download its figures as Excel, or remove it. Your recent comparisons and questions are listed there too.

Filings from SEC EDGAR stay until you remove them. Documents you upload or paste, and your questions to the AI, are
private: they are deleted 30 days after you last opened them.

## AI context: bring your own

If you want, an AI can put the figures in context, and answer your questions in Ask. In context, it writes these:
- a short summary
- the key points by theme, each with its page
- recent news, each item with its link

filing.io has no AI of its own and no subscription. You connect an AI you already have, in **Settings**:

| AI | What you need | Recent news |
|---|---|---|
| Claude subscription | [Claude Code](https://code.claude.com) installed and signed in | no |
| ChatGPT subscription | [Codex CLI](https://github.com/openai/codex) installed and signed in | no |
| Claude API | sign in once with `ant auth login` ([Anthropic's CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)), or an API key from [platform.claude.com](https://platform.claude.com) | yes |
| OpenRouter (GPT, Gemini, DeepSeek, Qwen, …) | an API key from [openrouter.ai](https://openrouter.ai) | yes |

The default model is Claude Opus 5.5 on the Claude API, and DeepSeek on OpenRouter. You can choose another model in
Settings.

Two checks apply to what the AI writes:
- A number it quotes must appear in the document, or in a news item it cites. If not, the point is dropped.
- A news link must come from the AI's own web search.

<p align="center"><img src="docs/screenshots/settings.png" width="640" alt="Settings: the AI you bring and your SEC contact"></p>

## Privacy

- **Without AI, nothing leaves your computer**, except the downloads you ask for: filings from `sec.gov`, or the
  address you pasted.
- **With AI context, the AI you chose receives data only when you ask.** It receives these:
  - the text of the document's main pages, up to about 65,000 tokens
  - the figures read
  - any notes you add

  This data is handled under your AI provider's terms. On OpenRouter, filing.io asks to use only providers that do not
  keep data.
- **With Ask, the AI receives your question and the figures read** (the companies' names, the periods and the
  values), never the text of the documents.
- **Keys stay on your computer**, in `~/.filing-io/settings.json`, which only your user account can read. The page
  never receives them.
- **SEC** asks programs that download its filings to say who uses them. You can give your email in Settings. Without
  one, filing.io sends only its own name.
- **Updates:** at most twice a day, and when you press Check for updates, filing.io asks `github.com` for the latest
  release, and it sends nothing about you. To turn updates off, set the environment variable `FILINGIO_NO_UPDATE=1`.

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

These were measured on 11 December 2026. FinanceBench also lists two PG&E 8-Ks as earnings releases. They report
other events and hold no statements, so they are not counted.

Here "100%" means no error is left on these documents. It does not mean no error is possible: an unusual layout can
still leave a line unread. That is why the page of every figure is shown, so you can check it.

## Security

The app is a small web server that only your computer can reach. These are its defences:

- **Your computer only.** The server listens only on `127.0.0.1`, and it answers only to the names `127.0.0.1` and
  `localhost`. That blocks DNS rebinding, where a website points its own name at your computer.
- **Its own page only.** The API refuses requests that a page of another site, or of another program on your
  computer, makes your browser send. The browser's `Origin` and `Sec-Fetch-Site` headers show where those come from.
- **A new token at every start:**
  - The launcher gives the token to your browser through a file that only you can read.
  - The browser keeps it in an `HttpOnly`, `SameSite=Strict` cookie.
  - Another user of the same computer can reach `127.0.0.1` too. Without the token, that user cannot read your
    analyses, use your AI or change your keys.
- **Keys** never reach the page, a log or an error message.
- **AI command-line tools:**
  - They run without your API keys in their environment.
  - They run with their tools turned off.
  - Codex runs in a read-only sandbox.
- **Documents are data, never code:**
  - Filings are cleaned before they are shown. They appear in a sandboxed frame under a strict Content Security
    Policy.
  - Excel cells are written as text, never as formulas.
  - A pasted address is checked to be public before it is downloaded. Private, loopback and cloud-metadata addresses
    are refused, and so is every redirect to one.
- **The installer:**
  - It checks uv's download against a pinned SHA-256.
  - It installs only into `~/.filing-io`.
  - It needs no administrator rights.
- **Updates:**
  - They come only from this repository's releases, over HTTPS.
  - The version name is checked, and the archive is unpacked so that no file can land outside its folder.
  - Nothing is replaced while the app runs.

`tests/test_security.py` tests each of these points, and on every change, CI installs and starts the app on macOS,
Windows and Linux. To report a vulnerability, see [SECURITY.md](SECURITY.md).

## For developers

```bash
git clone https://github.com/acquantlab/filing-io && cd filing-io
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt pytest
.venv/bin/python -m pytest -q          # offline tests, on synthetic documents
.venv/bin/python launch.py             # the app, as its icon starts it
```

```
launch.py        starts the server, opens the browser, quits when its page is closed
server.py        the local web server (FastAPI): page, API, security checks
analyst/         the engine (sources, reading, checks, AI, exports): see below
web/             the page: plain HTML, CSS and JavaScript, no build step
                 (app.js: the router and the reader; compare.js, ask.js, library.js: the services)
packaging/       the app icon on macOS, Windows and Linux
install.sh/.ps1  the one-line installers
updater.py       automatic updates from GitHub releases
bench/           accuracy benchmarks on real filings (need the network)
```

The `analyst/` engine covers these parts:
- sources: SEC and safe downloads
- reading: iXBRL, PDF and OCR
- tables, statements and checks
- the AI you bring
- PDF, PowerPoint and Excel exports
- comparisons and their exports (`compare.py`, `compare_export.py`)
- questions to the AI (`ask.py`)
- the library of documents read (`pipeline.py`)
- the nine languages

### Publishing a version

Every installed app updates itself to the latest release. To publish one, open **Actions → Publish a version → Run
workflow**. Leave the version empty to get the next one (v0.1.0, then v0.1.1, and so on), or type one, such as
v0.2.0. The workflow runs the tests first, and publishes only if they pass. Changes pushed to `main` reach users only
when a version is published.

## Licence

filing.io is under the [Apache License 2.0](LICENSE). You may use, change and share it, at work and for commercial
purposes too, as long as copies keep the LICENSE and [NOTICE](NOTICE) files. The licence gives no right to the name
filing.io or its logo. NOTICE also lists the third-party components.

filing.io is a tool for reading documents. It is not financial advice.

By [AC Quant Lab](https://github.com/acquantlab).
