"""Documenti: offerta, rendiconto e scheda interna in HTML da stampare in PDF, più il CSV."""

from __future__ import annotations

import csv
from collections import OrderedDict
from datetime import date, timedelta
from html import escape
from pathlib import Path

from . import branding, product
from . import hours as hr
from .pricing import BY_HOURS, BY_PRODUCT, invoice_lines, money
from .storage import project_settings

REPORT = "rendiconto"
OFFER = "offerta"
INTERNAL = "scheda"
TITLES = {REPORT: "Rendiconto", OFFER: "Offerta", INTERNAL: "Scheda interna"}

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


def number(value: float, decimals: int = 2) -> str:
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "\u0001").replace(".", ",").replace("\u0001", ".")


def quantity(value: float) -> str:
    return f"{value:g}".replace(".", ",")


def euro(value: float, config: dict) -> str:
    return f"{number(value)} {config['valuta']}"


def show_date(value: date | None) -> str:
    return value.strftime("%d/%m/%Y") if value else "—"


def kind_label(item: hr.Day, settings: dict) -> str:
    if item.kind == hr.REVISION and item.revision:
        suffix = ""
        if settings["criterio"] != BY_HOURS:
            suffix = ", compresa" if item.revision <= (settings["revisioni_incluse"] or 0) else ", a parte"
        return f"Revisione {item.revision}{suffix}"
    return item.kind.capitalize()


def day_description(project: str, day: date, items: list, store: dict, entries: dict, internal: bool) -> str:
    """Testo della giornata: scritto dall'utente, oppure dall'analisi, oppure ricavato da note e attività.

    Nei documenti per il cliente non finiscono mai le richieste grezze né i nomi dei file.
    """
    key = f"{project}|{day.isoformat()}"
    if entries["descrizioni"].get(key):
        return entries["descrizioni"][key]
    written = entries["descrizioni_auto"].get(key)
    notes = [note for item in items for note in item.notes]
    # L'analisi vede solo le sessioni: le note delle ore inserite a mano vanno aggiunte.
    parts = [written, *notes]
    if internal and not written:
        activities = {}
        for item in items:
            for name, (amount, _prompts) in item.activities.items():
                activities[name] = activities.get(name, 0.0) + amount
        ordered = [name for name, _ms in sorted(activities.items(), key=lambda entry: -entry[1]) if name != hr.GENERIC]
        parts += [name for name in ordered if not any(name.lower() in note.lower() for note in notes)]
        if not any(parts):
            for item in items:
                for session_id in sorted(item.sessions):
                    session = store["sessioni"].get(session_id, {})
                    parts.append(session.get("titolo") or session.get("prima_richiesta") or "")
    unique = list(OrderedDict.fromkeys(part for part in parts if part))
    return "; ".join(unique) or "Attività di commessa"


def group_days(result: dict, store: dict, entries: dict, config: dict, internal: bool) -> list:
    """Righe della tabella: una per giornata e tipo di attività."""
    settings = project_settings(config, result["progetto"])
    rows = []
    for item in result["giornate"]:
        rounded = hr.round_hours(item.total_ms, config)
        billable = hr.is_billable(item, settings)
        if not internal and (not billable or rounded == 0):
            continue
        rows.append(
            {
                "data": item.day,
                "descrizione": day_description(result["progetto"], item.day, [item], store, entries, internal),
                "tipo": kind_label(item, settings),
                "ore": rounded,
                "misurate": item.total_ms / hr.HOUR,
                "richieste": item.prompts,
                "ia": item.machine_ms / hr.HOUR,
                "fatturabile": billable,
                "a_ore": settings["criterio"] == BY_HOURS
                or item.kind == hr.EXTRA
                or (item.kind == hr.REVISION and item.revision > (settings["revisioni_incluse"] or 0)),
            }
        )
    return rows


def tools_used(result: dict, store: dict) -> list:
    names = set()
    for item in result["giornate"]:
        for session_id in item.sessions:
            names.add(store["sessioni"][session_id]["strumento"])
    return sorted(names)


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


