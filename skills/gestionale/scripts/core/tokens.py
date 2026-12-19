"""Token e abbonamenti: quanto ha preso ogni commessa e quanto ne prenderà un lavoro nuovo.

I token sono tre numeri, [nuovi, riletti, scritti], e non valgono uguale: quelli riletti dalla memoria
della conversazione sono i più numerosi e consumano poco, quelli scritti consumano molto. Per confrontare
le commesse si pesano con le proporzioni dei listini pubblici. È una stima: come li conta un piano non si sa.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from . import hours as hr

WEIGHTS = (1.0, 0.1, 5.0)

MIN_HOURS = 1.0  # una commessa con meno ore non dice nulla sul consumo abituale
OWN_HOURS = 3.0  # da qui in poi una commessa si prevede con il suo stesso consumo
HISTORY_DAYS = 90
MIN_HISTORY = 7
WINDOWS = 4  # finestre recenti su cui misurare quanto vale il limite
MIN_PERCENT = 3  # la percentuale è a numeri interi: sotto, l'errore sarebbe troppo grande


def weigh(spent: list) -> float:
    return sum(amount * weight for amount, weight in zip(spent, WEIGHTS))


def _sum(groups) -> list:
    return [sum(column) for column in zip(*groups)] or [0, 0, 0]


def totals(days: list) -> dict:
    """Token delle giornate date, in tutto e scritti dall'IA, con le ore di lavoro in cui sono stati usati."""
    spent = _sum(group for item in days for group in item.tokens.values())
    hours = sum(item.ms for item in days if item.tokens) / hr.HOUR
    return {
        "token": sum(spent),
        "token_scritti": spent[2],
        "token_per_ora": sum(spent) / hours if hours >= 0.25 else None,
        "peso": weigh(spent),
        "ore_con_token": hours,
        "ore_senza_token": sum(item.ms for item in days if not item.tokens) / hr.HOUR,
    }


def by_activity(days: list) -> list:
    """Token per attività, dalla più pesante."""
    found = defaultdict(lambda: [0, 0, 0])
    for item in days:
        for (_tool, name), spent in item.tokens.items():
            found[name] = _sum([found[name], spent])
    whole = sum(weigh(spent) for spent in found.values())
    rows = [
        {"nome": name, "token": sum(spent), "token_scritti": spent[2], "quota": weigh(spent) / whole if whole else 0.0}
        for name, spent in found.items()
    ]
    return sorted(rows, key=lambda row: (-row["quota"], row["nome"].lower()))


def by_tool(days: list) -> dict:
    """Peso dei token per strumento."""
    found = defaultdict(float)
    for item in days:
        for (tool, _name), spent in item.tokens.items():
            found[tool] += weigh(spent)
    return dict(found)


# --- Quote dell'abbonamento ----------------------------------------------------------


def _month(day: date) -> tuple:
    return day.year, day.month


def _loads(days: list) -> list:
    """Quanto pesa ogni giornata sul suo mese. Dove i token mancano, si stimano dalle ore."""
    weights = defaultdict(float)
    hours = defaultdict(float)
    for item in days:
        if item.tokens and item.ms:
            for key in (_month(item.day), None):
                weights[key] += weigh(_sum(item.tokens.values()))
                hours[key] += item.ms
    found = []
    for item in days:
        if item.tokens:
            found.append(weigh(_sum(item.tokens.values())))
            continue
        key = _month(item.day) if hours.get(_month(item.day)) else None
        # Nessun token da nessuna parte: si ripartisce secondo le ore.
        found.append(item.ms * (weights[key] / hours[key] if hours.get(key) else 1.0))
    return found


def shares(days: list, project: str, start: date | None = None, end: date | None = None) -> dict:
    """Parte dell'uso dell'IA che la commessa si è presa, mese per mese: {(anno, mese): da 0 a 1}."""
    whole = defaultdict(float)
    owned = defaultdict(float)
    for item, load in zip(days, _loads(days)):
        month = _month(item.day)
        whole[month] += load
        if item.project == project and not (start and item.day < start) and not (end and item.day > end):
            owned[month] += load
    return {month: amount / whole[month] for month, amount in sorted(owned.items()) if amount > 0}


def share_of(days: list, project: str) -> float:
    """Parte dell'uso dell'IA nelle giornate date, senza distinguere i mesi."""
    loads = _loads(days)
    whole = sum(loads)
    return sum(load for item, load in zip(days, loads) if item.project == project) / whole if whole else 0.0


