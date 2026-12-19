"""Documenti: offerta, rendiconto e scheda interna in HTML da stampare in PDF, più il CSV."""

from __future__ import annotations

import csv
from collections import OrderedDict
from datetime import date, timedelta
from html import escape
from pathlib import Path

from . import branding, product, tokens
from . import hours as hr
from .attribution import presentable
from .i18n import compact, csv_style, locale_tag, number, quantity, show_date, t
from .i18n import money as money_text
from .names import show
from .pricing import BY_HOURS, BY_PRODUCT, invoice_lines, money
from .storage import project_settings

REPORT = "rendiconto"
OFFER = "offerta"
INTERNAL = "scheda"


def title_of(kind: str) -> str:
    return {REPORT: t("Statement"), OFFER: t("Quote"), INTERNAL: t("Internal sheet")}[kind]


def file_prefix(kind: str) -> str:
    return {REPORT: t("statement"), OFFER: t("quote"), INTERNAL: t("internal-sheet")}[kind]


CSS = """
:root { --ink: #1b232b; --soft: #586470; --line: #d5dbe1; --wash: #f3f5f6; }
* { box-sizing: border-box; }
body { margin: 0; background: #fff; color: var(--ink); font: 11pt/1.5 "Segoe UI", "Helvetica Neue", Arial, sans-serif; }
main { max-width: 190mm; margin: 0 auto; padding: 14mm 8mm; }
.letterhead { display: flex; justify-content: space-between; align-items: flex-start; gap: 10mm; padding-bottom: 5mm; border-bottom: 2px solid var(--accent); }
.letterhead img { display: block; max-width: 62mm; max-height: 20mm; object-fit: contain; object-position: left top; }
.issuer { font-size: 9.5pt; line-height: 1.45; color: var(--soft); }
.issuer strong { display: block; color: var(--ink); font-size: 11pt; font-weight: 600; }
.with-logo .issuer { text-align: right; }
h1 { font-size: 21pt; line-height: 1.2; margin: 7mm 0 1mm; font-weight: 600; text-wrap: balance; }
.client { margin: 0 0 5mm; font-size: 12pt; color: var(--soft); }
h2 { font-size: 13pt; margin: 8mm 0 2mm; font-weight: 600; color: var(--accent); }
p { margin: 0 0 2.5mm; max-width: 165mm; }
dl { display: grid; grid-template-columns: max-content 1fr; gap: 1mm 6mm; margin: 0; }
dt { color: var(--soft); }
dd { margin: 0; }
.facts { display: flex; flex-wrap: wrap; gap: 2mm 12mm; }
.facts dt { font-size: 9.5pt; }
ul { margin: 0; padding-left: 5mm; }
li { margin-bottom: 1mm; }
table { width: 100%; border-collapse: collapse; }
th { text-align: left; font-weight: 600; font-size: 10pt; color: var(--soft); border-bottom: 1px solid var(--ink); }
th, td { padding: 1.8mm 3mm 1.8mm 0; vertical-align: top; }
td { border-bottom: 1px solid var(--line); overflow-wrap: anywhere; }
th.day { width: 27mm; }
th:last-child, td:last-child { padding-right: 0; }
.num { text-align: right; white-space: nowrap; font-variant-numeric: tabular-nums; }
.day { white-space: nowrap; }
tr.sum td { font-weight: 600; border-bottom: 0; border-top: 1px solid var(--ink); }
.item { font-weight: 600; }
.money { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 105mm); gap: 4mm 10mm; align-items: start; }
.due td { background: var(--wash); font-size: 13pt; font-weight: 600; border: 0; padding: 3mm; }
.due td:last-child { padding-right: 3mm; }
.tag { color: var(--soft); font-size: 9.5pt; font-weight: 400; }
.note { color: var(--soft); font-size: 9.5pt; margin: 2mm 0 3mm; }
.signs { display: grid; grid-template-columns: 1fr 1fr; gap: 12mm; margin-top: 12mm; }
.signs div { border-top: 1px solid var(--ink); padding-top: 1.5mm; margin-top: 14mm; font-size: 9.5pt; color: var(--soft); }
@media screen and (max-width: 600px) {
  .money { grid-template-columns: minmax(0, 1fr); }
  .money .notes { order: 2; }
  .letterhead { flex-direction: column; gap: 4mm; }
  .with-logo .issuer { text-align: left; }
}
tr, section { break-inside: avoid; }
h2 { break-after: avoid; }
@page { size: A4; margin: 14mm 12mm; }
@media print {
  body { font-size: 10.5pt; line-height: 1.4; }
  main { padding: 0; max-width: none; }
  h2 { margin-top: 6mm; }
  th, td { padding-top: 1.3mm; padding-bottom: 1.3mm; }
}
"""