def deliverables_table(card: dict, value: dict, amounts: list | None, config: dict, kind: str) -> str:
    rows = value["consegne"]
    if not rows:
        return ""
    show_state = kind != OFFER and any(row["stato"] != product.TODO for row in rows)
    show_quantity = any(row["quantita"] != 1 or row["um"] != "a corpo" for row in rows)
    title = "Cosa comprende" if kind == OFFER else "Lavoro consegnato"
    if kind != OFFER and any(row["stato"] not in (product.READY, product.DONE) for row in rows):
        title = "Consegne"
    head = "<th>Consegna</th>"
    head += "<th>Stato</th>" if show_state else ""
    head += '<th class="num">Quantità</th>' if show_quantity else ""
    head += '<th class="num">Importo</th>' if amounts else ""
    page = [f"<h2>{title}</h2><table><thead><tr>{head}</tr></thead><tbody>"]
    for index, row in enumerate(rows):
        detail = f'<div class="tag">{escape(row["dettaglio"])}</div>' if row["dettaglio"] else ""
        cells = f'<td><span class="item">{escape(row["nome"])}</span>{detail}</td>'
        if show_state:
            state = row["stato"].capitalize()
            if row["stato"] == product.DONE and row["data_consegna"]:
                state = f"Consegnata il {show_date(date.fromisoformat(row['data_consegna']))}"
            cells += f'<td class="day">{escape(state)}</td>'
        if show_quantity:
            unit = "" if row["um"] == "a corpo" else f" {row['um']}"
            shown = "a corpo" if row["um"] == "a corpo" and row["quantita"] == 1 else f"{quantity(row['quantita'])}{unit}"
            cells += f'<td class="num">{escape(shown)}</td>'
        if amounts:
            cells += f'<td class="num">{euro(amounts[index], config)}</td>' if amounts[index] is not None else '<td class="num">—</td>'
        page.append(f"<tr>{cells}</tr>")
    page.append("</tbody></table>")
    return "".join(page)


def hours_table(rows: list, result: dict, internal: bool) -> str:
    head = '<th class="day">Data</th><th>Attività</th>'
    if internal:
        head += '<th class="num">Richieste</th><th class="num">Automatiche</th><th class="num">Misurate</th>'
    page = [f'<h2>Giornate</h2><table><thead><tr>{head}<th class="num">Ore</th></tr></thead><tbody>']
    for row in rows:
        tag = "" if row["tipo"] == "Lavoro" else f'<div class="tag">{escape(row["tipo"])}</div>'
        cells = f'<td class="day">{show_date(row["data"])}</td><td>{escape(row["descrizione"])}{tag}</td>'
        if internal:
            cells += (
                f'<td class="num">{row["richieste"]}</td><td class="num">{number(row["ia"])}</td>'
                f'<td class="num">{number(row["misurate"])}</td>'
            )
        shown = number(row["ore"]) if row["fatturabile"] else f"({number(row['ore'])})"
        page.append(f'<tr>{cells}<td class="num">{shown}</td></tr>')
    if not rows:
        page.append(f'<tr><td colspan="{6 if internal else 3}">Nessuna attività nel periodo.</td></tr>')
    total = '<tr class="sum"><td colspan="2">Totale ore</td>'
    if internal:
        total += (
            f'<td class="num">{result["richieste"]}</td><td class="num">{number(result["ore_ia_autonoma"])}</td>'
            f'<td class="num">{number(result["ore_misurate"])}</td>'
        )
    billable = sum(row["ore"] for row in rows if row["fatturabile"])
    page.append(f'{total}<td class="num">{number(billable)}</td></tr></tbody></table>')
    if internal and any(not row["fatturabile"] for row in rows):
        page.append('<p class="note">Tra parentesi le ore che non si fatturano.</p>')
    return "".join(page)


def expenses_table(result: dict, config: dict, internal: bool) -> str:
    expenses = [entry for entry in result["spese"] if internal or entry["addebita"]]
    if not expenses:
        return ""
    page = [
        '<h2>Spese</h2><table><thead><tr><th class="day">Data</th><th>Descrizione</th>'
        '<th class="num">Importo</th></tr></thead><tbody>'
    ]
    for entry in sorted(expenses, key=lambda item: item["data"]):
        tag = "" if entry["addebita"] else '<div class="tag">Non addebitata</div>'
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
    rate = euro(result["tariffa"], config)
    if result["criterio"] == BY_HOURS:
        lines.append((f"Ore: {number(result['ore_fatturabili'])} × {rate}", result["compenso"]))
        if result["quota_ia_addebitata"]:
            lines.append(("Quota strumenti software", result["quota_ia_addebitata"]))
    else:
        lines.append(("Prezzo delle consegne", result["prezzo_prodotto"]))
        if result["extra_revisioni"]:
            lines.append((f"Revisioni a parte: {number(result['ore_revisioni_extra'])} h × {rate}", result["extra_revisioni"]))
        if result["extra_ore"]:
            lines.append((f"Ore extra: {number(result['ore_extra'])} × {rate}", result["extra_ore"]))
    if result["totale_spese"]:
        lines.append(("Spese", result["totale_spese"]))
    if result.get("gia_fatturato"):
        lines.append(("Già fatturato", -result["gia_fatturato"]))
    return lines


