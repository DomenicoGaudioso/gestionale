# Changelog

The format follows [Keep a Changelog](https://keepachangelog.com) and versions follow [Semantic Versioning](https://semver.org).

## [0.9.0] - 2026-12-19

### Added
- Jobs with more than one person, each with their own AI tool: `set person`, `set shared_folder` and `job NAME --shared yes` on each computer, then `team` shows who did what, hours, share and fee of each.
- The planned hours, the review and the warnings of a shared job count everyone's work. Only whoever holds the quote invoices it all (`job NAME --lead yes|no`).
- A rate for each person: `job NAME --person NAME --rate N`. Documents show one line per rate, without names.
- `team JOB --export FILE` and `import FILE` for those without a shared folder, `log --person` for those who do not use Gestionale.
- People in the dashboard and in the internal sheet. Deliveries reported by a colleague become proposals to confirm.

### Changed
- The line about the use of AI in documents also lists the tools of your colleagues.

## [0.8.0] - 2026-12-19

### Added
- `tokens`: for each job and activity, the tokens used, secondary agents included, the share of your AI use month by month and the part of the weekly limit it took.
- Forecasts: `tokens --hours 20` estimates tokens and share of the plan for new work; `tokens JOB` does it for the planned hours still left.
- The percentage of the plan is read from the logs of Codex and from the `/usage` command of Claude Code, without spending tokens. For other tools it can be entered with `tokens --used`. `set limits no` turns the reading off.
- Tokens and shares in the dashboard and in the internal sheet, never in documents for the client.

### Changed
- The share of the subscriptions is split by tokens instead of hours. Where tokens are not known, hours are still used.

### Fixed
- Those who have Claude Code only inside the desktop app get the automatic analysis too, after the first command run from a chat.

## [0.7.1] - 2026-12-19

### Added
- A [privacy page](PRIVACY.md), in English and Italian: what is read, what is saved, what is passed to the AI program and how to delete it.

### Changed
- New dashboard pictures, with the planned hours and the computer costs.
- The listing icon is where plugin directories look for it.

### Fixed
- In the dashboard the number of completed deliverables no longer breaks over two lines.

## [0.7.0] - 2026-12-19

### Added
- Computer costs: hours of use for each job, the AI working on its own included, with wear and electricity. `computer` shows them, the dashboard too. Set `pc_price`, `pc_life_hours`, `pc_watts` and `energy_price`.
- `log --computer` counts the computer for hours worked without AI.
- A logo, also shown by the tools that display one.

### Changed
- Internal threshold, yield and review take computer costs into account, once you set them.

## [0.6.0] - 2026-12-18

### Added
- `review` compares the quote with the actual work and tells a wrong quote from a job that went over budget because of revisions, extras and fixes. The dashboard shows the cause too.
- With two or more finished jobs it says how much to correct the next estimate.
- `received JOB AMOUNT` records what the client really paid, also when the amount is known only at the end. With `--final` it closes the job and shows the actual yield per hour.
- Payments mentioned in your requests are proposed for confirmation.

### Changed
- Without planned hours, the dashboard warns at 80% of the hours the price covers.
- A job without a price is a note, no longer a warning.

## [0.5.0] - 2026-12-18

### Changed
- The automatic analysis uses far fewer tokens: about 1,000 on a typical day, 0 when there is nothing new. It runs at most once a day instead of every three hours, with the lightest model of each tool and without the instructions and tools that the program would add.
- Each piece of work gets its name once. From then on it is recognised on your computer, without AI.
- Only requests that seem to mention a client, a date or an amount are read for proposals.
- The instructions read by the assistant are less than half as long.

### Added
- `monthly_tokens`, a monthly cap (50,000 unless you change it), and `analysis_model`.
- `status` shows the tokens used this month.
- `describe JOB --file FILE` writes several days at once.

### Removed
- The analysis no longer writes the sentences of the journal, nor marks an activity as ready. Days are described by the names of the activities; for a statement the assistant can write the sentences when you ask for it.

## [0.4.0] - 2026-12-18

First public release.

### Added
- Dashboard, documents, greeting and proposals in English, Italian, Spanish, French, German and Portuguese, with numbers, dates and currency in the style of each language.
- Any other language can be added by translating one file, also from the assistant.
- Documents in the client's language, different from yours.
- Commands, options, settings and JSON fields in English as well as Italian.
- `simple` tax scheme, with one tax of any name and rate, for work outside Italy.

## 0.3.0 - 2026-12-18

### Added
- Activities recognised request by request, also within one session.
- Automatic analysis with proposals to confirm, daily greeting, periodic job run by the system.
- Logs of GitHub Copilot CLI, Qwen Code, Kimi Code and OpenCode, besides Claude Code, Codex and Gemini CLI.

[0.9.0]: https://github.com/DomenicoGaudioso/gestionale/releases/tag/v0.9.0
[0.8.0]: https://github.com/DomenicoGaudioso/gestionale/releases/tag/v0.8.0
[0.7.1]: https://github.com/DomenicoGaudioso/gestionale/releases/tag/v0.7.1
[0.7.0]: https://github.com/DomenicoGaudioso/gestionale/releases/tag/v0.7.0
[0.6.0]: https://github.com/DomenicoGaudioso/gestionale/releases/tag/v0.6.0
[0.5.0]: https://github.com/DomenicoGaudioso/gestionale/releases/tag/v0.5.0
[0.4.0]: https://github.com/DomenicoGaudioso/gestionale/tree/5186096f4e2710e929b913a507315c71fe4075e3
