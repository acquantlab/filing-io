"""filing.io's reading engine: the figures of a financial document, read by rules, each cited to its page.

Modules:
    config      where the app keeps its files, its limits, the SEC contact
    sources     network access (SEC EDGAR, addresses users paste) with a disk cache
    ixbrl       inline XBRL document -> pages + tagged facts (exact figures, exact location)
    generic     PDF and plain HTML documents
    statements  statement lines recognised by their labels (documents without tags)
    tables      HTML statement tables with their column periods
    financials  facts -> headline figures, ratios, checks and findings (deterministic)
    pipeline    any document -> one analysis the page plays back
    ai, reader  the AI context, from the AI the user brings; every number checked against the pages
    pdfreport, pptx_report, xlsx_export, charts   the downloads

Document contents are data only: nothing inside a filing can change what this code does.
"""
