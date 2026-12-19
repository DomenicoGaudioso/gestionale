"""Una commessa, più persone: ognuna con il suo strumento IA e il suo registro.

Il registro di ognuno resta sul suo computer. Per le commesse condivise il programma scrive, in una cartella
che le persone hanno già in comune, un file a testa con i totali di ogni giornata. Chi legge li somma ai propri.

Le ore si contano con le stesse regole qualunque sia l'IA, quindi si possono confrontare. I token no:
quelli di un fornitore non valgono come quelli di un altro, e non entrano mai nella divisione del lavoro.

Nel file non ci sono mai i testi delle richieste, i nomi dei file, il cliente, le tariffe o gli importi.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import time
import unicodedata
import uuid
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from . import analysis, pricing, product, storage
from . import hours as hr
from .attribution import GENERIC, UNASSIGNED, follow_alias, presentable
from .i18n import t
from .storage import GestionaleError, project_settings

PROGRAM = "gestionale"
FORMAT = 1
SUFFIX = ".gestionale.json"
RULES = ("pausa_max_min", "presidio_max_min", "margine_min")
SHARED = ("ore_previste", "scadenza")

MAX_BYTES = 5_000_000
MAX_DAYS = 5_000
# Una cartella di rete spenta fa aspettare: per un po' non si riprova.
RETRY_SECONDS = 600


# --- Nomi ---------------------------------------------------------------------------


def computer_id() -> str:
    """Distingue i computer, non le persone: la stessa persona può usarne due."""
    known = storage.read_state("computer").get("id")
    if not known:
        known = uuid.uuid4().hex[:8]
        storage.write_state("computer", {"id": known})
    return known


def _plain(name: str) -> str:
    """Nome confrontabile: «Ponte Rossi», «ponte-rossi» e «PONTE_ROSSI» sono la stessa commessa."""
    text = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode() or str(name)
    return re.sub(r"[\W_]+", "", text).lower()


def _slug(name: str) -> str:
    return re.sub(r"[^\w]+", "-", name).strip("-")[:60] or "commessa"


def common_name(project: str, settings: dict) -> str:
    """Il nome con cui la commessa è nota a tutti: quello scelto, o il suo."""
    shared = settings.get("condivisa")
    return shared if isinstance(shared, str) and shared else project


def same_person(one: str, other: str) -> bool:
    return " ".join(one.split()).casefold() == " ".join(other.split()).casefold()


# --- Scrivere il proprio contributo ---------------------------------------------------


def contribution(project: str, days: list, entries: dict, config: dict) -> dict:
    """Il proprio lavoro su una commessa, giornata per giornata, senza nulla di riservato."""
    settings = project_settings(config, project)
    chosen = presentable(project, entries)
    rows = []
    for item in days:
        if item.project != project or item.person or item.total_ms < 1000 and not item.tokens:
            continue
        activities = []
        for name, (amount, prompts) in item.activities.items():
            spent = {tool: group for (tool, activity), group in item.tokens.items() if activity == name}
            # Le ore aggiunte a mano senza attività hanno per nome la nota, che è tua e non si condivide.
            private = name in item.notes and name not in chosen
            activities.append(
                {"nome": GENERIC if private else name, "ore": round(amount / hr.HOUR, 4), "richieste": prompts, "scelto": name in chosen, "token": spent}
            )
        rows.append(
            {
                "data": item.day.isoformat(),
                "tipo": item.kind,
                "revisione": item.revision,
                "ore": round(item.total_ms / hr.HOUR, 4),
                "ore_ia_sola": round(item.machine_ms / hr.HOUR, 4),
                "richieste": item.prompts,
                "strumenti": sorted(item.tools),
                "attivita": activities,
            }
        )
    delivered = [
        {"nome": item["nome"], "data": item["data_consegna"]}
        for item in product.load(entries, project)["consegne"]
        if item["stato"] == product.DONE
    ]
    return {
        "programma": PROGRAM,
        "formato": FORMAT,
        "persona": config["persona"],
        "computer": computer_id(),
        "commessa": common_name(project, settings),
        # Solo il giorno: dice fino a quando i dati sono buoni, senza riscrivere il file a ogni giro.
        "aggiornato": date.today().isoformat(),
        "regole": {key: config[key] for key in RULES},
        "preventivo": _holds_quote(project, settings, entries),
        **{key: settings[key] for key in SHARED if settings[key]},
        "giornate": rows,
        "consegnate": delivered,
    }


def _holds_quote(project: str, settings: dict, entries: dict) -> bool:
    """Il preventivo è uno: lo tiene chi ne ha scritto il prezzo, le ore o il valore delle consegne."""
    if settings["capofila"] is not None:
        return settings["capofila"]
    if settings["prezzo"] is not None or settings["ore_previste"]:
        return True
    return product.valuation(product.load(entries, project), settings["tariffa"])["totale"] is not None


def _write(path: Path, content: dict) -> None:
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(content, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, path)


def file_name(content: dict) -> str:
    return f"{_slug(content['persona'])}-{content['computer']}{SUFFIX}"


def export(project: str, days: list, entries: dict, config: dict, target: Path) -> Path:
    """Il proprio contributo in un file da mandare a chi non ha la cartella comune."""
    if not config["persona"]:
        raise GestionaleError(t("First say who you are, as the others should see you: {command}.", command=_command('imposta persona "NOME"')))
    content = contribution(project, days, entries, config)
    if target.is_dir():
        target = target / f"{_slug(content['commessa'])}-{file_name(content)}"
    _write(target, content)
    return target


def _command(text: str) -> str:
    from .names import command

    return command(text)


def reachable(folder: str, insist: bool = False) -> bool:
    state = storage.read_state("cartella_comune")
    if not insist and time.time() - state.get(folder, 0) < RETRY_SECONDS:
        return False
    with contextlib.suppress(OSError):
        if Path(folder).is_dir():
            if folder in state:
                state.pop(folder)
                storage.write_state("cartella_comune", state)
            return True
    storage.write_state("cartella_comune", {**state, folder: time.time()})
    return False


def publish(days: list, entries: dict, config: dict) -> None:
    """Aggiorna il proprio file nelle commesse condivise, e lo toglie da quelle che non lo sono più."""
    known = storage.read_state("condivise")
    written = {}
    for project in config["progetti"]:
        settings = project_settings(config, project)
        folder = settings["cartella_comune"]
        if not settings["condivisa"] or not folder or not config["persona"]:
            continue
        content = contribution(project, days, entries, config)
        path = Path(folder) / _slug(content["commessa"]).lower() / file_name(content)
        text = json.dumps(content, ensure_ascii=False, sort_keys=True)
        written[str(path)] = text
        if not reachable(folder):
            written[str(path)] = known.get(str(path), "")
            continue
        with contextlib.suppress(OSError):
            if known.get(str(path)) != text or not path.exists():
                path.parent.mkdir(exist_ok=True)
                _write(path, content)
    for path in set(known) - set(written):
        with contextlib.suppress(OSError):
            Path(path).unlink()
            Path(path).parent.rmdir()  # solo se è rimasta vuota
    if written != known:
        storage.write_state("condivise", written)


# --- Leggere quello degli altri --------------------------------------------------------


def _text(value, limit: int) -> str:
    return " ".join(str(value).split())[:limit] if isinstance(value, (str, int, float)) else ""


def _amount(value, top: float) -> float:
    good = isinstance(value, (int, float)) and not isinstance(value, bool) and 0 <= value <= top
    return float(value) if good else 0.0


def _day(value) -> str:
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        return ""


def _listed(value, limit: int) -> list:
    return [item for item in value[:limit] if isinstance(item, dict)] if isinstance(value, list) else []


def clean(raw) -> dict | None:
    """Il file arriva da un altro computer: si tiene solo ciò che ha la forma giusta."""
    if not isinstance(raw, dict) or raw.get("programma") != PROGRAM or raw.get("formato") != FORMAT:
        return None
    result = {key: _text(raw.get(key), limit) for key, limit in (("persona", 40), ("computer", 16), ("commessa", 80))}
    result["aggiornato"] = _day(raw.get("aggiornato"))
    if not all(result.values()):
        return None
    result.update(programma=PROGRAM, formato=FORMAT)
    rules = raw.get("regole") if isinstance(raw.get("regole"), dict) else {}
    result["regole"] = {key: _amount(rules.get(key), 1440) for key in RULES if key in rules}
    result["ore_previste"] = _amount(raw.get("ore_previste"), 100_000)
    result["scadenza"] = _day(raw.get("scadenza"))
    result["preventivo"] = raw.get("preventivo") is True
    result["giornate"] = []
    for row in _listed(raw.get("giornate"), MAX_DAYS):
        day = _day(row.get("data"))
        if not day or row.get("tipo") not in hr.KINDS:
            continue
        activities = []
        for item in _listed(row.get("attivita"), 60):
            tokens = item.get("token") if isinstance(item.get("token"), dict) else {}
            spent = {}
            for tool, group in list(tokens.items())[:10]:
                if isinstance(group, list) and len(group) == 3:
                    spent[_text(tool, 40)] = [int(_amount(amount, 1e12)) for amount in group]
            activities.append(
                {
                    "nome": _text(item.get("nome"), 60) or GENERIC,
                    "ore": _amount(item.get("ore"), 24),
                    "richieste": int(_amount(item.get("richieste"), 10_000)),
                    "scelto": item.get("scelto") is True,
                    "token": spent,
                }
            )
        tools = row.get("strumenti") if isinstance(row.get("strumenti"), list) else []
        result["giornate"].append(
            {
                "data": day,
                "tipo": row["tipo"],
                "revisione": int(_amount(row.get("revisione"), 1000)),
                "ore": _amount(row.get("ore"), 24),
                "ore_ia_sola": _amount(row.get("ore_ia_sola"), 24),
                "richieste": int(_amount(row.get("richieste"), 10_000)),
                "strumenti": [name for name in (_text(tool, 40) for tool in tools[:10]) if name],
                "attivita": activities,
            }
        )
    result["consegnate"] = [
        {"nome": _text(item.get("nome"), 120), "data": _day(item.get("data"))} for item in _listed(raw.get("consegnate"), 300)
    ]
    return result


def read_file(path: Path) -> dict | None:
    """Il contributo scritto in un file, o None se non è uno dei nostri o non è ancora arrivato intero."""
    try:
        if path.stat().st_size > MAX_BYTES:
            return None
        return clean(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def _received_path() -> Path:
    return storage.data_dir() / "gruppo.json"


def _received() -> dict:
    """Ultima copia di ciò che è arrivato: vale anche quando la cartella comune non si raggiunge."""
    try:
        return json.loads(_received_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _save_received(records: dict) -> None:
    path = _received_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    _write(path, records)


def accept(content: dict) -> None:
    """Un contributo arrivato come file, per esempio per posta: sostituisce il precedente della stessa persona."""
    if content["computer"] == computer_id():
        raise GestionaleError(t("This file was written by this computer: your hours are already here."))
    records = _received()
    records[f"file|{content['computer']}|{_plain(content['commessa'])}"] = {"origine": "", **content}
    _save_received(records)


def forget(project: str, person: str, config: dict, projects: list) -> bool:
    """Toglie ciò che una persona ha mandato come file. Quello della cartella comune lo toglie lei, dal suo computer."""
    records = _received()
    kept = {
        key: record
        for key, record in records.items()
        if record["origine"] or not same_person(record["persona"], person) or local_project(record["commessa"], config, projects) != project
    }
    if len(kept) < len(records):
        _save_received(kept)
    return len(kept) < len(records)


def gather(config: dict, insist: bool = False) -> None:
    """Rilegge le cartelle comuni. Di quelle che non si raggiungono resta l'ultima copia."""
    folders = {config["cartella_comune"], *(settings.get("cartella_comune") for settings in config["progetti"].values())}
    known = _received()
    records = {key: record for key, record in known.items() if not record["origine"]}
    for folder in sorted(filter(None, folders)):
        kept = {key: record for key, record in known.items() if record["origine"] == folder}
        if not reachable(folder, insist):
            records.update(kept)
            continue
        for path in sorted(Path(folder).glob(f"*/*{SUFFIX}"))[:500]:
            content = read_file(path)
            key = f"{folder}|{path.parent.name}/{path.name}"
            if content is None:
                # Illeggibile perché la copia è ancora a metà: vale quella di prima.
                if key in kept:
                    records[key] = kept[key]
            elif content["computer"] != computer_id():
                records[key] = {"origine": folder, **content}
    if records != known:
        _save_received(records)


