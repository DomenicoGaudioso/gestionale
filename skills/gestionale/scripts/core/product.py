"""Il prodotto di una commessa: cosa si consegna e quanto vale.

Una scheda prodotto contiene le consegne, come le voci di un computo: ognuna ha
quantità e prezzo unitario, oppure le ore che un lavoro così richiede di norma.
"""

from __future__ import annotations

import copy
from datetime import date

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
        raise GestionaleError(f"{name} deve essere un numero, per esempio 1250.5.")
    return float(value)


def clean_item(raw: dict) -> dict:
    if not isinstance(raw, dict) or not str(raw.get("nome") or "").strip():
        raise GestionaleError("Ogni consegna deve avere un nome.")
    unknown = set(raw) - set(EMPTY_ITEM)
    if unknown:
        raise GestionaleError(f"Campi sconosciuti in «{raw['nome']}»: {', '.join(sorted(unknown))}.")
    item = dict(EMPTY_ITEM)
    item.update(raw)
    item["nome"] = str(item["nome"]).strip()
    for key in ("quantita", "prezzo", "ore_riferimento"):
        item[key] = _number(item[key], f"{key} di «{item['nome']}»")
        if item[key] is not None and item[key] < 0:
            raise GestionaleError(f"{key} di «{item['nome']}» non può essere negativo.")
    if item["quantita"] is None:
        item["quantita"] = 1.0
    if item["stato"] not in STATES:
        raise GestionaleError(f"Lo stato di «{item['nome']}» può essere: {', '.join(STATES)}.")
    if item["data_consegna"]:
        try:
            date.fromisoformat(item["data_consegna"])
        except ValueError as error:
            raise GestionaleError(f"Data di consegna non valida in «{item['nome']}»: usa 2026-12-18.") from error
    return item


def clean(raw: dict) -> dict:
    """Controlla una scheda scritta dall'assistente prima di salvarla."""
    if not isinstance(raw, dict):
        raise GestionaleError("La scheda prodotto deve essere un oggetto JSON.")
    unknown = set(raw) - set(EMPTY)
    if unknown:
        raise GestionaleError(f"Campi sconosciuti nella scheda: {', '.join(sorted(unknown))}.")
    card = copy.deepcopy(EMPTY)
    card.update(raw)
    for key in ("consegne", "adeguamenti", "escluso", "condizioni"):
        if not isinstance(card[key], list):
            raise GestionaleError(f"{key} deve essere un elenco.")
    card["consegne"] = [clean_item(item) for item in card["consegne"]]
    names = [item["nome"].lower() for item in card["consegne"]]
    if len(names) != len(set(names)):
        raise GestionaleError("Due consegne hanno lo stesso nome.")
    adjustments = []
    for item in card["adeguamenti"]:
        if not isinstance(item, dict) or set(item) != {"motivo", "percentuale"} or not item["motivo"]:
            raise GestionaleError('Ogni adeguamento va scritto così: {"motivo": "Urgenza", "percentuale": 15}.')
        percent = _number(item["percentuale"], "percentuale")
        if percent is None or percent <= -100:
            raise GestionaleError("La percentuale di un adeguamento deve essere maggiore di -100.")
        adjustments.append({"motivo": str(item["motivo"]), "percentuale": percent})
    card["adeguamenti"] = adjustments
    card["escluso"] = [str(item) for item in card["escluso"]]
    card["condizioni"] = [str(item) for item in card["condizioni"]]
    card["beneficio_annuo"] = _number(card["beneficio_annuo"], "beneficio_annuo")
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
