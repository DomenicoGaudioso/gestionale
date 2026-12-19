# Commands

Every command, option and setting also works in Italian: see [docs/it/comandi.md](https://github.com/DomenicoGaudioso/gestionale/blob/main/docs/it/comandi.md).

Dates: `2026-12-18`, `18 Dec 2026`, `today`, `yesterday`. Hours: `1.5`, `1:30`, `45m`. Amounts: `1234.56` or `1,234.56`.
`J` is the name of the job, even partly written if it is not ambiguous. A job appears by itself when work happens in a folder, or with `job NAME`.

Period, where shown: `--today`, `--week`, `--month`, `--month 2026-11`, `--from DATE --to DATE`.
`--offline` uses the register as it is, without reading the tools again.

## Activities and proposals

| Command | What it does |
|---|---|
| `activities [J] [period] [--json]` | hours, share and requests of each activity |
| `activities J --rename "OLD" "NEW"` | rename; if the new name exists they are merged. Also applies from then on |
| `activities J --move "ACTIVITY" "JOB"` | move the activity to another job, from then on too |
| `proposals [--json]` | what is waiting for confirmation, with its number |
| `confirm NUMBER...` or `confirm all` | accept: client, deadline, revision, expense or delivery are recorded |
| `discard NUMBER...` or `discard all` | reject; the same proposal does not come back |
| `analysis [--all]` | name new work now; with `--all` also work older than a month |
| `analysis --question` | print instructions and material, so that the AI in use can answer |
| `analysis --answer FILE` | record the JSON answer to the question |

## The work and the product

| Command | What it does |
|---|---|
| `work J [period] [--requests] [--json]` | what is in the folders, what changed, days and requests |
| `product J [--json]` | show the product card with its values |
| `product J --file FILE` | load the card from a JSON file, replacing the current one |
| `deliverable J "ITEM" [options]` | add or update a deliverable |
| `prices [--search TEXT]` | prices already used, to stay consistent |

Options of `deliverable`: `--detail`, `--quantity`, `--unit`, `--price` (per unit), `--reference-hours`, `--reason`, `--status "to do|in progress|ready|delivered"`, `--date`, `--remove`.

Format of the card. Every field is optional except `name`:

```json
{
  "problem": "What the client needed",
  "description": "What they get, in two sentences",
  "deliverables": [
    {
      "name": "Structural report",
      "detail": "Ready for filing",
      "quantity": 1,
      "unit": "lump sum",
      "price": 450,
      "reference_hours": null,
      "status": "delivered",
      "delivered_on": "2026-12-16",
      "reason": "Responsibility of the signature"
    }
  ],
  "adjustments": [{"reason": "Urgent job", "percent": 10}],
  "excluded": ["Ground investigations"],
  "terms": ["Payment within 30 days"],
  "yearly_benefit": null,
  "benefit_reason": ""
}
```

A deliverable is worth `price × quantity`. Without a price it is worth `reference_hours × quantity × rate`. `reason` and `adjustments` appear only in the internal sheet.

## Price and documents

| Command | What it does |
|---|---|
| `price J [--json]` | fee by hours, by product and both; internal threshold and yield |
| `review [J] [--json]` | quote against actual work: hours over, cause, yield; with two or more finished jobs, how much to correct the next estimate |
| `quote J [--valid-days 30] [--with-prices] [--language L] [--output FOLDER]` | quote for the client |
| `statement J [--with-prices] [--with-hours] [--internal] [--language L] [--output FOLDER]` | document once the work is done, or confidential sheet |
| `invoice J [--to DATE] [--amount N --expenses N]` | breakdown with taxes |
| `invoiced J AMOUNT [--until D] [--number N] [--date D]` | record an issued invoice, before taxes |
| `received J AMOUNT [--final] [--date D] [--note T]` | record what came in, before taxes; `--final` closes the job and shows the actual yield |

With the `hours` basis the statement starts the day after the last invoice and accepts a period; `--all` starts from the beginning. With the other bases it shows the whole job and subtracts what was already invoiced.

## Following the jobs

| Command | What it shows |
|---|---|
| `dashboard [--open] [--output FILE]` | page with every job, day by day |
| `summary [--job J] [period] [--json]` | hours, expenses and amounts by job |
| `computer [J] [period] [--json]` | hours of computer use, wear and electricity by job |
| `tokens [J] [period] [--hours N] [--json]` | tokens, share of your AI use and of the weekly limit by job; with a job also its activities and what is left to finish; `--hours N` forecasts new work |
| `tokens --used PERCENT --resets DATE [--tool NAME]` | save the percentage of the weekly limit shown by a tool; with the time: `2026-12-23T10:00` |
| `team [J] [--json]` | who worked on each shared job, with hours, share and fee; with a job also the activities of each person |
| `team J --export FILE` | write your hours on the job to a file, for those without the shared folder: they add it with `import FILE` |
| `team J --remove PERSON` | remove what a colleague sent as a file |
| `days [--job J] [period]` | hours day by day, with the activity |
| `sessions [--job J] [--no-job] [period]` | collected sessions, with their code |
| `entries [--job J]` | hours, expenses, revisions, invoices and payments added by hand, with their number |
| `status` | data folder, latest collection, settings, things to understand, tokens used this month, latest problem |

## Recording

| Command | Effect |
|---|---|
| `update` | collect new sessions |
| `log J HOURS [--date D] [--activity A] [--note T] [--type TYPE] [--person P] [--computer]` | hours worked without AI; `--person` for a colleague who does not use Gestionale, `--computer` if the computer was in use |
| `expense J AMOUNT DESCRIPTION [--date D] [--not-charged]` | job expense |
| `assign CODE... [--job J] [--activity A] [--type TYPE]` | move whole sessions, or change their activity and type |
| `revision J [--note T] [--date D]` | open a revision round |
| `revision J --close [--date D]` | close it; the date is the last day included |
| `describe J DATE "TEXT"` | text of a day; without text it is removed |
| `describe J --file FILE` | several days at once, from JSON `{"2026-12-01": "text"}` |
| `delete NUMBER` | remove an entry added by hand |
| `import FILE` | chats exported from claude.ai or ChatGPT (`conversations.json` or `.zip`), or the hours sent by a colleague |
| `enable [--every HOURS]` / `enable --remove` | periodic collection and dashboard run by the system, even with the tools closed |
| `auto` | called by the plugin hooks: greets and starts the background round |
| `run` | the background round: collection, dashboard, analysis if due |
| `event user\|ai --tool NAME` | for the hooks of other tools |

Types: `work`, `revision`, `extra` (outside the deliverables), `fix` and `not billable` (they stay in the register only).

## Language

| Command | Effect |
|---|---|
| `language` | language in use and those available |
| `language CODE` | choose it; `language auto` goes back to the one of the computer |
| `language CODE --template FILE` | write the texts to translate for a new language |
| `language CODE --load FILE` | load and use them |

## Job

`job NAME` with one or more options:

| Option | Meaning |
|---|---|
| `--client TEXT` | name on the documents |
| `--language CODE` | language of the documents for this client |
| `--basis hours\|product\|both` | what the price comes from |
| `--price N` / `--no-price` | agreed price for the deliverables, or back to their value |
| `--planned-hours N` | hours you plan to spend: used by alerts and internal threshold |
| `--included-revisions N` | rounds included in the price |
| `--deadline DATE` | delivery day |
| `--status "in progress\|on hold\|closed"` | closed jobs leave the main dashboard |
| `--rate N` | different from the general one |
| `--internal yes` | your own work, not invoiced |
| `--withholding no` | the client does not withhold tax (Italy) |
| `--folder PATH` | sessions opened in there go to this job; can be repeated |
| `--word TEXT` | the same for chats with that word in the title; can be repeated |
| `--shared yes\|no\|NAME` | share the hours with your colleagues; with a name if they call the job differently |
| `--person NAME --rate N` | rate of one person on this job |
| `--lead yes\|no` | who holds the quote of a shared job; if not given, whoever wrote price, planned hours or value of the deliverables |
| `--shared-folder PATH` | folder for the colleagues of this job only |
| `--logo FILE`, `--business TEXT`, `--contacts TEXT` | letterhead different from the general one |
| `--delete` | remove the settings, not the hours |

## General settings

`set KEY VALUE`

| Key | Default | Meaning |
|---|---|---|
| `language` | that of the computer | `en`, `it`, `es`, `fr`, `de`, `pt` or one you added |
| `business` | | name of the company or professional |
| `contacts` | | address, email, tax number: lines separated by `\|` |
| `logo` | | PNG, JPG, SVG, WebP or GIF file up to 2 MB; `no` to remove it |
| `color` | #0f5c6e | colour of titles and dashboard, adjusted when needed to stay readable |
| `person` | | your name, as your colleagues see it on shared jobs |
| `shared_folder` | | folder you already share with them (OneDrive, Dropbox, Google Drive, network drive); `no` to remove it |
| `basis` | hours | pricing basis of new jobs |
| `rate` | 0 | amount per hour |
| `currency` | € | symbol or code: `$`, `£`, `CHF`, `R$` |
| `monthly_subscriptions` | 0 | total monthly cost of the AI tools |
| `charge_ai` | yes | with the `hours` basis adds the share of the subscriptions |
| `pc_price` | 0 | price of the computer, without tax if you deduct it |
| `pc_life_hours` | 10000 | hours of use after which you expect to replace it: about 5 years full time |
| `pc_watts` | 0 | average power drawn while you work, screens included |
| `energy_price` | 0 | cost per kWh, from your bill |
| `max_break_min` | 15 | longest break that still counts as work |
| `max_watch_min` | 10 | minutes per request in which you are following the AI |
| `margin_min` | 2 | minutes to write the first request and read the last answer |
| `round_min` | 15 | step of the billable hours per day; 0 for no rounding |
| `tax_scheme` | none | `simple` (one tax on the total), `ordinary` or `flat-rate` (Italy), `none` |
| `tax_name` | VAT | name of the tax on the documents |
| `tax_rate` | 22% | to change according to the country |
| `pension_fund`, `fund_rate` | none, 4% | Italy: name of the fund, or `inps` |
| `withholding`, `withholding_rate` | yes, 20% | Italy, with the `ordinary` scheme |
| `ai_note` | no | line about the use of AI in quotes and statements |
| `analysis` | yes | `no` to turn off the automatic analysis |
| `monthly_tokens` | 50000 | monthly limit of the automatic analysis: beyond it, it stops; 0 for no limit |
| `limits` | yes | asks Claude Code what percentage of the plan is used, a few times a day and without tokens; `no` to turn it off |
| `analysis_model` | | name of a model, if you do not want the light one chosen automatically |
| `analysis_with` | | `claude`, `codex` or `gemini` to always use the same one; `same` for the tool that received the request |
| `greeting` | yes | summary once a day when the tool opens |
