"""Dal registro alle ore: attribuzione alle commesse, sovrapposizioni, giornate.

Regole, in breve:
- conta la presenza della persona, non il tempo in cui l'IA lavora da sola;
- le pause più lunghe di `pausa_max_min` non contano;
- due attività in parallelo si dividono il tempo: un'ora resta un'ora.

Le ore del computer si contano a parte: lì vale anche il tempo in cui l'IA lavora da sola.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from .adapters.base import MINUTE
from .attribution import GENERIC, attribute

HOUR = 60 * MINUTE

WORK = "lavoro"
REVISION = "revisione"
EXTRA = "extra"
FIX = "correzione"
NOT_BILLABLE = "non fatturabile"
KINDS = (WORK, REVISION, EXTRA, FIX, NOT_BILLABLE)


@dataclass
class Day:
    """Una giornata su una commessa, per un tipo di attività."""

    day: date
    project: str
    kind: str
    revision: int = 0
    ms: float = 0.0
    manual_ms: float = 0.0
    machine_ms: float = 0.0
    pc_ms: float = 0.0
    prompts: int = 0
    sessions: set = field(default_factory=set)
    notes: list = field(default_factory=list)
    # Tempo e richieste per attività: {nome: [ms, richieste]}
    activities: dict = field(default_factory=dict)
    # Token per strumento e attività: {(strumento, attività): [nuovi, riletti, scritti]}
    tokens: dict = field(default_factory=dict)
    tools: set = field(default_factory=set)
    # Vuota per il proprio lavoro, il nome per quello di un collega.
    person: str = ""
    # Nomi di attività scelti dal collega: si possono mostrare al cliente.
    chosen: set = field(default_factory=set)

    def add_activity(self, name: str, ms: float = 0.0, prompts: int = 0) -> None:
        record = self.activities.setdefault(name, [0.0, 0])
        record[0] += ms
        record[1] += prompts

    def add_tokens(self, tool: str, name: str, spent: list) -> None:
        record = self.tokens.setdefault((tool, name), [0, 0, 0])
        for index, amount in enumerate(spent):
            record[index] += amount

    @property
    def total_ms(self) -> float:
        return self.ms + self.manual_ms


# --- Intervalli di presenza -------------------------------------------------


def attention_intervals(turns: list, config: dict) -> list:
    """Intervalli [inizio, fine, inizio_turno] in cui la persona era al lavoro."""
    pause = config["pausa_max_min"] * MINUTE
    watch = config["presidio_max_min"] * MINUTE
    margin = config["margine_min"] * MINUTE
    intervals = []
    previous_end = None
    for index, (start, end, _active, _tokens, human, *_hints) in enumerate(turns):
        following = turns[index + 1] if index + 1 < len(turns) else None
        if human:
            if previous_end is None or start - previous_end > pause:
                intervals.append([start - margin, start, start])
            intervals.append([start, min(end, start + watch), start])
        next_is_human = bool(following and following[4])
        if next_is_human and following[0] - end <= pause:
            intervals.append([end, following[0], start])
        elif human and end - start <= watch:
            intervals.append([end, end + margin, start])
        previous_end = end
    return [item for item in intervals if item[1] > item[0]]


def _union(intervals: list) -> list:
    merged = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return merged


def local_day(moment: float) -> date:
    return datetime.fromtimestamp(moment / 1000).date()


def day_bounds(day: date) -> tuple:
    """Primo istante del giorno e primo del giorno dopo, in millisecondi."""
    following = day + timedelta(days=1)
    start = datetime(day.year, day.month, day.day).timestamp() * 1000
    end = datetime(following.year, following.month, following.day).timestamp() * 1000
    return int(start), int(end)


def _next_midnight(moment: float) -> float:
    tomorrow = local_day(moment) + timedelta(days=1)
    midnight = datetime(tomorrow.year, tomorrow.month, tomorrow.day)
    return midnight.timestamp() * 1000


def _share(intervals_by_key: dict) -> dict:
    """Divide in parti uguali il tempo in cui più voci sono attive insieme."""
    points = []
    for key, intervals in intervals_by_key.items():
        for start, end in _union(intervals):
            points.append((start, 1, key))
            points.append((end, 0, key))
    points.sort(key=lambda item: (item[0], item[1]))
    active = set()
    result = defaultdict(float)
    previous = None
    for moment, opening, key in points:
        if previous is not None and active and moment > previous:
            cursor = previous
            while cursor < moment:
                stop = min(moment, _next_midnight(cursor))
                day = local_day(cursor)
                for owner in active:
                    result[(day, owner)] += (stop - cursor) / len(active)
                cursor = stop
        if opening:
            active.add(key)
        else:
            active.discard(key)
        previous = moment
    return result


# --- Revisioni --------------------------------------------------------------


def revision_at(entries: dict, project: str, moment: float) -> int:
    """Numero del giro di revisione aperto in quel momento, 0 se nessuno."""
    for revision in entries["revisioni"]:
        if revision["progetto"] != project or moment < revision["dal"]:
            continue
        if revision.get("al") is None or moment < revision["al"]:
            return revision["numero"]
    return 0


def _classify(entries: dict, session_id: str, project: str, moment: float) -> tuple:
    chosen = (entries["sessioni"].get(session_id) or {}).get("tipo")
    number = revision_at(entries, project, moment)
    if chosen == REVISION:
        return REVISION, number
    if chosen:
        return chosen, 0
    if number:
        return REVISION, number
    return WORK, 0


# --- Giornate ---------------------------------------------------------------


def build_days(store: dict, entries: dict, config: dict) -> list:
    """Tutte le giornate, già divise per commessa e tipo di attività."""
    days = {}
    intervals = defaultdict(list)
    computer = defaultdict(list)
    watch = config["presidio_max_min"] * MINUTE
    seen = set()

    def get(day: date, key: tuple, person: str = "") -> Day:
        identity = (day, *key, person)
        if identity not in days:
            days[identity] = Day(day, key[0], key[1], key[2], person=person)
        return days[identity]

    ordered = sorted(store["sessioni"].items(), key=lambda item: len(item[1]["turni"]), reverse=True)
    for session_id, session in ordered:
        # Riprendere o duplicare una conversazione ricopia i turni: contano una volta sola.
        turns = []
        owners = {}
        for turn, (project, activity, _origin) in zip(session["turni"], attribute(session_id, session, config, entries)):
            identity = (session["strumento"], turn[0])
            if identity in seen:
                continue
            seen.add(identity)
            turns.append(turn)
            owners[turn[0]] = (project, *_classify(entries, session_id, project, turn[0]), activity)
        if not turns:
            continue
        for start, end, turn_start in attention_intervals(turns, config):
            intervals[owners[turn_start]].append([start, end])
            computer[owners[turn_start][:3]].append([start, end])
        for start, _end, active, spent, human, *_hints in turns:
            *key, activity = owners[start]
            if active > 0:
                computer[tuple(key)].append([start, start + active])
            record = get(local_day(start), tuple(key))
            record.sessions.add(session_id)
            record.tools.add(session["strumento"])
            record.prompts += 1 if human else 0
            record.machine_ms += max(0, active - watch) if human else active
            record.add_activity(activity, prompts=1 if human else 0)
            # I registri raccolti prima della versione 0.8 avevano solo i token scritti: un numero, che non basta.
            if isinstance(spent, list):
                record.add_tokens(session["strumento"], activity, spent)

    for (day, (*key, activity)), amount in _share(intervals).items():
        record = get(day, tuple(key))
        record.ms += amount
        record.add_activity(activity, ms=amount)

    # Un computer solo: se due attività lo usano insieme, un'ora resta un'ora anche per lui.
    for (day, key), amount in _share(computer).items():
        get(day, key).pc_ms += amount

    for entry in entries["ore"]:
        day = date.fromisoformat(entry["data"])
        record = get(day, (entry["progetto"], entry["tipo"], entry.get("revisione") or 0), entry.get("persona") or "")
        record.manual_ms += entry["ore"] * HOUR
        if entry.get("pc"):
            record.pc_ms += entry["ore"] * HOUR
        record.add_activity(entry.get("attivita") or entry.get("nota") or GENERIC, ms=entry["ore"] * HOUR)
        if entry.get("nota"):
            record.notes.append(entry["nota"])

    return sorted(days.values(), key=lambda item: (item.day, item.project.lower(), item.kind, item.revision, item.person))


def session_hours(session: dict, config: dict) -> float:
    """Ore di presenza di una sessione presa da sola, prima di dividere le sovrapposizioni."""
    merged = _union([[start, end] for start, end, _turn in attention_intervals(session["turni"], config)])
    return sum(end - start for start, end in merged) / HOUR


def activity_totals(days: list, project: str, start: date | None = None, end: date | None = None) -> list:
    """Quanto su ciascuna attività, dalla più lunga: nome, ore, richieste, primo e ultimo giorno."""
    totals = {}
    for item in in_period(days, start, end):
        if item.project != project:
            continue
        for name, (amount, prompts) in item.activities.items():
            record = totals.setdefault(name, {"nome": name, "ore": 0.0, "richieste": 0, "dal": item.day, "al": item.day})
            record["ore"] += amount / HOUR
            record["richieste"] += prompts
            record["dal"] = min(record["dal"], item.day)
            record["al"] = max(record["al"], item.day)
    useful = [record for record in totals.values() if record["richieste"] or record["ore"] > 0.005]
    return sorted(useful, key=lambda record: (-record["ore"], record["nome"].lower()))


def in_period(days: list, start: date | None, end: date | None) -> list:
    selected = []
    for item in days:
        if start and item.day < start:
            continue
        if end and item.day > end:
            continue
        selected.append(item)
    return selected


def round_hours(ms: float, config: dict) -> float:
    """Ore fatturabili di una giornata, arrotondate al passo scelto."""
    hours = ms / HOUR
    step = config["arrotonda_min"] / 60
    if step <= 0:
        return round(hours, 2)
    return round(int(hours / step + 0.5) * step, 2)


def is_billable(item: Day, settings: dict) -> bool:
    if settings["interno"]:
        return False
    if item.person and settings.get("preventivo_di"):
        # Il preventivo lo tiene un collega: le ore degli altri le fattura lui.
        return False
    return item.kind in (WORK, REVISION, EXTRA)
