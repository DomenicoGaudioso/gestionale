# Where the numbers come from

In Italian: [docs/it/metodo.md](https://github.com/DomenicoGaudioso/gestionale/blob/main/docs/it/metodo.md).

## Who each request belongs to

The **job** comes from the folder where the work happens, or from folders and words linked with `job`.

The **activity** is decided for every single request. The first available indication wins:

1. what the user decided;
2. the name already given to that piece of work, recognised from the folder or files changed;
3. the clues as they are: branch name, ticket number, folder or files;
4. with none of these, the activity of the nearest request in the same session, then the title of the session, then "Miscellaneous".

The hours of the activities always add up to the hours of the job.

## When AI is used, and what it costs

Hours, jobs and activities are recognised without AI. The model is asked only two things:

| What | When |
|---|---|
| a clear name for a new piece of work ("src.py" becomes "Structural checks") | only once: from then on the program recognises it |
| client, deadline, revision, expense, payment or delivery stated in a request | only for requests with words such as "client", "deadline", "spent", at most 12 per round |

If there is nothing new, no call is made. Otherwise there is **at most one round a day**, with a light model, without tools and without the instructions the program would normally add. It reads the work of the last month; for the rest there is `analysis --all`.

`status` shows the tokens used in the month, as declared by the program. Once `monthly_tokens` is reached the automatic analysis stops until the next month, and hours are still counted.

The model only proposes: client, deadlines, expenses, payments, revisions and deliveries must be confirmed. What the user wrote is never changed. Documents for the client show only names given by you or by the analysis, never file names.

## Value of the product

The job is broken down into deliverables, like the items of an estimate.

- A deliverable is worth **unit price × quantity**. Without a price it is worth **reference hours × quantity × rate**: reference hours are those such a job normally takes in the trade, not the ones spent.
- **Adjustments** are percentages on the total of the deliverables, each with a reason: urgency, responsibility, rights transferred, regular client. They add up.
- If there is an **agreed price**, that one counts. In documents with `--with-prices` it is spread over the deliverables in proportion to their value.

Example: report 500, two drawings of 3 hours at 50 per hour, urgency +10%. 500 + 300 = 800, plus 80 makes 880.

## The three bases

| Basis | Fee |
|---|---|
| `hours` | billable hours × rate, plus the share of subscriptions if `charge_ai` is on |
| `product` | agreed price or value of the deliverables, plus revisions beyond the included ones |
| `both` | like `product`, plus the hours of type `extra` × rate |

Expenses to charge are always added separately. With `product` extra hours are not invoiced: the dashboard warns if there are any.

## Internal threshold and yield

They are for you, not for the client.

- **Internal threshold** = the larger of billable and planned hours × rate, plus share of subscriptions, computer costs and expenses at your own cost. Below it the job yields less than your rate.
- **Yield per hour** = (fee − share of subscriptions − computer costs − expenses at your own cost) ÷ hours. It uses the larger of hours worked and planned.
- **Payback for the client**, if you know the yearly benefit = fee ÷ benefit of one month. It supports the price.

## Quote and actual work

`review` says whether the job went over and why. They are different problems, with different remedies.

| Outcome | When | Remedy |
|---|---|---|
| Quote too low | the price does not cover the planned hours, or the work took more hours than the price covers | the next price |
| Quote underestimated | the planned work took more hours than estimated | the next estimate |
| Over budget | the hours in excess come mostly from revisions, extras and fixes | agree beforehand how they are paid |
| Paid less than due | the final income is below the amount due | terms and client |
| Low yield | the income yields less than your rate, with no other cause | |

- The **limit** is the planned hours. If missing, the hours the price covers: (price − your own costs) ÷ rate. If the price was not known either, those covered by the **income**, which you can record only at the end.
- Hours over the limit = **underestimated** (planned work beyond the limit) + **added** (the rest). The outcome names the larger part.
- Hours the client pays apart do not use up the quote.
- **Actual yield**, once the job is closed = (income − charged expenses − your own costs) ÷ hours worked. Without a recorded payment the invoiced amount is used.
- An estimate exceeded may also mean you took longer than needed. If it happens in several jobs it is the estimate; if only in one, look at the hours of its activities.

Example: 10 hours planned, 13 worked. If 3 are fixes, the job went over budget. If all are planned work, the estimate was low.

## Hours of the person

Each log becomes a sequence of turns: a request written by a person and the AI work that follows.

1. **While the AI works** at most the first 10 minutes of each request count (`max_watch_min`). The rest is unattended processing, not your time.
2. **Between the answer and the next request** time counts if it does not exceed 15 minutes (`max_break_min`): it is reading, testing, thinking. Beyond that it is a break and does not count at all.
3. **At the start and end** of each stretch of work 2 minutes are added (`margin_min`).
4. **Parallel sessions**: time is split equally between the activities under way at that moment. One hour on the clock stays one hour.
5. **Automatic requests** (scripts, scheduled tasks, agents) do not count as presence.
6. Time across midnight is split between the two days.

Example: request at 10:00, answer at 10:05, new request at 10:15, answer at 10:18. That makes 2 + 18 + 2 = 22 minutes.

It is a cautious estimate: work done without AI must be added with `log`.

**Billable hours** are rounded to the nearest quarter of an hour per day, job and type (`round_min`). Internal jobs and the types `fix` and `not billable` are not invoiced.

## Share of the subscriptions

The monthly cost is split between all jobs, internal ones included, in proportion to the tokens used in that month. For the current month only the part already accrued counts.

Tokens are not all alike, so they are weighed with the proportions of public price lists: read for the first time 1, read again from the memory of the conversation 0.1, written 5.

Example: job A has 200,000 new tokens, 4,000,000 read again and 40,000 written: 200 + 400 + 200 = 800 thousand. Job B weighs 200 thousand. A took 80% of the month: with 100 of subscriptions, 80.

Work without a token count, such as imported chats, is estimated from its hours at the average pace of the month. If no tokens are known at all, the split is by hours.

## Percentage of the plan

Claude Code and Codex declare how much of the weekly limit is used: Codex in its logs, Claude Code with the `/usage` command. Compared with the tokens used in the same days, this tells how much the whole limit is worth and how much of it each job took.

Example: 40% is used and this week's work weighs 1,000 thousand. The whole limit is worth 2,500 thousand, and job A took 32% of one. Beyond 100% the job took more than one week's worth.

- It is an estimate: no provider publishes how it counts, and models weigh differently.
- If you use the same plan elsewhere too, in chats or on another computer, part of the percentage is theirs, and the figures of your jobs come out high.
- It uses the last four weeks read, and starts from a used percentage of 3%, because tools round to whole numbers.

## Forecast

Tokens per hour of your past jobs × hours of the new one. A job with at least three hours of its own is forecast at its own pace. The lowest and the highest come from the single jobs; with five or more the two extremes are left out.

The share of a month compares the forecast with your usual use: the average of the last three months, once there is at least a week of work.

Tokens are counted from version 0.8, and before that as far as the logs still on the computer go: Claude Code normally keeps them for 30 days. Copilot declares the tokens it read only when the session is closed.

## Work of several people

Each person keeps their own register. For shared jobs the program writes one file per person, with the totals of each day, into the folder they have in common; the others add them up.

- The hours of two people add up, even at the same time: they are two working hours. The parallel sessions of one person share the time, as always.
- Hours are comparable if breaks are counted alike: `team` warns when `max_break_min`, `max_watch_min` or `margin_min` differ.
- **Share with the `hours` basis** = value of one's billable hours ÷ value of everyone's. Each with their own rate, if given.
- **Share with `product` and `both`**: the price of each deliverable is split between those who worked on the activity with the same name, in proportion to their hours. A deliverable nobody worked on follows the value of all the hours. Hours paid apart go to whoever did them.
- The **fee** split is the amount due without expenses; for a closed job, what was received.
- Tokens, subscriptions and computer costs stay with each person: they are not shared and do not change the split.
- Planned hours, deadline and revision rounds belong to the job: those of whoever holds the quote count for everyone.
- Deliverables marked as delivered by a colleague become proposals to confirm.

Example: report 3,000 done by Anna alone, drawings 1,000 with 2 hours of Anna and 6 of Luke. Anna 3,000 + 250 = 3,250, Luke 750.

If the folder cannot be reached, the latest copy received is used. The split is a proposal: agree on it together, because hours do not tell everything, starting with responsibility.

## Computer costs

- **Hours of use**: the time you were working with the AI, plus the time the AI worked on its own. Two activities at once share it: an hour stays an hour. Hours added with `log` count only with `--computer`.
- **Wear** = price ÷ expected life in hours × hours of use.
- **Electricity** = average power ÷ 1000 × hours of use × price per kWh.

Example: a computer bought for 1,800 and expected to last 10,000 hours costs 0.18 an hour in wear. With 150 W and 0.30 per kWh electricity adds 0.045. For 40 hours of use that makes 9.

- Average power varies a lot: usually a few tens of watts for a laptop, 100–200 for a desktop, more when the graphics card is busy, for instance with AI models run locally. A plug-in meter gives the real figure.
- They are your own costs: they go into internal threshold, yield and review, never into documents for the client.
- Recorded use starts from the first logs collected: time at the computer without AI is not there.
- Price and power apply to every job, past ones included: if you change computer, all are recalculated with the new values.

## Dashboard alerts

| Alert | When |
|---|---|
| Deadline | 7 days or fewer are left, or it has passed, and deliverables remain |
| Hours | 80% used of those planned, or covered by the price |
| Quote or budget | an outcome of the review, see above |
| Price | missing, or yielding less than the rate |
| Extra hours | there are extra hours with the `product` basis |
| Revisions | beyond the included ones |
| To invoice | everything ready or delivered, or job closed, with an amount left |
| No activity | nothing for 10 days |

## Invoice breakdown

With `tax_scheme simple` one tax, with the name and rate you choose, is added to the total of fee and expenses. The other two schemes are Italian:

| | Ordinary | Flat-rate |
|---|---|---|
| Professional pension fund | on fee and reimbursements | on fee and reimbursements |
| INPS 4% | on the fee | on the fee |
| VAT | on fee, reimbursements and fund | no |
| Withholding tax 20% | on the fee (and INPS), not on itemised reimbursements | no |
| Stamp duty 2 € | no | above 77.47 € |

The breakdown is indicative: check it with your accountant.
