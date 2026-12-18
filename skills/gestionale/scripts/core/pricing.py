"""Quanto chiedere e quanto fatturare, secondo il criterio scelto per la commessa.

Criteri:
- ore:       ore lavorate × tariffa;
- prodotto:  prezzo concordato, oppure valore delle consegne;
- entrambi:  prodotto, più le ore segnate come extra.
"""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, timedelta

from . import hours as hr
from . import product
from .i18n import quantity, t
from .names import canonical
from .storage import project_settings

BY_HOURS = "ore"
BY_PRODUCT = "prodotto"
BOTH = "entrambi"
CRITERIA = (BY_HOURS, BY_PRODUCT, BOTH)

BOLLO_SOGLIA = 77.47
BOLLO = 2.0


def money(value: float) -> float:
    return round(value + 1e-9, 2)


def billed_total(entries: dict, project: str) -> float:
    return money(sum(item["importo"] for item in entries["fatture"] if item["progetto"] == project))


def last_billed_day(entries: dict, project: str) -> date | None:
    days = [date.fromisoformat(item["fino_a"]) for item in entries["fatture"] if item["progetto"] == project]
    return max(days) if days else None


def ai_share(days: list, config: dict, project: str, start: date | None, end: date | None) -> float:
    """Quota degli abbonamenti: ogni mese si ripartisce in base alle ore passate con l'IA."""
    monthly = config["abbonamenti_mensili"]
    if not monthly:
        return 0.0
    totals = defaultdict(float)
    owned = defaultdict(float)
    for item in days:
        month = (item.day.year, item.day.month)
        totals[month] += item.ms
        if item.project != project:
            continue
        if (start and item.day < start) or (end and item.day > end):
            continue
        owned[month] += item.ms
    share = 0.0
    for month, amount in owned.items():
        if totals[month] > 0:
            share += _accrued(monthly, month) * amount / totals[month]
    return money(share)


def _accrued(monthly: float, month: tuple) -> float:
    """Costo maturato: intero per i mesi chiusi, in proporzione ai giorni per quello in corso."""
    today = date.today()
    if month != (today.year, today.month):
        return monthly
    return monthly * today.day / calendar.monthrange(today.year, today.month)[1]


def statement(days: list, entries: dict, config: dict, project: str, start: date | None, end: date | None) -> dict:
    """Ore, spese e importi di una commessa nel periodo."""
    settings = project_settings(config, project)
    selected = [item for item in hr.in_period(days, start, end) if item.project == project]
    rate = settings["tariffa"]
    hours = {
        "misurate": 0.0,
        "fatturabili": 0.0,
        "escluse": 0.0,
        "revisioni_extra": 0.0,
        "extra": 0.0,
        "automatiche": 0.0,
    }
    prompts = 0
    sessions = set()
    for item in selected:
        rounded = hr.round_hours(item.total_ms, config)
        hours["misurate"] += item.total_ms / hr.HOUR
        hours["automatiche"] += item.machine_ms / hr.HOUR
        prompts += item.prompts
        sessions |= item.sessions
        if not hr.is_billable(item, settings):
            hours["escluse"] += rounded
            continue
        hours["fatturabili"] += rounded
        if item.kind == hr.EXTRA:
            hours["extra"] += rounded
        if item.kind == hr.REVISION and item.revision > (settings["revisioni_incluse"] or 0):
            hours["revisioni_extra"] += rounded

    expenses = []
    for entry in entries["spese"]:
        day = date.fromisoformat(entry["data"])
        if entry["progetto"] != project or (start and day < start) or (end and day > end):
            continue
        expenses.append(entry)

    card = product.load(entries, project)
    value = product.valuation(card, rate)
    result = {
        "progetto": project,
        "cliente": settings["cliente"],
        "criterio": settings["criterio"],
        "dal": start or (min(item.day for item in selected) if selected else None),
        "al": end or (max(item.day for item in selected) if selected else None),
        "tariffa": rate,
        "ore_misurate": hours["misurate"],
        "ore_fatturabili": hours["fatturabili"],
        "ore_escluse": hours["escluse"],
        "ore_revisioni_extra": hours["revisioni_extra"],
        "ore_extra": hours["extra"],
        "ore_ia_autonoma": hours["automatiche"],
        "richieste": prompts,
        "sessioni": len(sessions),
        "giornate": selected,
        "spese": expenses,
        "totale_spese": money(sum(entry["importo"] for entry in expenses if entry["addebita"])),
        "spese_non_addebitate": money(sum(entry["importo"] for entry in expenses if not entry["addebita"])),
        "quota_ia": ai_share(days, config, project, start, end),
        "quota_ia_addebitata": 0.0,
        "prezzo_concordato": settings["prezzo"],
        "valore_prodotto": value["totale"],
        "prezzo_prodotto": 0.0,
        "extra_revisioni": 0.0,
        "extra_ore": 0.0,
    }
    if settings["criterio"] == BY_HOURS:
        result["compenso"] = money(hours["fatturabili"] * rate)
        if config["addebita_ia"] and not settings["interno"]:
            result["quota_ia_addebitata"] = result["quota_ia"]
    else:
        agreed = settings["prezzo"] if settings["prezzo"] is not None else value["totale"]
        result["prezzo_prodotto"] = money(agreed or 0.0)
        result["extra_revisioni"] = money(hours["revisioni_extra"] * rate)
        if settings["criterio"] == BOTH:
            result["extra_ore"] = money(hours["extra"] * rate)
        result["compenso"] = money(result["prezzo_prodotto"] + result["extra_revisioni"] + result["extra_ore"])
    if settings["interno"]:
        result["compenso"] = 0.0
    result["totale"] = money(result["compenso"] + result["quota_ia_addebitata"] + result["totale_spese"])
    return result