def amounts_section(result: dict, config: dict, settings: dict, notes: list) -> str:
    expenses = result.get("spese_da_fatturare", result["totale_spese"])
    due = result.get("da_fatturare", result["totale"])
    lines = invoice_lines(config, settings, money(due - expenses), expenses)
    rows = fee_lines(result, config)
    if config["regime"] != "nessuno":
        rows += [line for line in lines[:-1] if line[0] not in ("Compenso", "Rimborso spese analitico")]
    body = "".join(f'<tr><td>{escape(label)}</td><td class="num">{euro(value, config)}</td></tr>' for label, value in rows)
    label, value = lines[-1]
    body += f'<tr class="due"><td>{escape(label)}</td><td class="num">{euro(value, config)}</td></tr>'
    text = "".join(f'<p class="note">{escape(note)}</p>' for note in notes)
    return (
        f'<section><h2>Importi</h2><div class="money"><div class="notes">{text}</div>'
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
        return euro(value, config) if value is not None else "da valutare"

    facts = [
        ("Criterio", result["criterio"]),
        ("Valore secondo le ore", amount(advice["secondo_le_ore"])),
        ("Valore secondo il prodotto", amount(advice["secondo_il_prodotto"])),
        ("Soglia interna", amount(advice["soglia_interna"])),
        ("Resa oraria", amount(advice["resa_oraria"]) if advice["resa_oraria"] is not None else ""),
        ("Sessioni con l'IA", str(result["sessioni"])),
        ("Richieste all'IA", str(result["richieste"])),
        ("Tempo medio per richiesta", per_request),
        ("Ore escluse dalla fattura", number(result["ore_escluse"])),
        ("Quota abbonamenti IA", amount(result["quota_ia"])),
        ("Spese non addebitate", amount(result["spese_non_addebitate"])),
    ]
    page = f"<section><h2>Dati interni</h2>{facts_list(facts)}</section>"
    adjustments = [f"{item['motivo']}: {quantity(item['percentuale'])}%" for item in advice["valutazione"]["adeguamenti"]]
    activities = [
        f"{item['nome']}: {number(item['ore'])} h, {item['richieste']} richieste"
        for item in hr.activity_totals(result["giornate"], result["progetto"])
    ]
    page += bullet_section("Ore per attività", activities)
    reasons = [f"{item['nome']}: {item['motivo']}" for item in advice["valutazione"]["consegne"] if item["motivo"]]
    return page + bullet_section("Motivi del prezzo", reasons + adjustments)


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
        '<html lang="it"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>{escape(TITLES[kind])} – {escape(title)}</title>",
        f"<style>{CSS}:root {{ --accent: {accent}; }}</style></head><body><main>",
        letterhead(settings),
        f"<h1>{escape(title)}</h1>",
    ]
    if result["cliente"]:
        page.append(f'<p class="client">{escape(result["cliente"])}</p>')
    today = date.today()
    facts = [("Documento", TITLES[kind]), ("Data", show_date(today))]
    if kind == OFFER:
        facts.append(("Valida fino al", show_date(today + timedelta(days=options.get("validita") or 30))))
        if settings["scadenza"]:
            facts.append(("Consegna prevista", show_date(date.fromisoformat(settings["scadenza"]))))
    elif result["dal"]:
        facts.append(("Periodo", f"{show_date(result['dal'])} – {show_date(result['al'])}"))
    cells = "".join(f"<div><dt>{escape(label)}</dt><dd>{escape(text)}</dd></div>" for label, text in facts)
    page.append(f'<dl class="facts">{cells}</dl>')

    if card["descrizione"] or card["problema"]:
        page.append("<section><h2>Il lavoro</h2>")
        page.extend(f"<p>{escape(text)}</p>" for text in (card["problema"], card["descrizione"]) if text)
        page.append("</section>")

    amounts = None
    if value["totale"] is not None and not by_hours and (internal or options.get("con_prezzi")):
        amounts = [row["importo"] for row in value["consegne"]]
        if not internal:
            amounts = product.spread(value["consegne"], result["prezzo_prodotto"])
    page.append(deliverables_table(card, value, amounts, config, kind))
    if kind == OFFER:
        page.append(bullet_section("Non compreso", card["escluso"]))

    shown = rows
    if kind == OFFER:
        shown = []
    elif not internal and not options.get("con_ore"):
        # Con il criterio del prodotto si mostrano solo le ore pagate a parte.
        shown = [row for row in rows if row["a_ore"]]
        if result["criterio"] == BY_PRODUCT:
            shown = [row for row in shown if not row["tipo"].startswith("Extra")]
    if internal or shown or (by_hours and kind != OFFER):
        page.append(hours_table(shown, result, internal))
    if kind != OFFER:
        page.append(expenses_table(result, config, internal))

    notes = []
    tools = tools_used(result, store)
    if config["nota_ia"] and not internal:
        used = f" ({', '.join(tools)})" if tools else ""
        notes.append(
            f"Per attività strumentali e di supporto si usano sistemi di intelligenza artificiale{used}."
        )
    if config["regime"] != "nessuno" and kind != OFFER:
        notes.append("Prospetto riepilogativo, non valido come fattura.")
    page.append(amounts_section(result, config, settings, notes))

    if kind == OFFER:
        terms = list(card["condizioni"])
        included = settings["revisioni_incluse"]
        rate = euro(settings["tariffa"], config)
        if included is not None:
            count = "Nessun giro di revisione compreso" if included == 0 else f"Giri di revisione compresi: {included}"
            terms.append(f"{count}. Quelli ulteriori a {rate} l'ora.")
        if result["criterio"] == "entrambi":
            terms.append(f"Attività fuori dalle consegne a {rate} l'ora, dopo conferma.")
        page.append(bullet_section("Condizioni", terms))
        page.append('<section class="signs"><div>Firma di chi offre</div><div>Firma per accettazione</div></section>')
    if internal:
        page.append(internal_summary(result, advice, config))
    page.append("</main></body></html>")
    return "\n".join(part for part in page if part)