def euro(value: float, config: dict) -> str:
    return money_text(value, config["valuta"])


def kind_label(item: hr.Day, settings: dict) -> str:
    if item.kind == hr.REVISION and item.revision:
        if settings["criterio"] == BY_HOURS:
            return t("Revision {n}", n=item.revision)
        if item.revision <= (settings["revisioni_incluse"] or 0):
            return t("Revision {n}, included", n=item.revision)
        return t("Revision {n}, charged separately", n=item.revision)
    return _capital(show(item.kind))


def _capital(text: str) -> str:
    return text[:1].upper() + text[1:]


def day_description(project: str, day: date, items: list, store: dict, entries: dict, internal: bool) -> str:
    """Testo della giornata: scritto dall'utente, oppure dall'analisi, oppure ricavato da note e attività.

    Nei documenti per il cliente non finiscono mai le richieste grezze né i nomi dei file.
    """
    key = f"{project}|{day.isoformat()}"
    if entries["descrizioni"].get(key):
        return entries["descrizioni"][key]
    written = entries["descrizioni_auto"].get(key)
    notes = [note for item in items for note in item.notes]
    parts = [written, *notes]
    if not written:
        activities = {}
        for item in items:
            for name, (amount, _prompts) in item.activities.items():
                activities[name] = activities.get(name, 0.0) + amount
        # Al cliente solo nomi scelti, mai quelli ricavati dai file.
        allowed = set(activities) if internal else presentable(project, entries).union(*(item.chosen for item in items))
        ordered = [name for name, _ms in sorted(activities.items(), key=lambda entry: -entry[1]) if name in allowed and name != hr.GENERIC]
        parts += [show(name) for name in ordered if not any(name.lower() in note.lower() for note in notes)]
    if internal and not any(parts):
        for item in items:
            for session_id in sorted(item.sessions):
                session = store["sessioni"].get(session_id, {})
                parts.append(session.get("titolo") or session.get("prima_richiesta") or "")
    unique = list(OrderedDict.fromkeys(part for part in parts if part))
    return "; ".join(unique) or t("Work on the job")


def group_days(result: dict, store: dict, entries: dict, config: dict, internal: bool) -> list:
    """Righe della tabella: una per giornata e tipo di attività. Nella scheda interna anche per persona."""
    settings = project_settings(config, result["progetto"])
    groups = OrderedDict()
    for item in result["giornate"]:
        groups.setdefault((item.day, item.kind, item.revision, item.person if internal else ""), []).append(item)
    rows = []
    for items in groups.values():
        item = items[0]
        # Ognuno arrotonda la sua giornata, come nel calcolo del compenso.
        rounded = sum(hr.round_hours(part.total_ms, config) for part in items)
        billable = hr.is_billable(item, settings)
        if not internal and (not billable or rounded == 0):
            continue
        rows.append(
            {
                "data": item.day,
                # Al cliente non si dice chi ha fatto cosa.
                "persona": item.person if internal else "",
                "descrizione": day_description(result["progetto"], item.day, items, store, entries, internal),
                "tipo": kind_label(item, settings),
                "codice": item.kind,
                "ore": rounded,
                "misurate": sum(part.total_ms for part in items) / hr.HOUR,
                "richieste": sum(part.prompts for part in items),
                "ia": sum(part.machine_ms for part in items) / hr.HOUR,
                "fatturabile": billable,
                "a_ore": settings["criterio"] == BY_HOURS
                or item.kind == hr.EXTRA
                or (item.kind == hr.REVISION and item.revision > (settings["revisioni_incluse"] or 0)),
            }
        )
    return rows


def tools_used(result: dict) -> list:
    """Anche quelli dei colleghi: al cliente va detto tutto."""
    return sorted(set().union(*(item.tools for item in result["giornate"])))


# --- Parti della pagina -----------------------------------------------------