def contributions() -> list:
    """Un contributo per computer e commessa: se ce ne sono due copie, la più recente."""
    latest = {}
    for record in _received().values():
        content = clean(record)
        if content is None or content["computer"] == computer_id():
            continue
        key = (content["computer"], _plain(content["commessa"]))
        if key not in latest or content["aggiornato"] >= latest[key]["aggiornato"]:
            latest[key] = content
    return list(latest.values())


def local_project(name: str, config: dict, others: list) -> str:
    """La commessa di questo registro che corrisponde a quella di un collega. Se non c'è, resta il suo nome."""
    wanted = _plain(name)
    for project, settings in config["progetti"].items():
        if _plain(common_name(project, settings)) == wanted:
            return project
    return next((project for project in others if _plain(project) == wanted), name)


def days_of(received: list, entries: dict, config: dict, projects: list) -> list:
    """Le giornate degli altri, pronte da sommare alle proprie."""
    days = []
    for content in received:
        base = local_project(content["commessa"], config, projects)
        for row in content["giornate"]:
            day = date.fromisoformat(row["data"])
            kind, revision = row["tipo"], row["revisione"]
            if kind in (hr.WORK, hr.REVISION):
                # I giri di revisione sono della commessa: valgono quelli aperti in questo registro.
                number = hr.revision_at(entries, base, hr.day_bounds(day)[1] - hr.MINUTE)
                kind, revision = (hr.REVISION, number) if number else (kind, revision)
            item = hr.Day(day, base, kind, revision, person=content["persona"])
            item.machine_ms = row["ore_ia_sola"] * hr.HOUR
            item.prompts = row["richieste"]
            item.tools = set(row["strumenti"])
            moved = defaultdict(float)
            for activity in row["attivita"]:
                project, name = follow_alias(entries, base, activity["nome"])
                if project != base:
                    moved[project, name] += activity["ore"] * hr.HOUR
                    continue
                item.add_activity(name, activity["ore"] * hr.HOUR, activity["richieste"])
                if activity["scelto"]:
                    item.chosen.add(name)
                for tool, spent in activity["token"].items():
                    item.add_tokens(tool, name, spent)
            item.ms = max(0.0, row["ore"] * hr.HOUR - sum(moved.values()))
            days.append(item)
            for (project, name), amount in moved.items():
                other = hr.Day(day, project, kind, person=content["persona"], ms=amount, tools=item.tools)
                other.add_activity(name, amount)
                days.append(other)
    return days


