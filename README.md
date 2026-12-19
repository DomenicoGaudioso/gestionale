<img src="assets/logo.svg" alt="" width="96" height="96">

# Gestionale

**English** | [Italiano](README.it.md)

[![Tests](https://github.com/DomenicoGaudioso/gestionale/actions/workflows/tests.yml/badge.svg)](https://github.com/DomenicoGaudioso/gestionale/actions/workflows/tests.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue.svg)](#installation)

Job tracking that **fills itself in while you work with AI**. (*Gestionale* is Italian for management software.)

Work as you always do, in Claude Code, Codex, Gemini CLI or other tools. Gestionale reads the logs they keep on your computer, works out which job and which activity you were on, counts the hours of each and prepares quotes and work statements with your logo. No timer to start, no form to fill in.

It suits any trade: engineering, software, design, consulting, writing, training. It speaks English, Italian, Spanish, French, German and Portuguese, and [any other language](#languages) you add.

![Job dashboard](docs/dashboard-example.png)

## What happens by itself

1. **It recognises jobs and activities**, request by request: in one session you can go from the report to the website and from the website to the quote, and each thing lands in its place.
2. **It counts the hours** of every activity, including those of the sessions already on your computer.
3. **It keeps the journal**: the activities of each day, ready for a work statement.
4. **It proposes what it cannot decide**: client, deadline, requested revision, expense, payment, delivery. Answer "confirm all" or "discard number 3".
5. **It greets you once a day** with the previous day's work, the deadlines and what you can invoice.

All this costs [few tokens, or none](#how-many-tokens-it-uses).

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
- "Did I go over, or was my quote wrong?"
- "They paid me 700 for the survey, that is the final payment"
- "How much did I use the computer this month?"
- "How much of my subscription did the Smith bridge take?"
- "How many tokens will a 20-hour job use?"
- "I am doing the Smith bridge with Luke: who has done what, and how do we split the fee?"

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

## Over budget, or was the quote wrong?

When a job goes over, Gestionale tells you which of the two happened:

- **Wrong quote**: the price did not cover the planned hours, or the planned work took more of them. To correct in the next one.
- **Over budget**: the hours in excess come from revisions, extras and fixes that were not in the quote.

It warns you at 80% of the hours, while there is still time to talk to the client. If the amount is known only at the end, record the payment and see what the job really yielded. After two finished jobs it also tells you how much to correct your estimates. Just ask: "did I go over, or was my quote wrong?".

## One quote, more people

You work with Claude, your colleague with GPT, and the client has received one quote. Each of you installs Gestionale on your own computer, and the job adds up the work of both:

```text
set person "Luke"                  # how your colleagues should see you
set shared_folder "D:/OneDrive/Studio"   # a folder you already share
job "Smith bridge" --shared yes    # only the jobs you choose
team "Smith bridge"                # who did what, and the share of each
```

| Person | Tools | Hours | Share | Fee |
|---|---|---|---|---|
| Anna | Claude Code | 14 | 68% | 2,730.77 |
| Luke | Codex | 11 | 32% | 1,269.23 |

- **Hours are counted with the same rules whatever the AI**, so they can be compared. Tokens of different providers cannot, and never enter the split.
- **Planned hours and over-budget warnings look at everyone.** If the quote is for 30 hours, 14 of yours and 11 of Luke's leave 5.
- **The fee is split by what was done**: each deliverable goes to those who worked on it, in proportion to their hours. With the `hours` basis the value of the hours counts. `job "Smith bridge" --person Luke --rate 45` gives a person a rate of their own.
- **Only one of you holds the quote.** In the register of the others only their own hours are to be invoiced.

No shared folder? `team "Smith bridge" --export FILE` writes a file to send, and `import FILE` adds it. If your colleague uses ChatGPT in the browser, they import the exported chats into their own Gestionale. If they do not want it at all, log their hours: `log "Smith bridge" 3 --person Luke --activity "Drawings"`.

The file contains the totals of each day, never requests, notes, clients, rates or amounts.

## The computer is a cost too

A computer does not last forever and uses electricity, even while the AI works on its own. Gestionale counts the hours of use for each job and, given the price, the power and the cost of electricity, works out wear and energy:

```text
set pc_price 1800        # what you paid for it
set pc_watts 150         # average power while you work
set energy_price 0.30    # per kWh, from your bill
computer --month         # hours, wear and electricity by job
```

These costs lower the yield and raise the threshold below which the job is not worth it. Only you see them: they do not appear in documents for the client.

## How much of the subscription each job takes

Two jobs of the same length can use very different amounts of AI. Gestionale counts the tokens of every request, secondary agents included, and tells you what part of your plan each job took and what a new one will take:

```text
tokens --month            # tokens and share of every job
tokens "Smith bridge"     # one job: activities, months, what is left to finish
tokens --hours 20         # forecast for 20 hours of new work
```

| | Where it comes from |
|---|---|
| Tokens of each job and activity | measured, from the logs |
| Share of your AI use, and its cost if you set `monthly_subscriptions` | worked out: re-reading weighs little, writing a lot |
| Percentage of the weekly limit | declared by Claude Code and Codex, then split between the jobs |
| New work | estimated from the pace of your past jobs, with the lowest and the highest |

With other tools you get tokens and share. If the tool shows you a percentage, tell the assistant: "I have used 62% of the week, it resets on Wednesday at 10".

All this costs **no tokens**, and like the other costs of yours it never appears in documents for the client.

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

¹ Branch name, ticket number, changed files. For clear names and proposals as well: `set analysis_with claude` (or `codex`, `gemini`) if you have one of these programs.

Claude Code normally deletes its logs after 30 days. Gestionale collects them at every session, so the hours stay.

## How many tokens it uses

Hours, activities, tokens of each job, dashboard, greeting and documents are worked out by the program on your computer: **0 tokens**.

AI is needed for two things only: giving a clear name to a piece of work never seen before, and spotting a client, a deadline or an expense in your requests. Each piece of work is named once; from then on the program recognises it by itself. A round starts at most once a day, only if there is something new, with the lightest model of the tool you use.

| One round | Claude Code | Codex | Gemini CLI |
|---|---|---|---|
| Nothing new | 0 | 0 | 0 |
| Typical day: 3 new pieces of work, 2 requests to check | about 950 | about 1,300 | about 700 |
| First day: 40 pieces of work, 12 requests | about 2,700 | about 3,100 | about 2,500 |

For comparison, a single message in an empty project sends about 10,000 tokens with the same tools. These are estimates at 4 characters per token, taken on what the program actually sends; your real figure is in `status`.

- **Monthly cap**: 50,000 tokens, then it stops until the next month. Change it with `set monthly_tokens 20000`.
- **No AI at all**: "turn off the automatic analysis", or `set analysis no`. Hours and activities are still recognised from the clues.
- **Another model**: `set analysis_model NAME`.
- When you ask the assistant something about your jobs, it reads about 1,600 tokens of instructions, as with any skill.

## Data and privacy

- **The register stays on your computer**, in `.gestionale` in your home folder. Gestionale has no server and its code opens no network connections.
- **The automatic analysis uses your subscription.** Each request goes back only to the tool that received it: those made to Claude to Claude, those made to Codex to Codex. If you choose `analysis_with`, they all go to the chosen tool.
- **What the analysis reads**: for each new piece of work, the start of two requests and the names of three files; the first 160 characters of the requests that seem to mention a client, a date or an amount; the names of jobs and activities. Never the contents of the files.
- **What it can do**: only answer with a text, which the program checks. It runs without tools and cannot change anything.
- **What is saved**: for each request the time, the first 160 characters, the folder, the branch and the names of the files touched. They appear in the dashboard and in the internal sheet, never in documents for the client.
- **Percentage of the plan**: a few times a day the program runs the `/usage` command of your Claude Code, which does not involve the model. `set limits no` turns it off.
- **Shared jobs**: only for the jobs you choose, a file with the totals of each day goes into the folder you share with your colleagues. Nothing goes through our servers: there are none.
- **You can delete everything** at any time: remove the `.gestionale` folder. Details are in the [privacy page](PRIVACY.md).
- Back up `.gestionale`: your invoices rest on it. Do not upload it to a public repository. To move it set the `GESTIONALE_HOME` variable.

## Contributing

Translations, new tools and bug reports are welcome: start from [CONTRIBUTING.md](CONTRIBUTING.md). For security problems see [SECURITY.md](SECURITY.md). Changes are listed in [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE) © 2026 Domenico Gaudioso. You can use it, change it and redistribute it, also for commercial work, as long as you keep the copyright notice.