def write_csv(path: Path, result: dict, store: dict, entries: dict, config: dict, internal: bool) -> None:
    """CSV con punto e virgola e virgola decimale: Excel in italiano lo apre direttamente."""

    def plain(value: float) -> str:
        return number(value).replace(".", "")

    card = product.load(entries, result["progetto"])
    value = product.valuation(card, result["tariffa"])
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=";")
        header = ["Data", "Voce", "Descrizione", "Ore", "Importo"]
        if internal:
            header += ["Ore misurate", "Richieste", "Ore automatiche", "Fatturabile"]
        writer.writerow(header)
        for row in value["consegne"]:
            day = show_date(date.fromisoformat(row["data_consegna"])) if row["data_consegna"] else ""
            amount = plain(row["importo"]) if internal and row["importo"] is not None else ""
            writer.writerow([day, "Consegna", _safe_cell(row["nome"]), "", amount] + ([""] * 4 if internal else []))
        for row in group_days(result, store, entries, config, internal):
            if not internal and not row["a_ore"]:
                continue
            line = [show_date(row["data"]), row["tipo"], _safe_cell(row["descrizione"]), plain(row["ore"]), ""]
            if internal:
                line += [plain(row["misurate"]), row["richieste"], plain(row["ia"]), "sì" if row["fatturabile"] else "no"]
            writer.writerow(line)
        for entry in result["spese"]:
            if not internal and not entry["addebita"]:
                continue
            day = show_date(date.fromisoformat(entry["data"]))
            line = [day, "Spesa", _safe_cell(entry["descrizione"]), "", plain(entry["importo"])]
            if internal:
                line += ["", "", "", "sì" if entry["addebita"] else "no"]
            writer.writerow(line)


def _safe_cell(text: str) -> str:
    """Un testo che inizia con = + - @ verrebbe eseguito come formula."""
    return f"'{text}" if text[:1] in ("=", "+", "-", "@") else text