def borrow_plans(received: list, entries: dict, config: dict, projects: list) -> None:
    """Il preventivo è uno: ore previste e scadenza scritte da un collega valgono anche qui, se qui mancano.

    Se il preventivo lo tiene lui e non questo registro, qui si fatturano solo le proprie ore.
    """
    mine = {}
    for content in received:
        project = local_project(content["commessa"], config, projects)
        if project not in mine:
            mine[project] = _holds_quote(project, project_settings(config, project), entries)
        settings = config["progetti"].setdefault(project, {})
        if not mine[project] and (content["preventivo"] or settings.get("capofila") is False):
            if content["preventivo"] or not settings.get("preventivo_di"):
                settings["preventivo_di"] = content["persona"]
        for key in SHARED:
            if content[key] and not settings.get(key):
                settings[key] = content[key]


def propose(received: list, entries: dict, config: dict, projects: list) -> int:
    """Le consegne fatte dagli altri diventano proposte da confermare, mai decisioni già prese."""
    added = 0
    for content in received:
        project = local_project(content["commessa"], config, projects)
        delivered = {item["nome"].lower() for item in product.load(entries, project)["consegne"] if item["stato"] == product.DONE}
        for item in content["consegnate"]:
            if not item["nome"] or item["nome"].lower() in delivered:
                continue
            source = {"commessa": project, "testo": t("Reported by {person}", person=content["persona"]), "inizio": time.time() * 1000}
            added += analysis.store_proposal(entries, source, {"type": "delivered", "value": item["nome"], "date": item["data"]})
    return added