def letterhead(settings: dict) -> str:
    logo = branding.logo_uri(settings["logo"])
    name = settings["studio"]
    contacts = [part.strip() for part in settings["recapiti"].split("|") if part.strip()]
    if not logo and not name and not contacts:
        return '<header class="letterhead"><div class="issuer"></div></header>'
    image = f'<img src="{logo}" alt="{escape(name or "Logo")}">' if logo else ""
    title = f"<strong>{escape(name)}</strong>" if name else ""
    lines = "<br>".join(escape(part) for part in contacts)
    style = "letterhead with-logo" if logo else "letterhead"
    return f'<header class="{style}">{image}<div class="issuer">{title}{lines}</div></header>'


def facts_list(facts: list) -> str:
    cells = "".join(f"<dt>{escape(label)}</dt><dd>{escape(str(value))}</dd>" for label, value in facts if value)
    return f"<dl>{cells}</dl>"


def _head(text: str, style: str = "") -> str:
    return f'<th class="{style}">{escape(text)}</th>' if style else f"<th>{escape(text)}</th>"


def deliverables_table(card: dict, value: dict, amounts: list | None, config: dict, kind: str) -> str:
    rows = value["consegne"]
    if not rows:
        return ""
    show_state = kind != OFFER and any(row["stato"] != product.TODO for row in rows)
    show_quantity = any(row["quantita"] != 1 or row["um"] != "a corpo" for row in rows)
    title = t("What is included") if kind == OFFER else t("Work delivered")
    if kind != OFFER and any(row["stato"] not in (product.READY, product.DONE) for row in rows):
        title = t("Deliverables")
    head = _head(t("Deliverable"))
    head += _head(t("Status")) if show_state else ""
    head += _head(t("Quantity"), "num") if show_quantity else ""
    head += _head(t("Amount"), "num") if amounts else ""
    page = [f"<h2>{escape(title)}</h2><table><thead><tr>{head}</tr></thead><tbody>"]
    for index, row in enumerate(rows):
        detail = f'<div class="tag">{escape(row["dettaglio"])}</div>' if row["dettaglio"] else ""
        cells = f'<td><span class="item">{escape(row["nome"])}</span>{detail}</td>'
        if show_state:
            state = _capital(show(row["stato"]))
            if row["stato"] == product.DONE and row["data_consegna"]:
                state = t("Delivered on {date}", date=show_date(date.fromisoformat(row["data_consegna"])))
            cells += f'<td class="day">{escape(state)}</td>'
        if show_quantity:
            unit = "" if row["um"] == "a corpo" else f" {row['um']}"
            shown = show("a corpo") if row["um"] == "a corpo" and row["quantita"] == 1 else f"{quantity(row['quantita'])}{unit}"
            cells += f'<td class="num">{escape(shown)}</td>'
        if amounts:
            cells += f'<td class="num">{euro(amounts[index], config)}</td>' if amounts[index] is not None else '<td class="num">—</td>'
        page.append(f"<tr>{cells}</tr>")
    page.append("</tbody></table>")
    return "".join(page)


def hours_table(rows: list, result: dict, internal: bool) -> str:
    head = _head(t("Date"), "day") + _head(t("Activity"))
    if internal:
        head += _head(t("Requests"), "num") + _head(t("Unattended"), "num") + _head(t("Measured"), "num")
    head += _head(t("Hours"), "num")
    page = [f"<h2>{escape(t('Days'))}</h2><table><thead><tr>{head}</tr></thead><tbody>"]
    for row in rows:
        labels = [label for label in (row["persona"], "" if row["codice"] == hr.WORK else row["tipo"]) if label]
        tag = f'<div class="tag">{escape(" – ".join(labels))}</div>' if labels else ""
        cells = f'<td class="day">{show_date(row["data"])}</td><td>{escape(row["descrizione"])}{tag}</td>'
        if internal:
            cells += (
                f'<td class="num">{row["richieste"]}</td><td class="num">{number(row["ia"])}</td>'
                f'<td class="num">{number(row["misurate"])}</td>'
            )
        shown = number(row["ore"]) if row["fatturabile"] else f"({number(row['ore'])})"
        page.append(f'<tr>{cells}<td class="num">{shown}</td></tr>')
    if not rows:
        page.append(f'<tr><td colspan="{6 if internal else 3}">{escape(t("No activity in this period."))}</td></tr>')
    total = f'<tr class="sum"><td colspan="2">{escape(t("Total hours"))}</td>'
    if internal:
        total += (
            f'<td class="num">{result["richieste"]}</td><td class="num">{number(result["ore_ia_autonoma"])}</td>'
            f'<td class="num">{number(result["ore_misurate"])}</td>'
        )
    billable = sum(row["ore"] for row in rows if row["fatturabile"])
    page.append(f'{total}<td class="num">{number(billable)}</td></tr></tbody></table>')
    if internal and any(not row["fatturabile"] for row in rows):
        page.append(f'<p class="note">{escape(t("Hours in brackets are not billed."))}</p>')
    return "".join(page)


