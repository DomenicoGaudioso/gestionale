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
from . import product, tokens
from .i18n import number, quantity, t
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


def rate_of(item: hr.Day, settings: dict, config: dict) -> float:
    """La tariffa di chi ha lavorato: quella della commessa, se per quella persona non ne è stata scelta una."""
    name = " ".join((item.person or config["persona"]).split()).casefold()
    for person, rate in (settings.get("tariffe") or {}).items():
        if name and " ".join(person.split()).casefold() == name:
            return rate
    return settings["tariffa"]


def _by_rate(groups: dict) -> list:
    """Ore e importo per ogni tariffa, dalla più alta: così le righe di un documento sommano al totale."""
    return [{"tariffa": rate, "ore": hours, "importo": money(hours * rate)} for rate, hours in sorted(groups.items(), reverse=True)]


def ai_share(days: list, config: dict, project: str, start: date | None, end: date | None) -> float:
    """Quota degli abbonamenti: ogni mese si ripartisce in base ai token usati, o alle ore dove non si conoscono.

    Solo il proprio lavoro: quello dei colleghi pesa sui loro abbonamenti.
    """
    days = [item for item in days if not item.person]
    monthly = config["abbonamenti_mensili"]
    if not monthly:
        return 0.0
    return money(sum(_accrued(monthly, month) * share for month, share in tokens.shares(days, project, start, end).items()))


def computer_costs(days: list, config: dict) -> dict:
    """Uso del computer nelle giornate date, e quanto è costato fra usura ed energia.

    Usura: prezzo ÷ ore di vita previste, per ogni ora d'uso. Energia: potenza media × ore × prezzo al kWh.
    """
    used = sum(item.pc_ms for item in days) / hr.HOUR
    life = config["pc_ore_vita"]
    wear = config["pc_prezzo"] / life * used if life else 0.0
    energy = config["pc_watt"] / 1000 * used
    power = energy * config["prezzo_energia"]
    return {
        "ore_pc": used,
        "usura_pc": money(wear),
        "energia_kwh": round(energy, 2),
        "costo_energia": money(power),
        "costo_pc": money(wear + power),
    }


def own_costs(base: dict) -> float:
    """Ciò che la commessa costa a te e che il cliente non vede come voce a parte."""
    return base["quota_ia"] + base["costo_pc"] + base["spese_non_addebitate"]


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
    worth = {"ore": defaultdict(float), "revisioni": defaultdict(float), "extra": defaultdict(float)}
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
        own_rate = rate_of(item, settings, config)
        worth["ore"][own_rate] += rounded
        if item.kind == hr.EXTRA:
            hours["extra"] += rounded
            worth["extra"][own_rate] += rounded
        if item.kind == hr.REVISION and item.revision > (settings["revisioni_incluse"] or 0):
            hours["revisioni_extra"] += rounded
            worth["revisioni"][own_rate] += rounded
    by_rate = {key: _by_rate(groups) for key, groups in worth.items()}
    values = {key: money(sum(row["importo"] for row in rows)) for key, rows in by_rate.items()}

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
        "tariffa_media": values["ore"] / hours["fatturabili"] if hours["fatturabili"] else rate,
        "per_tariffa": by_rate,
        "valore_ore": values["ore"],
        "valore_extra": values["extra"],
        "valore_revisioni": values["revisioni"],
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
        **computer_costs(selected, config),
        "prezzo_concordato": settings["prezzo"],
        "valore_prodotto": value["totale"],
        "prezzo_prodotto": 0.0,
        "extra_revisioni": 0.0,
        "extra_ore": 0.0,
    }
    if settings["criterio"] == BY_HOURS:
        result["compenso"] = values["ore"]
        if config["addebita_ia"] and not settings["interno"]:
            result["quota_ia_addebitata"] = result["quota_ia"]
    else:
        agreed = settings["prezzo"] if settings["prezzo"] is not None else value["totale"]
        result["prezzo_prodotto"] = money(agreed or 0.0)
        result["extra_revisioni"] = values["revisioni"]
        if settings["criterio"] == BOTH:
            result["extra_ore"] = values["extra"]
        result["compenso"] = money(result["prezzo_prodotto"] + result["extra_revisioni"] + result["extra_ore"])
    if settings["interno"]:
        result["compenso"] = 0.0
    result["totale"] = money(result["compenso"] + result["quota_ia_addebitata"] + result["totale_spese"])
    return result