def to_invoice(days: list, entries: dict, config: dict, project: str, end: date | None = None) -> dict:
    """Quanto resta da fatturare: le ore dopo l'ultima fattura, oppure il residuo del prezzo."""
    settings = project_settings(config, project)
    last = last_billed_day(entries, project)
    if settings["criterio"] == BY_HOURS:
        start = last + timedelta(days=1) if last else None
        result = statement(days, entries, config, project, start, end)
        result["gia_fatturato"] = 0.0
        result["da_fatturare"] = 0.0 if settings["interno"] else result["totale"]
        result["spese_da_fatturare"] = 0.0 if settings["interno"] else result["totale_spese"]
        return result
    result = statement(days, entries, config, project, None, end)
    result["gia_fatturato"] = billed_total(entries, project)
    remaining = 0.0 if settings["interno"] else result["totale"] - result["gia_fatturato"]
    result["da_fatturare"] = money(max(0.0, remaining))
    recent = 0.0
    for entry in result["spese"]:
        if entry["addebita"] and (last is None or date.fromisoformat(entry["data"]) > last):
            recent += entry["importo"]
    result["spese_da_fatturare"] = money(min(recent, result["da_fatturare"]))
    return result


def advice(days: list, entries: dict, config: dict, project: str) -> dict:
    """Le valutazioni affiancate, il prezzo secondo il criterio scelto e la soglia interna.

    Gli importi sono compensi: le spese da addebitare si aggiungono a parte.
    """
    settings = project_settings(config, project)
    rate = settings["tariffa"]
    base = statement(days, entries, config, project, None, None)
    card = product.load(entries, project)
    value = product.valuation(card, rate)
    quota = base["quota_ia"] if config["addebita_ia"] else 0.0
    by_hours = money(base["ore_fatturabili"] * rate + quota)
    revisions = money(base["ore_revisioni_extra"] * rate)
    by_product = None
    both = None
    if value["totale"] is not None:
        by_product = money(value["totale"] + revisions)
        both = money(by_product + base["ore_extra"] * rate)
    chosen = {BY_HOURS: by_hours, BY_PRODUCT: by_product, BOTH: both}[settings["criterio"]]

    own_costs = base["quota_ia"] + base["spese_non_addebitate"]
    planned = max(base["ore_fatturabili"], settings["ore_previste"] or 0.0)
    threshold = money(planned * rate + own_costs)
    price = chosen
    if settings["criterio"] != BY_HOURS and settings["prezzo"] is not None:
        price = base["compenso"]
    spent = max(base["ore_misurate"], settings["ore_previste"] or 0.0)
    result = {
        "progetto": project,
        "cliente": settings["cliente"],
        "criterio": settings["criterio"],
        "tariffa": rate,
        "secondo_le_ore": by_hours,
        "secondo_il_prodotto": by_product,
        "entrambi": both,
        "proposto": chosen,
        "prezzo_concordato": settings["prezzo"],
        "da_chiedere": price,
        "spese_da_addebitare": base["totale_spese"],
        "soglia_interna": threshold,
        "resa_oraria": (price - own_costs) / spent if price is not None and spent > 0 else None,
        "beneficio_annuo": card["beneficio_annuo"],
        "mesi_di_rientro": None,
        "valutazione": value,
        "ore_misurate": base["ore_misurate"],
        "ore_fatturabili": base["ore_fatturabili"],
        "ore_previste": settings["ore_previste"],
        "ore_extra": base["ore_extra"],
        "ore_revisioni_extra": base["ore_revisioni_extra"],
    }
    if price and card["beneficio_annuo"]:
        result["mesi_di_rientro"] = price / (card["beneficio_annuo"] / 12)
    return result