def expenses_table(result: dict, config: dict, internal: bool) -> str:
    expenses = [entry for entry in result["spese"] if internal or entry["addebita"]]
    if not expenses:
        return ""
    head = _head(t("Date"), "day") + _head(t("Description")) + _head(t("Amount"), "num")
    page = [f"<h2>{escape(t('Expenses'))}</h2><table><thead><tr>{head}</tr></thead><tbody>"]
    for entry in sorted(expenses, key=lambda item: item["data"]):
        tag = "" if entry["addebita"] else f'<div class="tag">{escape(t("Not charged"))}</div>'
        page.append(
            f'<tr><td class="day">{show_date(date.fromisoformat(entry["data"]))}</td>'
            f"<td>{escape(entry['descrizione'])}{tag}</td>"
            f'<td class="num">{euro(entry["importo"], config)}</td></tr>'
        )
    page.append("</tbody></table>")
    return "".join(page)


def fee_lines(result: dict, config: dict) -> list:
    """Da dove viene il compenso, prima di cassa e imposte."""
    lines = []

    def at_rates(key: str) -> list:
        """Ore, tariffa e importo: di norma la tariffa è una sola, con più persone possono essere diverse."""
        return [(number(row["ore"]), euro(row["tariffa"], config), row["importo"]) for row in result["per_tariffa"].get(key) or []]

    if result["criterio"] == BY_HOURS:
        whole = (number(result["ore_fatturabili"]), euro(result["tariffa"], config), result["compenso"])
        for hours, rate, amount in at_rates("ore") or [whole]:
            lines.append((t("Hours: {n} × {rate}", n=hours, rate=rate), amount))
        if result["quota_ia_addebitata"]:
            lines.append((t("Share of software tools"), result["quota_ia_addebitata"]))
    else:
        lines.append((t("Price of the deliverables"), result["prezzo_prodotto"]))
        if result["extra_revisioni"]:
            for hours, rate, amount in at_rates("revisioni"):
                lines.append((t("Extra revisions: {n} h × {rate}", n=hours, rate=rate), amount))
        if result["extra_ore"]:
            for hours, rate, amount in at_rates("extra"):
                lines.append((t("Extra hours: {n} × {rate}", n=hours, rate=rate), amount))
    if result["totale_spese"]:
        lines.append((t("Expenses"), result["totale_spese"]))
    if result.get("gia_fatturato"):
        lines.append((t("Already invoiced"), -result["gia_fatturato"]))
    return lines


def amounts_section(result: dict, config: dict, settings: dict, notes: list) -> str:
    expenses = result.get("spese_da_fatturare", result["totale_spese"])
    due = result.get("da_fatturare", result["totale"])
    lines = invoice_lines(config, settings, money(due - expenses), expenses)
    rows = fee_lines(result, config)
    if config["regime"] != "nessuno":
        rows += lines[2 if expenses else 1 : -1]
    body = "".join(f'<tr><td>{escape(label)}</td><td class="num">{euro(value, config)}</td></tr>' for label, value in rows)
    label, value = lines[-1]
    body += f'<tr class="due"><td>{escape(label)}</td><td class="num">{euro(value, config)}</td></tr>'
    text = "".join(f'<p class="note">{escape(note)}</p>' for note in notes)
    return (
        f'<section><h2>{escape(t("Amounts"))}</h2><div class="money"><div class="notes">{text}</div>'
        f"<table><tbody>{body}</tbody></table></div></section>"
    )


def bullet_section(title: str, items: list) -> str:
    if not items:
        return ""
    return f"<section><h2>{escape(title)}</h2><ul>{''.join(f'<li>{escape(item)}</li>' for item in items)}</ul></section>"


