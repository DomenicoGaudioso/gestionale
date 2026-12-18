"""Il prodotto di una commessa: cosa si consegna e quanto vale.

Una scheda prodotto contiene le consegne, come le voci di un computo: ognuna ha
quantità e prezzo unitario, oppure le ore che un lavoro così richiede di norma.
"""

from __future__ import annotations

import copy
import json
from datetime import date

from .i18n import t
from .names import canonical, inward, show, show_field
from .storage import GestionaleError

TODO = "da fare"
DOING = "in corso"
READY = "pronta"
DONE = "consegnata"
STATES = (TODO, DOING, READY, DONE)

EMPTY = {
    "descrizione": "",
    "problema": "",
    "consegne": [],
    "adeguamenti": [],
    "escluso": [],
    "condizioni": [],
    "beneficio_annuo": None,
    "beneficio_motivo": "",
}

EMPTY_ITEM = {
    "nome": "",
    "dettaglio": "",
    "quantita": 1.0,
    "um": "a corpo",
    "prezzo": None,
    "ore_riferimento": None,
    "stato": TODO,
    "data_consegna": "",
    "motivo": "",
    # "utente" se l'ha scritta o confermata una persona, "auto" se l'ha riconosciuta l'analisi.
    "origine": "utente",
}


def load(entries: dict, project: str) -> dict:
    card = copy.deepcopy(EMPTY)
    card.update(entries["prodotti"].get(project, {}))
    return card


def _number(value, name: str):
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise GestionaleError(t("{name} must be a number, for example 1250.5.", name=name))
    return float(value)


def clean_item(raw: dict) -> dict:
    if not isinstance(raw, dict) or not str(inward(raw).get("nome") or "").strip():
        raise GestionaleError(t("Every deliverable must have a name."))
    raw = inward(raw)
    unknown = set(raw) - set(EMPTY_ITEM)
    if unknown:
        raise GestionaleError(t("Unknown fields in \"{name}\": {list}.", name=raw['nome'], list=', '.join(sorted(unknown))))
    item = dict(EMPTY_ITEM)
    item.update(raw)
    item["nome"] = str(item["nome"]).strip()
    for key in ("quantita", "prezzo", "ore_riferimento"):
        item[key] = _number(item[key], t("{field} of \"{name}\"", field=show_field(key), name=item["nome"]))
        if item[key] is not None and item[key] < 0:
            raise GestionaleError(t("{field} of \"{name}\" cannot be negative.", field=show_field(key), name=item["nome"]))
    if item["quantita"] is None:
        item["quantita"] = 1.0
    state = canonical(str(item["stato"]), STATES)
    if not state:
        choices = ", ".join(show(code) for code in STATES)
        raise GestionaleError(t("The status of \"{name}\" can be: {list}.", name=item["nome"], list=choices))
    item["stato"] = state
    item["um"] = canonical(str(item["um"]), ("a corpo",)) or item["um"]
    if item["data_consegna"]:
        try:
            date.fromisoformat(item["data_consegna"])
        except ValueError as error:
            raise GestionaleError(t("Invalid delivery date in \"{name}\": use 2026-12-18.", name=item['nome'])) from error
    return item


def clean(raw: dict) -> dict:
    """Controlla una scheda scritta dall'assistente prima di salvarla."""
    if not isinstance(raw, dict):
        raise GestionaleError(t("The product card must be a JSON object."))
    raw = inward(raw)
    unknown = set(raw) - set(EMPTY)
    if unknown:
        raise GestionaleError(t("Unknown fields in the card: {list}.", list=', '.join(sorted(unknown))))
    card = copy.deepcopy(EMPTY)
    card.update(raw)
    for key in ("consegne", "adeguamenti", "escluso", "condizioni"):
        if not isinstance(card[key], list):
            raise GestionaleError(t("{field} must be a list.", field=show_field(key)))
    card["consegne"] = [clean_item(item) for item in card["consegne"]]
    names = [item["nome"].lower() for item in card["consegne"]]
    if len(names) != len(set(names)):
        raise GestionaleError(t("Two deliverables have the same name."))
    adjustments = []
    for item in card["adeguamenti"]:
        if not isinstance(item, dict) or set(item) != {"motivo", "percentuale"} or not item["motivo"]:
            example = json.dumps({show_field("motivo"): t("Urgent job"), show_field("percentuale"): 15}, ensure_ascii=False)
            raise GestionaleError(t("Each adjustment is written like this: {example}.", example=example))
        percent = _number(item["percentuale"], show_field("percentuale"))
        if percent is None or percent <= -100:
            raise GestionaleError(t("The percentage of an adjustment must be above -100."))
        adjustments.append({"motivo": str(item["motivo"]), "percentuale": percent})
    card["adeguamenti"] = adjustments
    card["escluso"] = [str(item) for item in card["escluso"]]
    card["condizioni"] = [str(item) for item in card["condizioni"]]
    card["beneficio_annuo"] = _number(card["beneficio_annuo"], show_field("beneficio_annuo"))
    return card


def item_amount(item: dict, rate: float) -> float | None:
    if item["prezzo"] is not None:
        return round(item["prezzo"] * item["quantita"], 2)
    if item["ore_riferimento"] is not None and rate:
        return round(item["ore_riferimento"] * item["quantita"] * rate, 2)
    return None


def valuation(card: dict, rate: float) -> dict:
    """Valore delle consegne. Il totale è None finché nessuna ha un prezzo."""
    rows = []
    missing = []
    subtotal = 0.0
    for item in card["consegne"]:
        amount = item_amount(item, rate)
        if amount is None:
            missing.append(item["nome"])
        else:
            subtotal += amount
        rows.append({**item, "importo": amount})
    adjustments = []
    total = subtotal
    for item in card["adeguamenti"]:
        amount = round(subtotal * item["percentuale"] / 100, 2)
        adjustments.append({**item, "importo": amount})
        total += amount
    priced = len(rows) > len(missing)
    return {
        "consegne": rows,
        "senza_prezzo": missing,
        "subtotale": round(subtotal, 2) if priced else None,
        "adeguamenti": adjustments,
        "totale": round(total, 2) if priced else None,
    }


def progress(card: dict) -> tuple:
    """Consegne completate (pronte o già consegnate) e totale."""
    done = sum(1 for item in card["consegne"] if item["stato"] in (READY, DONE))
    return done, len(card["consegne"])


def spread(rows: list, total: float) -> list:
    """Ripartisce un prezzo concordato sulle consegne, in proporzione al loro valore."""
    base = sum(row["importo"] or 0 for row in rows)
    if base <= 0:
        return [None for _row in rows]
    amounts = [round((row["importo"] or 0) * total / base, 2) for row in rows]
    largest = max(range(len(rows)), key=lambda index: amounts[index])
    amounts[largest] = round(amounts[largest] + total - sum(amounts), 2)
    return amounts