def _left_to_invoice(entries: dict, settings: dict, project: str, remaining: float) -> float:
    """A lavoro concluso e incassato resta da fatturare solo ciò che è stato pagato, non il dovuto."""
    if settings["interno"]:
        return 0.0
    received = received_total(entries, project)
    if settings["stato"] == CLOSED and received:
        remaining = received - billed_total(entries, project)
    return money(max(0.0, remaining))


def to_invoice(days: list, entries: dict, config: dict, project: str, end: date | None = None) -> dict:
    """Quanto resta da fatturare: le ore dopo l'ultima fattura, oppure il residuo del prezzo."""
    settings = project_settings(config, project)
    last = last_billed_day(entries, project)
    if settings["criterio"] == BY_HOURS:
        start = last + timedelta(days=1) if last else None
        result = statement(days, entries, config, project, start, end)
        result["gia_fatturato"] = 0.0
        result["da_fatturare"] = _left_to_invoice(entries, settings, project, result["totale"])
        result["spese_da_fatturare"] = 0.0 if settings["interno"] else result["totale_spese"]
        return result
    result = statement(days, entries, config, project, None, end)
    result["gia_fatturato"] = billed_total(entries, project)
    result["da_fatturare"] = _left_to_invoice(entries, settings, project, result["totale"] - result["gia_fatturato"])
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
    by_hours = money(base["valore_ore"] + quota)
    revisions = base["valore_revisioni"]
    by_product = None
    both = None
    if value["totale"] is not None:
        by_product = money(value["totale"] + revisions)
        both = money(by_product + base["valore_extra"])
    chosen = {BY_HOURS: by_hours, BY_PRODUCT: by_product, BOTH: both}[settings["criterio"]]

    own = own_costs(base)
    left = max(0.0, (settings["ore_previste"] or 0.0) - base["ore_fatturabili"])
    threshold = money(base["valore_ore"] + left * base["tariffa_media"] + own)
    price = chosen
    if settings["criterio"] != BY_HOURS and settings["prezzo"] is not None:
        price = base["compenso"]
    spent = max(base["ore_misurate"], settings["ore_previste"] or 0.0)
    result = {
        "progetto": project,
        "cliente": settings["cliente"],
        "criterio": settings["criterio"],
        "tariffa": rate,
        "tariffa_media": base["tariffa_media"],
        "per_tariffa": base["per_tariffa"],
        "secondo_le_ore": by_hours,
        "secondo_il_prodotto": by_product,
        "entrambi": both,
        "proposto": chosen,
        "prezzo_concordato": settings["prezzo"],
        "da_chiedere": price,
        "spese_da_addebitare": base["totale_spese"],
        "soglia_interna": threshold,
        "resa_oraria": (price - own) / spent if price is not None and spent > 0 else None,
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


# --- Preventivo e consuntivo ------------------------------------------------------

CLOSED = "conclusa"
# Sotto i tre minuti, o il 2% dell'importo, non c'è nulla da spiegare.
NEGLIGIBLE = 0.05
TOLERANCE = 0.98

LOW_PRICE = "prezzo basso"
LOW_ESTIMATE = "stima bassa"
ADDED_WORK = "lavoro aggiunto"
LOW_INCOME = "incasso basso"
LOW_YIELD = "resa bassa"


def received_total(entries: dict, project: str) -> float:
    return money(sum(item["importo"] for item in entries["incassi"] if item["progetto"] == project))


def paid_apart(item: hr.Day, settings: dict) -> bool:
    """Ore che il cliente paga oltre al prezzo: non consumano il preventivo."""
    if settings["criterio"] == BY_HOURS:
        return False
    if item.kind == hr.REVISION:
        return item.revision > (settings["revisioni_incluse"] or 0)
    return item.kind == hr.EXTRA and settings["criterio"] == BOTH


def review(days: list, entries: dict, config: dict, project: str) -> dict:
    """Preventivo contro consuntivo: se si è andati oltre, perché, e quanto ha reso davvero.

    Sono problemi diversi, con rimedi diversi:
    - il preventivo era sbagliato: il prezzo non copriva le ore previste, o il lavoro previsto ne ha chieste di più;
    - il budget è stato sforato da lavoro che nel preventivo non c'era: revisioni, extra, correzioni;
    - il cliente ha pagato meno del dovuto.

    Il limite sono le ore previste. Se mancano, le ore che il prezzo paga alla propria tariffa. Se il prezzo
    non si conosceva, quelle pagate dall'incasso, che si può sapere anche solo alla fine.
    """
    settings = project_settings(config, project)
    base = statement(days, entries, config, project, None, None)
    rate = base["tariffa_media"]
    quoted = base["prezzo_prodotto"] if settings["criterio"] != BY_HOURS else 0.0
    own = own_costs(base)
    closed = settings["stato"] == CLOSED
    received = received_total(entries, project)
    # A lavoro concluso l'incasso è definitivo. Se non è stato segnato, fa fede ciò che è stato fatturato.
    known = (received or billed_total(entries, project)) if closed else 0.0
    income = known - base["totale_spese"] if known else None

    apart = added = 0.0
    for item in base["giornate"]:
        amount = item.total_ms / hr.HOUR
        if paid_apart(item, settings):
            apart += amount
        elif item.kind in (hr.REVISION, hr.EXTRA, hr.FIX):
            added += amount
    used = base["ore_misurate"] - apart
    planned = settings["ore_previste"] or None
    covered = max(0.0, (quoted - own) / rate) if quoted and rate else None
    paid = max(0.0, (income - own) / rate) if income is not None and rate else None
    limit = planned or covered or paid

    fee = income
    spent = base["ore_misurate"]
    if fee is None and (quoted or settings["criterio"] == BY_HOURS):
        fee = base["compenso"] + base["quota_ia_addebitata"]
        spent = max(spent, planned or 0.0)
    result = {
        "progetto": project,
        "ore_previste": planned,
        "ore_coperte": covered,
        "ore_limite": limit,
        "ore_usate": used,
        "ore_lavoro_previsto": used - added,
        "ore_a_parte": apart,
        "ore_oltre": 0.0,
        "ore_aggiunte": 0.0,
        "ore_sottostimate": 0.0,
        "dovuto": base["totale"] if quoted or settings["criterio"] == BY_HOURS else None,
        "incassato": received,
        "definitivo": income is not None,
        "resa_oraria": (fee - own) / spent if fee and spent > 0 else None,
        "esiti": [],
    }
    if settings["interno"]:
        return {**result, "ore_limite": None, "dovuto": None, "resa_oraria": None}
    if planned and covered is not None and covered < planned * TOLERANCE:
        result["esiti"].append(LOW_PRICE)
    if limit and used - limit > NEGLIGIBLE:
        over = used - limit
        short = max(0.0, over - added)
        result.update(ore_oltre=over, ore_sottostimate=short, ore_aggiunte=over - short)
        result["esiti"].append(LOW_ESTIMATE if short >= over - short else ADDED_WORK)
    if closed and received and result["dovuto"] and received < result["dovuto"] * TOLERANCE:
        result["esiti"].append(LOW_INCOME)
    if income is not None and rate and not result["esiti"] and result["resa_oraria"] is not None and result["resa_oraria"] < rate * TOLERANCE:
        result["esiti"].append(LOW_YIELD)
    return result


def review_texts(result: dict) -> list:
    """Ogni causa in una frase, senza importi: compaiono anche quando nel cruscotto sono nascosti."""
    texts = []
    for code in result["esiti"]:
        if code == LOW_PRICE:
            texts.append(t("Quote too low: the price does not cover the planned hours"))
        elif code == ADDED_WORK:
            texts.append(t("Over budget: {n} hours of revisions, extras and fixes", n=number(result["ore_aggiunte"], 1)))
        elif code == LOW_INCOME:
            percent = quantity(round(result["incassato"] / result["dovuto"] * 100))
            texts.append(t("The client paid {percent}% of the amount due", percent=percent))
        elif code == LOW_YIELD:
            texts.append(t("What you were paid yields less than your rate"))
        else:
            percent = quantity(round((result["ore_limite"] + result["ore_sottostimate"]) / result["ore_limite"] * 100))
            if result["ore_previste"]:
                texts.append(t("Quote underestimated: the planned work took {percent}% of the hours", percent=percent))
            elif result["ore_coperte"]:
                texts.append(t("Quote too low: the work took {percent}% of the hours the price covers", percent=percent))
            else:
                texts.append(t("Paid too little: the work took {percent}% of the hours the income covers", percent=percent))
    return texts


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