def internal_summary(result: dict, advice: dict, config: dict) -> str:
    per_request = ""
    if result["richieste"]:
        automatic = sum(item.ms for item in result["giornate"]) / hr.MINUTE
        per_request = f"{number(automatic / result['richieste'], 1)} min"

    def amount(value):
        return euro(value, config) if value is not None else t("to be priced")

    facts = [
        (t("Pricing basis"), show(result["criterio"])),
        (t("Value by hours"), amount(advice["secondo_le_ore"])),
        (t("Value by product"), amount(advice["secondo_il_prodotto"])),
        (t("Internal threshold"), amount(advice["soglia_interna"])),
        (t("Hourly yield"), amount(advice["resa_oraria"]) if advice["resa_oraria"] is not None else ""),
        (t("AI sessions"), str(result["sessioni"])),
        (t("Requests to the AI"), str(result["richieste"])),
        (t("Average time per request"), per_request),
        (t("Hours left out of the invoice"), number(result["ore_escluse"])),
        (t("AI tokens"), compact(tokens.totals([item for item in result["giornate"] if not item.person])["token"])),
        (t("Share of AI subscriptions"), amount(result["quota_ia"])),
        (t("Computer use"), f"{number(result['ore_pc'], 1)} h"),
        (t("Computer: wear and electricity"), amount(result["costo_pc"])),
        (t("Uncharged expenses"), amount(result["spese_non_addebitate"])),
    ]
    page = f"<section><h2>{escape(t('Internal data'))}</h2>{facts_list(facts)}</section>"
    adjustments = [f"{item['motivo']}: {quantity(item['percentuale'])}%" for item in advice["valutazione"]["adeguamenti"]]
    activities = [
        t("{name}: {hours} h, {n} requests", name=show(item["nome"]), hours=number(item["ore"]), n=item["richieste"])
        for item in hr.activity_totals(result["giornate"], result["progetto"])
    ]
    page += bullet_section(t("Hours per activity"), activities)
    persons = {}
    for item in result["giornate"]:
        record = persons.setdefault(item.person or config["persona"] or t("You"), [0.0, set()])
        record[0] += item.total_ms / hr.HOUR
        record[1] |= item.tools
    if len(persons) > 1:
        rows = [f"{name}: {number(hours)} h" + (f" ({', '.join(sorted(used))})" if used else "") for name, (hours, used) in sorted(persons.items())]
        page += bullet_section(t("People"), rows)
    reasons = [f"{item['nome']}: {item['motivo']}" for item in advice["valutazione"]["consegne"] if item["motivo"]]
    return page + bullet_section(t("Reasons for the price"), reasons + adjustments)


# --- Documenti --------------------------------------------------------------


