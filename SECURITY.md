# Security

## Reporting a vulnerability

Please report it privately, not in a public issue. Open the repository's **Security** tab, then
**Report a vulnerability** ([GitHub's guide](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)).
Say what an attacker could do and how to reproduce it. Fixes go into `main`, and
running the install line again installs them.

## What filing.io protects

filing.io runs on the user's own computer. It holds these things worth protecting:

- the user's AI keys, saved in `~/.filing-io/settings.json`
- the AI subscription or account the user connected
- the documents the user uploaded, the analyses, and the notes the user wrote for the AI

## Who it defends against

- **Websites the user visits** while filing.io runs. They could try these attacks:
  - cross-site requests to `127.0.0.1`
  - DNS rebinding
  - framing the app's page

  The server answers only to the names `127.0.0.1` and `localhost`. The API also checks the browser's `Origin` and
  `Sec-Fetch-Site` headers, and asks for the token of the current start.
- **Other users of the same computer.** They can reach `127.0.0.1` as well. Without the token, the API answers none
  of their requests. The token is new at every start, and it is kept in `~/.filing-io/token`, which only the user can
  read. Before the launcher reuses a running app, it has the app sign a nonce with the token. A program of another
  user that took the port cannot do that, so it never receives the token.
- **Documents and the AI's answers**, which are treated as untrusted data:
  - Filings are cleaned before they are shown. They appear in a sandboxed frame under a strict Content Security
    Policy.
  - Text from documents and from the AI is always shown as text.
  - Excel cells are written as text, never as formulas.
  - AI command-line tools run without tools, and without API keys in their environment. Codex runs in a read-only
    sandbox.
- **Addresses the user pastes.** Before a download, the address is checked to be public. Private, loopback,
  link-local and cloud-metadata addresses are refused, and so is every redirect to one.

## Out of scope

- Anyone who can act as the user on the computer: malware running as the user, or an administrator. They can read the
  user's files anyway.
- The AI providers' own handling of what the user sends them. That is under their terms.