def percent_text(share: float) -> str:
    return f"{quantity(round(share * 100, 4))}%"


def invoice_lines(config: dict, settings: dict, fees: float, expenses: float) -> list:
    """Voci della fattura secondo il regime impostato. Prospetto indicativo."""
    lines = [(t("Fee"), money(fees))]
    if expenses:
        lines.append((t("Reimbursed expenses"), money(expenses)))
    regime = config["regime"]
    if regime == "nessuno":
        lines.append((t("Total"), money(fees + expenses)))
        return lines
    if regime == "semplice":
        # Fuori dall'Italia: una sola imposta sul totale, con il nome che ha in quel paese.
        taxable = money(fees + expenses)
        tax = money(taxable * config["aliquota_iva"])
        name = config["nome_imposta"] or t("VAT")
        lines.append((t("Taxable amount"), taxable))
        lines.append((f"{name} {percent_text(config['aliquota_iva'])}", tax))
        lines.append((t("Amount due"), money(taxable + tax)))
        return lines

    contribution = 0.0
    withholding_base = fees
    percent = percent_text(config["aliquota_cassa"])
    fund = config["cassa"].strip()
    if fund.lower() == "inps":
        contribution = money(fees * config["aliquota_cassa"])
        withholding_base = fees + contribution
        lines.append((t("INPS contribution {percent}", percent=percent), contribution))
    elif fund and canonical(fund, ("nessuno",)) == "" and fund.lower() != "nessuna":
        # Il contributo integrativo segue il volume d'affari IVA, quindi comprende i rimborsi.
        contribution = money((fees + expenses) * config["aliquota_cassa"])
        lines.append((t("Pension fund contribution {fund} {percent}", fund=fund, percent=percent), contribution))

    taxable = money(fees + expenses + contribution)
    if regime == "forfettario":
        total = taxable
        if taxable > BOLLO_SOGLIA:
            lines.append((t("Stamp duty"), BOLLO))
            total = money(total + BOLLO)
        lines.append((t("Invoice total"), total))
        lines.append((t("Amount due"), total))
        return lines

    vat = money(taxable * config["aliquota_iva"])
    total = money(taxable + vat)
    name = config["nome_imposta"] or t("VAT")
    lines.append((t("Taxable amount"), taxable))
    lines.append((f"{name} {percent_text(config['aliquota_iva'])}", vat))
    lines.append((t("Invoice total"), total))
    if settings["ritenuta"]:
        withheld = money(withholding_base * config["aliquota_ritenuta"])
        lines.append((t("Withholding tax {percent}", percent=percent_text(config["aliquota_ritenuta"])), -withheld))
        total = money(total - withheld)
    lines.append((t("Amount due"), total))
    return lines
