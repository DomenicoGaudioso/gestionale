"""Tutto ciò che succede da solo: raccolta, analisi, saluto del mattino, lavoro periodico."""

from __future__ import annotations

import json
import os
import plistlib
import shutil
import subprocess
import sys
import time
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from . import analysis, report, storage
from . import hours as hr
from .i18n import plural, show_day, t
from .names import show
from .storage import GestionaleError

PROGRAM = Path(__file__).resolve().parent.parent / "gestionale.py"
TASK = "Gestionale commesse"
LABEL = "it.gestionale.raccolta"
MARK = "# gestionale"

# Fra una risposta e l'altra basta aggiornare ogni tanto.
QUIET_SECONDS = 120
# La stessa chiamata può arrivare due volte, da `python` e da `python3`.
REPEAT_SECONDS = 8


def disabled() -> bool:
    """Dentro l'analisi stessa, o in una sessione cloud, non c'è nulla da raccogliere."""
    return bool(os.environ.get(analysis.GUARD)) or os.environ.get("CLAUDE_CODE_REMOTE") == "true"


def spawn(arguments: list) -> None:
    """Avvia il lavoro in sottofondo e torna subito: la sessione non deve aspettare."""
    options = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "close_fds": True}
    if os.name == "nt":
        # Staccato dalla console, in un gruppo suo e senza finestra.
        options["creationflags"] = 0x00000008 | 0x00000200 | 0x08000000
    else:
        options["start_new_session"] = True
    subprocess.Popen([sys.executable, str(PROGRAM), *arguments], cwd=str(Path.home()), **options)


def on_event(payload: dict, make_greeting) -> str:
    """Risposta a un evento dello strumento. Restituisce il JSON da stampare, o niente."""
    event = str(payload.get("hook_event_name") or "SessionStart")
    session = str(payload.get("session_id") or "")
    now = time.time()
    state = storage.read_state("eventi")
    recent = now - state.get("quando", 0) < REPEAT_SECONDS
    # Il secondo interprete trova l'ingresso già letto dal primo: non sa di quale evento si tratta.
    if recent and (not payload or state.get("evento") == [event, session]):
        return ""
    boundary = event != "Stop"
    launch = boundary or now - state.get("lancio", 0) >= QUIET_SECONDS
    state.update({"evento": [event, session], "quando": now})
    if launch:
        state["lancio"] = now
    storage.write_state("eventi", state)
    message = ""
    if event == "SessionStart":
        try:
            message = greeting_if_due(make_greeting)
        except Exception:  # un saluto mancato non deve mai disturbare l'avvio
            message = ""
    if launch:
        spawn(["lavora"])
    return json.dumps({"systemMessage": message}, ensure_ascii=False) if message else ""


# --- Saluto -------------------------------------------------------------------


def welcome() -> str:
    return t(
        "Gestionale is on: it is reading the sessions already on this computer and from now on it follows your jobs by itself. "
        "Ask \"open the dashboard\" to see them. To understand the activities it uses a fast model from your subscription, "
        "at most every three hours: to do without, ask \"turn off the automatic analysis\"."
    )


def greeting_if_due(make_greeting) -> str:
    """Una volta al giorno. La prima volta in assoluto spiega cosa succede."""
    state = storage.read_state("saluto")
    today = date.today().isoformat()
    if not state.get("benvenuto"):
        storage.write_state("saluto", {"benvenuto": today, "giorno": today})
        return welcome()
    if state.get("giorno") == today:
        return ""
    storage.write_state("saluto", {**state, "giorno": today})
    return make_greeting()


def greeting(days: list, entries: dict, config: dict, alerts: list, today: date | None = None) -> str:
    """Due righe: cosa è stato fatto l'ultimo giorno di lavoro e cosa richiede attenzione."""
    if not config["saluto"]:
        return ""
    today = today or date.today()
    worked = [item.day for item in days if item.day < today and item.total_ms > 0]
    lines = []
    if worked:
        last = max(worked)
        totals = defaultdict(lambda: [0.0, defaultdict(float)])
        for item in days:
            if item.day != last:
                continue
            totals[item.project][0] += item.total_ms / hr.HOUR
            for name, (amount, _prompts) in item.activities.items():
                totals[item.project][1][name] += amount
        when = t("Yesterday") if last == today - timedelta(days=1) else t("On {day}", day=show_day(last))
        parts = []
        for name, (amount, activities) in sorted(totals.items(), key=lambda entry: -entry[1][0])[:4]:
            name = show(name)
            top = [show(activity) for activity, _ms in sorted(activities.items(), key=lambda entry: -entry[1])[:2]]
            parts.append(f"{name} {report.number(amount, 1)} h ({', '.join(top)})" if top else f"{name} {report.number(amount, 1)} h")
        lines.append(f"{when}: {'; '.join(parts)}.")
    if alerts:
        lines.append(t("To check: {list}.", list="; ".join(alerts[:3])))
    waiting = len(analysis.open_proposals(entries, config))
    if waiting:
        what = plural("1 proposal to confirm", "{n} proposals to confirm", waiting)
        lines.append(t("{what}: ask \"what do I have to confirm?\".", what=what))
    return " ".join(["Gestionale.", *lines]) if lines else ""