# --- Chi ha fatto cosa --------------------------------------------------------------------


def people(days: list, entries: dict, config: dict, project: str) -> list:
    """Lavoro di ognuno su una commessa, e la parte del compenso che gli corrisponde.

    Nel criterio a ore conta il valore delle ore. Negli altri il prezzo di ogni consegna va a chi ci ha lavorato,
    in proporzione alle ore su quell'attività; dove non si sa chi, secondo le ore di tutta la commessa.
    """
    # Chi ha fatto cosa vale per tutti, anche dove il preventivo lo tiene un altro.
    settings = {**project_settings(config, project), "preventivo_di": ""}
    held = project_settings(config, project).get("preventivo_di")
    owned = [item for item in days if item.project == project]
    monday = date.today() - timedelta(days=date.today().weekday())
    found = {}
    by_activity = defaultdict(lambda: defaultdict(float))
    for item in owned:
        name = item.person or config["persona"]
        if name and config["persona"] and same_person(name, config["persona"]):
            name = config["persona"]
        row = found.setdefault(
            name,
            {"persona": name, "io": name == config["persona"], "strumenti": set(), "ore": 0.0, "ore_settimana": 0.0, "ore_fatturabili": 0.0, "richieste": 0, "valore": 0.0, "a_parte": 0.0, "giorni": set()},
        )
        row["ore"] += item.total_ms / hr.HOUR
        row["ore_settimana"] += item.total_ms / hr.HOUR if item.day >= monday else 0.0
        row["richieste"] += item.prompts
        row["strumenti"] |= item.tools
        row["giorni"].add(item.day)
        if not hr.is_billable(item, settings):
            continue
        rounded = hr.round_hours(item.total_ms, config)
        value = rounded * pricing.rate_of(item, settings, config)
        row["ore_fatturabili"] += rounded
        if pricing.paid_apart(item, settings):
            row["a_parte"] += value
            continue
        row["valore"] += value
        for activity, (amount, _prompts) in item.activities.items():
            by_activity[activity.lower()][name] += amount
    if not found:
        return []
    weights = _weights(found, by_activity, entries, project, settings)
    whole = sum(weights.values())
    fee = 0.0 if held else _fee(days, entries, config, project, settings)
    rows = []
    for name, row in found.items():
        quota = weights[name] / whole if whole else 0.0
        mine = [item for item in owned if (item.person or config["persona"]) == name or row["io"] and same_person(item.person, name)]
        rows.append(
            {
                "persona": name,
                "io": row["io"],
                "strumenti": sorted(row["strumenti"]),
                "ore": row["ore"],
                "ore_settimana": row["ore_settimana"],
                "ore_fatturabili": row["ore_fatturabili"],
                "richieste": row["richieste"],
                "ultimo_giorno": max(row["giorni"]),
                "quota": quota,
                "importo": pricing.money(fee * quota) if fee else None,
                "attivita": hr.activity_totals(mine, project),
            }
        )
    rows.sort(key=lambda row: (-row["quota"], -row["ore"], row["persona"].lower()))
    if fee:
        rows[0]["importo"] = pricing.money(fee - sum(row["importo"] for row in rows[1:]))
    return rows