# --- Limite del piano ------------------------------------------------------------------


def _history(store: dict) -> dict:
    """Per strumento, i token di ogni turno: {inizio: peso}, o None dove il registro non li dice tutti."""
    found = defaultdict(dict)
    for session in store["sessioni"].values():
        turns = found[session["strumento"]]
        for start, _end, _active, spent, *_rest in session["turni"]:
            # Le conversazioni riprese ricopiano i turni: contano una volta sola.
            weight = weigh(spent) if isinstance(spent, list) else None if spent else 0.0
            known = turns.get(start, 0.0)
            turns[start] = None if weight is None or known is None else max(known, weight)
    return found


def capacity(store: dict, readings: dict) -> dict:
    """Quanto vale il limite intero di ogni piano: {strumento: {"minuti": durata, "peso": token pesati}}.

    Si confronta la percentuale che lo strumento dichiara con i token usati nella stessa finestra.
    """
    history = _history(store)
    found = {}
    for tool, known in readings.items():
        used = percent = 0.0
        turns = history.get(tool) or {}
        recent = [reading for reading in known if abs(reading[0] - known[-1][0]) <= 10]
        for minutes, share, ends, moment in recent[-WINDOWS:]:
            inside = [weight for start, weight in turns.items() if ends - minutes * 60_000 <= start <= moment]
            if share > 0 and inside and None not in inside and sum(inside) > 0:
                used += sum(inside)
                percent += share
        if percent >= MIN_PERCENT:
            found[tool] = {"minuti": known[-1][0], "peso": used / percent * 100}
    return found


def limits_taken(days: list, limits: dict) -> dict:
    """Parte di un limite intero presa dalle giornate date, per strumento. Può superare 1: più di una settimana."""
    return {tool: weight / limits[tool]["peso"] for tool, weight in sorted(by_tool(days).items()) if tool in limits and weight}


# --- Previsione --------------------------------------------------------------------------


def monthly_weight(days: list, today: date | None = None) -> float | None:
    """Quanto pesa un mese del tuo uso abituale, dagli ultimi tre mesi. Serve almeno una settimana."""
    today = today or date.today()
    recent = [item for item in days if item.tokens and today - timedelta(days=HISTORY_DAYS) < item.day <= today]
    if not recent:
        return None
    span = (today - min(item.day for item in recent)).days + 1
    if span < MIN_HISTORY:
        return None
    return sum(by_tool(recent).values()) / span * 365 / 12


def forecast(days: list, limits: dict, hours: float, project: str = "", today: date | None = None) -> dict | None:
    """Token e parte dell'abbonamento per un numero di ore di lavoro, da quanto hai consumato finora.

    Una commessa già avviata si prevede con il suo ritmo, le altre con quello di tutte.
    """
    grouped = defaultdict(list)
    for item in days:
        if item.tokens:
            grouped[item.project].append(item)
    paces = {}
    for name, owned in grouped.items():
        worked = sum(item.ms for item in owned) / hr.HOUR
        if worked >= MIN_HOURS:
            paces[name] = worked
    own = project if paces.get(project, 0.0) >= OWN_HOURS else ""
    names = [own] if own else list(paces)
    basis = [item for name in names for item in grouped[name]]
    if not basis:
        return None
    worked = sum(paces[name] for name in names)
    spent = [amount / worked * hours for amount in _sum(group for item in basis for group in item.tokens.values())]
    by_job = sorted(totals(grouped[name])["token"] / paces[name] * hours for name in names)
    # Con tante commesse la più leggera e la più pesante sono casi a parte.
    by_job = by_job[1:-1] if len(by_job) >= 5 else by_job
    by_job = [min(by_job[0], sum(spent)), max(by_job[-1], sum(spent))] if len(by_job) > 1 else []
    month = monthly_weight(days, today)
    return {
        "ore": hours,
        "token": round(sum(spent)),
        "token_scritti": round(spent[2]),
        "token_minimo": round(by_job[0]) if by_job else None,
        "token_massimo": round(by_job[1]) if by_job else None,
        "commesse": len(names),
        "progetto": own,
        "quota_mese": weigh(spent) / month if month else None,
        "limiti": {tool: share / worked * hours for tool, share in limits_taken(basis, limits).items()},
    }