# --- Lavoro periodico -----------------------------------------------------------


def installed_program() -> Path:
    return storage.data_dir() / "programma" / "gestionale.py"


def install_program() -> Path:
    """Copia il programma fra i dati: la cartella del plugin cambia a ogni aggiornamento."""
    target = installed_program().parent
    source = PROGRAM.parent
    if source == target:
        return installed_program()
    temporary = target.with_name(f"programma.{os.getpid()}.tmp")
    shutil.rmtree(temporary, ignore_errors=True)
    shutil.copytree(source, temporary, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.rmtree(target, ignore_errors=True)
    os.replace(temporary, target)
    return installed_program()


def refresh_program() -> None:
    """Se il lavoro periodico è attivo, tiene aggiornata la sua copia."""
    if installed_program().exists() and PROGRAM != installed_program():
        mine = (PROGRAM.parent / "core" / "__init__.py").read_text(encoding="utf-8")
        theirs = (installed_program().parent / "core" / "__init__.py").read_text(encoding="utf-8")
        if mine != theirs:
            install_program()


def _interpreter() -> str:
    executable = Path(sys.executable)
    silent = executable.with_name("pythonw.exe")
    return str(silent if os.name == "nt" and silent.exists() else executable)


def _run(command: list, text: str | None = None) -> subprocess.CompletedProcess:
    try:
        return subprocess.run(command, input=text, capture_output=True, text=True, timeout=60, check=False)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise GestionaleError(t("Cannot use {command}: {error}", command=command[0], error=error)) from error


def _launch_agent() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def schedule(hours: int) -> str:
    """Raccolta periodica a cura del sistema: funziona con qualunque strumento."""
    program = install_program()
    command = [_interpreter(), str(program), "lavora"]
    if os.name == "nt":
        line = " ".join(f'"{part}"' if " " in part else part for part in command)
        result = _run(["schtasks", "/create", "/f", "/tn", TASK, "/sc", "hourly", "/mo", str(hours), "/tr", line])
    elif sys.platform == "darwin":
        path = _launch_agent()
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as handle:
            plistlib.dump(
                {"Label": LABEL, "ProgramArguments": command, "StartInterval": hours * 3600, "RunAtLoad": True}, handle
            )
        _run(["launchctl", "unload", str(path)])
        result = _run(["launchctl", "load", str(path)])
    else:
        current = _run(["crontab", "-l"]).stdout
        kept = [line for line in current.splitlines() if not line.endswith(MARK)]
        quoted = " ".join(f"'{part}'" for part in command)
        kept.append(f"0 */{hours} * * * {quoted} {MARK}")
        result = _run(["crontab", "-"], "\n".join(kept) + "\n")
    if result.returncode != 0:
        raise GestionaleError(t("The system did not accept the periodic job: {detail}", detail=(result.stderr or result.stdout).strip()[:300]))
    return plural("every hour", "every {n} hours", hours)


def unschedule() -> None:
    if os.name == "nt":
        result = _run(["schtasks", "/delete", "/f", "/tn", TASK])
    elif sys.platform == "darwin":
        result = _run(["launchctl", "unload", str(_launch_agent())])
        _launch_agent().unlink(missing_ok=True)
    else:
        current = _run(["crontab", "-l"]).stdout
        kept = [line for line in current.splitlines() if not line.endswith(MARK)]
        result = _run(["crontab", "-"], "\n".join(kept) + ("\n" if kept else ""))
    shutil.rmtree(installed_program().parent, ignore_errors=True)
    if result.returncode != 0:
        raise GestionaleError(t("The periodic job was not active or cannot be removed: {detail}", detail=result.stderr.strip()[:300]))


def is_scheduled() -> bool:
    return installed_program().exists()