def _weights(found: dict, by_activity: dict, entries: dict, project: str, settings: dict) -> dict:
    def shares(values: dict) -> dict:
        whole = sum(values.values())
        return {name: value / whole for name, value in values.items()} if whole else {}

    general = shares({name: row["valore"] for name, row in found.items()}) or shares({name: row["ore"] for name, row in found.items()})
    if settings["criterio"] == pricing.BY_HOURS or settings["interno"]:
        values = {name: row["valore"] + row["a_parte"] for name, row in found.items()}
        return values if sum(values.values()) else {name: general.get(name, 0.0) for name in found}
    value = product.valuation(product.load(entries, project), settings["tariffa"])
    price = settings["prezzo"] if settings["prezzo"] is not None else value["totale"] or 0.0
    weights = {name: row["a_parte"] for name, row in found.items()}
    amounts = [amount or 0.0 for amount in product.spread(value["consegne"], price)] if value["consegne"] else []
    for item, amount in zip(value["consegne"], amounts):
        for name, share in (shares(by_activity.get(item["nome"].lower()) or {}) or general).items():
            weights[name] += amount * share
    for name, share in general.items():
        weights[name] += max(0.0, price - sum(amounts)) * share
    return weights if sum(weights.values()) else {name: general.get(name, 0.0) for name in found}


def _fee(days: list, entries: dict, config: dict, project: str, settings: dict) -> float:
    """Il compenso da dividere: quello incassato a lavoro concluso, altrimenti quello dovuto. Senza spese."""
    base = pricing.statement(days, entries, config, project, None, None)
    received = pricing.received_total(entries, project)
    if settings["stato"] == pricing.CLOSED and received:
        return max(0.0, pricing.money(received - base["totale_spese"]))
    return base["compenso"]


def different_rules(received: list, config: dict) -> list:
    """Chi conta le pause in un altro modo: le sue ore non sono confrontabili alla pari."""
    return sorted({content["persona"] for content in received if any(config[key] != value for key, value in content["regole"].items())})


def shared_jobs(config: dict) -> list:
    return [project for project in config["progetti"] if project != UNASSIGNED and config["progetti"][project].get("condivisa")]
