# Gestionale

**English** | [Italiano](README.it.md)

[![Tests](https://github.com/DomenicoGaudioso/gestionale/actions/workflows/collaudo.yml/badge.svg)](https://github.com/DomenicoGaudioso/gestionale/actions/workflows/collaudo.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](#installation)

Job tracking that **fills itself in while you work with AI**. (*Gestionale* is Italian for management software.)

Work as you always do, in Claude Code, Codex, Gemini CLI or other tools. Gestionale reads the logs they keep on your computer, works out which job and which activity you were on, counts the hours of each and prepares quotes and work statements with your logo. No timer to start, no form to fill in.

It suits any trade: engineering, software, design, consulting, writing, training. It speaks English, Italian, Spanish, French, German and Portuguese, and [any other language](#languages) you add.

![Job dashboard](docs/dashboard-example.png)

## What happens by itself

1. **It recognises jobs and activities**, request by request: in one session you can go from the report to the website and from the website to the quote, and each thing lands in its place.
2. **It counts the hours** of every activity, including those of the sessions already on your computer.
3. **It writes the journal**: what was done each day, in words fit for a work statement.
4. **It proposes what it cannot decide**: client, deadline, requested revision, expense, delivery. Answer "confirm all" or "discard number 3".
5. **It greets you once a day** with the previous day's work, the deadlines and what you can invoice.

And when you need them: quote, work statement and invoice breakdown, with the logo, contacts and colour of your company.

<img src="docs/quote-example.png" alt="Example of a quote with logo" width="460">

## Installation

You need Python 3.9 or later. There are no packages to install.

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
On first start Codex asks you to approve the plugin's hooks: choose "Trust all and continue".

**Gemini CLI**
```
gemini extensions install https://github.com/DomenicoGaudioso/gestionale
```

**Cursor, GitHub Copilot, Cline, Windsurf, Kimi Code, Qwen Code, OpenCode and others** (Node.js needed)
```
npx skills add DomenicoGaudioso/gestionale --global
```
Then ask once "enable Gestionale": the operating system takes over the collection and runs it every hour, whichever tool you use.

If you use several tools you can install it in all of them: there is one register, in `.gestionale` in your home folder.

## Use

Ask in your own words:

- "How long on each activity this week?"
- "What do I have to confirm?"
- "How much can I charge for the report?"
- "Prepare the quote with my logo"
- "Yesterday's work was for the new site, not for the wall"
- "Open the dashboard"
- "How much is left to invoice?"

All commands are in [commands.md](skills/gestionale/references/commands.md). They also work without AI: `python skills/gestionale/scripts/gestionale.py dashboard --open`.

## Languages

Gestionale uses the language of your computer. To change it, ask in your language or run `language es`.

- **Ready**: English, Italian, Spanish, French, German, Portuguese. Dashboard, documents, greetings and proposals are fully translated. Technical messages of the command line are in English and Italian: your assistant reads them and answers in your language.
- **Any other language**: ask the assistant "add Japanese to Gestionale". It writes the texts to translate, translates them and loads them. No code to change.
- **Client abroad**: ask "documents for Dupont in French". Only that client's documents change.
- **Amounts, dates and taxes** follow the language and settings: currency, name and rate of the tax.

To share a translation with everyone see [CONTRIBUTING.md](CONTRIBUTING.md).

## You choose what the price is based on

Each job has its own basis, and you can change it at any time.

| Basis | The price comes from | Example |
|---|---|---|
| Product | what you deliver | a project, a logo, a program |
| Hours | the time you spend | support, consulting, lessons |
| Both | the deliverables, plus the hours outside the agreement | a brochure plus a photo shoot |

When pricing by product the client sees what they get and at what price. Hours stay yours, useful to know how much the job yields. The calculations are explained in [method.md](skills/gestionale/references/method.md).

The invoice breakdown handles one tax on the total (`tax_scheme simple`) or the Italian schemes, with pension fund, VAT and withholding tax. It is indicative: check it with your accountant.

## With which tools

| Tool | Reads the hours | Plugin automation | Understands activities by itself | Tested with |
|---|---|---|---|---|
| Claude Code (terminal) | yes | yes | yes | 2.1.352 |
| Codex | yes | yes | yes | 0.179.0 |
| Gemini CLI | yes | yes | yes | 0.74.1 |
| GitHub Copilot CLI | yes | with `enable` | from clues ¹ | 1.0.128 |
| Qwen Code | yes | with `enable` | from clues ¹ | 0.30.6 |
| Kimi Code | yes | with `enable` | from clues ¹ | 2.9.1 |
| OpenCode | yes | with `enable` | from clues ¹ | 1.19.6 |
| Cursor, Cline, Windsurf | with a [hook](docs/adding-a-tool.md) | with `enable` | from clues ¹ | sample events |
| claude.ai and ChatGPT chats | with `import` on the exported file | | from clues ¹ | sample files |

¹ Branch name, ticket number, changed files. To understand the text of the requests too: ask the assistant to run the analysis, or `set analysis_with claude` (or `codex`, `gemini`) if you have one of these programs.

Claude Code normally deletes its logs after 30 days. Gestionale collects them at every session, so the hours stay.

## Data, privacy and usage

- **The register stays on your computer**, in `.gestionale` in your home folder. Gestionale has no server and its code opens no network connections.
- **The automatic analysis uses your subscription.** New requests are read again by a fast model of the same tool that received them: those made to Claude go back to Claude, those made to Codex to Codex. If you choose `analysis_with`, they all go to the chosen tool.
- **What the analysis reads**: the first 160 characters of each request, the names of the files touched, the names of the activities. Never the contents of the files.
- **How much it uses**: one round every three hours at most, only if there are new requests. It runs without tools and cannot change anything.
- **To turn it off**: "turn off the automatic analysis", or `set analysis no`. Hours and activities are still recognised from the clues.
- **What is saved**: for each request the first 160 characters and the files touched. They appear in the dashboard and in the internal sheet, never in documents for the client.
- Back up `.gestionale`: your invoices rest on it. Do not upload it to a public repository. To move it set the `GESTIONALE_HOME` variable.

## Contributing

Translations, new tools and bug reports are welcome: start from [CONTRIBUTING.md](CONTRIBUTING.md). For security problems see [SECURITY.md](SECURITY.md). Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE) © 2026 Domenico Gaudioso. You can use it, change it and redistribute it, also for commercial work, as long as you keep the copyright notice.