def build_html(result: dict, advice: dict, store: dict, entries: dict, config: dict, kind: str, options: dict) -> str:
    """Opzioni: con_ore, con_prezzi, validita (giorni)."""
    settings = project_settings(config, result["progetto"])
    card = product.load(entries, result["progetto"])
    value = product.valuation(card, settings["tariffa"])
    internal = kind == INTERNAL
    accent = branding.readable(config["colore"], "#ffffff")
    rows = group_days(result, store, entries, config, internal)
    by_hours = result["criterio"] == BY_HOURS

    title = result["progetto"]
    page = [
        "<!DOCTYPE html>",
        f'<html lang="{locale_tag()}"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{escape(title_of(kind))} – {escape(title)}</title>",
        f"<style>{CSS}:root {{ --accent: {accent}; }}</style></head><body><main>",
        letterhead(settings),
        f"<h1>{escape(title)}</h1>",
    ]
    if result["cliente"]:
        page.append(f'<p class="client">{escape(result["cliente"])}</p>')
    today = date.today()
    facts = [(t("Document"), title_of(kind)), (t("Date"), show_date(today))]
    if kind == OFFER:
        facts.append((t("Valid until"), show_date(today + timedelta(days=options.get("validita") or 30))))
        if settings["scadenza"]:
            facts.append((t("Planned delivery"), show_date(date.fromisoformat(settings["scadenza"]))))
    elif result["dal"]:
        facts.append((t("Period"), f"{show_date(result['dal'])} – {show_date(result['al'])}"))
    cells = "".join(f"<div><dt>{escape(label)}</dt><dd>{escape(text)}</dd></div>" for label, text in facts)
    page.append(f'<dl class="facts">{cells}</dl>')

    if card["descrizione"] or card["problema"]:
        page.append(f"<section><h2>{escape(t('The work'))}</h2>")
        page.extend(f"<p>{escape(text)}</p>" for text in (card["problema"], card["descrizione"]) if text)
        page.append("</section>")

    amounts = None
    if value["totale"] is not None and not by_hours and (internal or options.get("con_prezzi")):
        amounts = [row["importo"] for row in value["consegne"]]
        if not internal:
            amounts = product.spread(value["consegne"], result["prezzo_prodotto"])
    page.append(deliverables_table(card, value, amounts, config, kind))
    if kind == OFFER:
        page.append(bullet_section(t("Not included"), card["escluso"]))

    shown = rows
    if kind == OFFER:
        shown = []
    elif not internal and not options.get("con_ore"):
        # Con il criterio del prodotto si mostrano solo le ore pagate a parte.
        shown = [row for row in rows if row["a_ore"]]
        if result["criterio"] == BY_PRODUCT:
            shown = [row for row in shown if row["codice"] != hr.EXTRA]
    if internal or shown or (by_hours and kind != OFFER):
        page.append(hours_table(shown, result, internal))
    if kind != OFFER:
        page.append(expenses_table(result, config, internal))

    notes = []
    tools = tools_used(result)
    if config["nota_ia"] and not internal:
        text = t("Artificial intelligence systems are used for instrumental and supporting tasks.")
        notes.append(f"{text[:-1]} ({', '.join(tools)})." if tools else text)
    if config["regime"] != "nessuno" and kind != OFFER:
        notes.append(t("Summary only, not valid as an invoice."))
    page.append(amounts_section(result, config, settings, notes))

    if kind == OFFER:
        terms = list(card["condizioni"])
        included = settings["revisioni_incluse"]
        rate = euro(settings["tariffa"], config)
        if included is not None:
            if included:
                terms.append(t("Revision rounds included: {n}. Further rounds at {rate} per hour.", n=included, rate=rate))
            else:
                terms.append(t("No revision rounds included. They are charged at {rate} per hour.", rate=rate))
        if result["criterio"] == "entrambi":
            terms.append(t("Work outside the deliverables at {rate} per hour, once confirmed.", rate=rate))
        page.append(bullet_section(t("Terms"), terms))
        page.append(
            f'<section class="signs"><div>{escape(t("Signature of the supplier"))}</div>'
            f'<div>{escape(t("Signature for acceptance"))}</div></section>'
        )
    if internal:
        page.append(internal_summary(result, advice, config))
    page.append("</main></body></html>")
    return "\n".join(part for part in page if part)


def write_csv(path: Path, result: dict, store: dict, entries: dict, config: dict, internal: bool) -> None:
    """CSV nello stile della lingua in uso, perché Excel lo apra senza domande."""
    separator, iso = csv_style()

    def plain(value: float) -> str:
        return f"{value:.2f}" if iso else f"{value:.2f}".replace(".", ",")

    def day_of(value: date) -> str:
        return value.isoformat() if iso else show_date(value)

    def answer(value: bool) -> str:
        return t("yes") if value else t("no")

    card = product.load(entries, result["progetto"])
    value = product.valuation(card, result["tariffa"])
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=separator)
        header = [t("Date"), t("Item"), t("Description"), t("Hours"), t("Amount")]
        if internal:
            header += [t("Measured hours"), t("Requests"), t("Unattended hours"), t("Billable")]
        writer.writerow(header)
        for row in value["consegne"]:
            day = day_of(date.fromisoformat(row["data_consegna"])) if row["data_consegna"] else ""
            amount = plain(row["importo"]) if internal and row["importo"] is not None else ""
            writer.writerow([day, t("Deliverable"), _safe_cell(row["nome"]), "", amount] + ([""] * 4 if internal else []))
        for row in group_days(result, store, entries, config, internal):
            if not internal and not row["a_ore"]:
                continue
            line = [day_of(row["data"]), row["tipo"], _safe_cell(row["descrizione"]), plain(row["ore"]), ""]
            if internal:
                line += [plain(row["misurate"]), row["richieste"], plain(row["ia"]), answer(row["fatturabile"])]
            writer.writerow(line)
        for entry in result["spese"]:
            if not internal and not entry["addebita"]:
                continue
            day = day_of(date.fromisoformat(entry["data"]))
            line = [day, t("Expense"), _safe_cell(entry["descrizione"]), "", plain(entry["importo"])]
            if internal:
                line += ["", "", "", answer(entry["addebita"])]
            writer.writerow(line)


def _safe_cell(text: str) -> str:
    """Un testo che inizia con = + - @ verrebbe eseguito come formula."""
    return f"'{text}" if text[:1] in ("=", "+", "-", "@") else text
