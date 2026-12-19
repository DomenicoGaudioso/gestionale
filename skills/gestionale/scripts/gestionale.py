#!/usr/bin/env python3
"""Il gestionale delle commesse che si compila da solo mentre lavori con l'IA.

Solo libreria standard, nessuna connessione di rete. L'analisi automatica, se è accesa,
fa rileggere le richieste allo strumento di IA che le ha ricevute.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import sys
import time
import webbrowser
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

# Niente file compilati accanto al programma: Gemini CLI disattiva le estensioni la cui cartella è cambiata.
sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from core import (  # noqa: E402
    __version__,
    adapters,
    analysis,
    automation,
    branding,
    dashboard,
    evidence,
    i18n,
    limits,
    pricing,
    product,
    report,
    storage,
    team,
    tokens,
)
from core import hours as hr  # noqa: E402
from core import names as terms  # noqa: E402
from core.adapters import _chat_export  # noqa: E402
from core.attribution import UNASSIGNED, attribute, project_of  # noqa: E402
from core.collect import collect, store_session  # noqa: E402
from core.i18n import t  # noqa: E402
from core.storage import GestionaleError  # noqa: E402

number = report.number


# --- Lettura degli argomenti ------------------------------------------------


def parse_day(text: str) -> date:
    value = i18n.parse_date(text)
    if value:
        return value
    raise argparse.ArgumentTypeError(t("invalid date: {text} (use 2026-12-18, today or yesterday)", text=text))


def parse_moment(text: str) -> datetime:
    try:
        return datetime.fromisoformat(text.strip().replace(" ", "T"))
    except ValueError:
        return datetime.combine(parse_day(text), datetime.min.time())


def parse_number(text: str) -> float:
    value = i18n.parse_number(text)
    if value is None:
        raise argparse.ArgumentTypeError(t("invalid number: {text}", text=text))
    return value


def parse_hours(text: str) -> float:
    """Accetta 1,5 - 1.5 - 1:30 - 1h30 - 45m."""
    value = text.strip().lower()
    match = re.fullmatch(r"(\d+)\s*[:h]\s*(\d{1,2})\s*m?", value)
    if match:
        result = int(match.group(1)) + int(match.group(2)) / 60
    elif re.fullmatch(r"\d+([.,]\d+)?\s*m(in)?", value):
        result = float(re.split(r"\s*m", value)[0].replace(",", ".")) / 60
    else:
        result = parse_number(value.rstrip("h "))
    if not 0 < result <= 24:
        raise argparse.ArgumentTypeError(t("hours out of range for one day: {text}", text=text))
    return result


def period_of(options) -> tuple:
    """Periodo chiesto: date esplicite, mese (2026-12) o scorciatoie."""
    start = getattr(options, "dal", None)
    end = getattr(options, "al", None)
    today = date.today()
    if getattr(options, "oggi", False):
        return today, today
    if getattr(options, "settimana", False):
        return today - timedelta(days=today.weekday()), today
    month = getattr(options, "mese", None)
    if month:
        if month == "corrente":
            first = today.replace(day=1)
        else:
            try:
                first = datetime.strptime(month, "%Y-%m").date()
            except ValueError as error:
                raise GestionaleError(t("Invalid month: {month} (use 2026-12)", month=month)) from error
        following = (first + timedelta(days=32)).replace(day=1)
        return first, following - timedelta(days=1)
    if start and end and end < start:
        raise GestionaleError(t("The end date comes before the start date."))
    return start, end


# --- Stampa -----------------------------------------------------------------


def print_table(headers: list, rows: list, right: tuple = ()) -> None:
    table = [headers, *[[str(cell) for cell in row] for row in rows]]
    widths = [max(len(line[index]) for line in table) for index in range(len(headers))]
    for position, line in enumerate(table):
        cells = []
        for index, cell in enumerate(line):
            cells.append(cell.rjust(widths[index]) if index in right else cell.ljust(widths[index]))
        print("  ".join(cells).rstrip())
        if position == 0:
            print("  ".join("-" * width for width in widths))


def print_json(content) -> None:
    def convert(value):
        if isinstance(value, date):
            return value.isoformat()
        if isinstance(value, set):
            return sorted(value)
        if isinstance(value, hr.Day):
            return {
                "data": value.day,
                **({"persona": value.person} if value.person else {}),
                "tipo": value.kind,
                "revisione": value.revision,
                "ore": round(value.total_ms / hr.HOUR, 4),
                "richieste": value.prompts,
                "ore_ia_autonoma": round(value.machine_ms / hr.HOUR, 4),
            }
        raise TypeError(type(value))

    plain = json.loads(json.dumps(content, ensure_ascii=False, default=convert))
    print(json.dumps(terms.outward(plain), ensure_ascii=False, indent=1))


# --- Dati -------------------------------------------------------------------


class Workspace:
    """Registro aggiornato, pronto da interrogare."""

    def __init__(self, refresh: bool = True):
        self.config = storage.load_config()
        self.outcome = None
        if refresh:
            with storage.locked():
                self.store = storage.load_sessions()
                self.outcome = collect(self.store)
                storage.save_sessions(self.store)
        else:
            self.store = storage.load_sessions()
        self.entries = storage.load_entries()
        self.days = hr.build_days(self.store, self.entries, self.config)
        # Il proprio lavoro, senza le ore dei colleghi: conta per computer, abbonamenti e saluto.
        self.own = [item for item in self.days if not item.person]
        if refresh:
            team.gather(self.config)
        self.received = team.contributions()
        # Ciò che si scrive per gli altri parte dalle proprie impostazioni, non da quelle prese da loro.
        self.mine = json.loads(json.dumps(self.config))
        if self.received:
            known = self.projects()
            team.borrow_plans(self.received, self.entries, self.config, known)
            self.days += team.days_of(self.received, self.entries, self.config, known)
            self.days.sort(key=lambda item: (item.day, item.project.lower(), item.kind, item.revision, item.person))

    def projects(self) -> list:
        names = set(self.config["progetti"])
        names |= {item.project for item in self.days}
        names |= {entry["progetto"] for entry in self.entries["spese"]}
        names |= set(self.entries["prodotti"])
        names.discard(UNASSIGNED)
        return sorted(names, key=str.lower)

    def resolve(self, text: str) -> str:
        """Nome esatto della commessa, anche se scritto in parte o con maiuscole diverse."""
        names = self.projects()
        for name in names:
            if name.lower() == text.lower():
                return name
        partial = [name for name in names if text.lower() in name.lower()]
        if len(partial) == 1:
            return partial[0]
        if partial:
            raise GestionaleError(t("\"{text}\" matches more than one job: {list}.", text=text, list=', '.join(partial)))
        known = ", ".join(names) or t("(none)")
        raise GestionaleError(t("I do not know the job \"{text}\". Existing jobs: {list}.", text=text, list=known))

    def propose_deliveries(self) -> None:
        """Le consegne segnalate dai colleghi aspettano una conferma, come le altre proposte."""
        if any(content["consegnate"] for content in self.received):
            draft = json.loads(json.dumps(self.entries))
            if team.propose(self.received, draft, self.config, self.projects()):
                change_entries(lambda entries: team.propose(self.received, entries, self.config, self.projects()))
                self.entries = storage.load_entries()

    def write_dashboard(self, target: Path | None = None) -> Path:
        team.publish(self.own, self.entries, self.mine)
        return dashboard.write(self.projects(), self.days, self.store, self.entries, self.config, target)


def refresh_dashboard() -> None:
    """Il cruscotto segue ogni modifica. Se non riesce, il comando resta valido."""
    try:
        Workspace(refresh=False).write_dashboard()
    except Exception as error:
        print(t("Dashboard not updated: {error}", error=error), file=sys.stderr)


def change_entries(action):
    """Esegue una modifica alle voci manuali sotto blocco e la salva."""
    with storage.locked():
        entries = storage.load_entries()
        result = action(entries)
        storage.save_entries(entries)
    return result


# --- Comandi ----------------------------------------------------------------


def command_aggiorna(options) -> None:
    if options.silenzioso:
        command_lavora(options)
        return
    workspace = Workspace()
    workspace.propose_deliveries()
    outcome = workspace.outcome
    print(t("Logs read: {count} new or changed.", count=outcome['letti']))
    for tool, count in outcome["strumenti"].items():
        print(t("  {tool}: {count} found", tool=tool, count=count))
    for error in outcome["errori"]:
        print(t("  Not read: {error}", error=error))


def command_lavora(_options) -> None:
    """Il giro completo in sottofondo: raccoglie, aggiorna il cruscotto, analizza. Non disturba mai."""
    if automation.disabled():
        return
    try:
        workspace = Workspace()
        limits.refresh(workspace.store, workspace.config, limits.IN_BACKGROUND)
        workspace.propose_deliveries()
        workspace.write_dashboard()
        if workspace.config["analisi"]:
            outcome = analysis.run(workspace.store, workspace.entries, workspace.config)
            if outcome["nomi"] or outcome["proposte"]:
                Workspace(refresh=False).write_dashboard()
        automation.refresh_program()
    except Exception as error:
        storage.write_state("ultimo_errore", {"quando": datetime.now().isoformat(timespec="seconds"), "errore": str(error)})


def command_automatico(_options) -> None:
    """Chiamato dagli strumenti all'apertura, alla chiusura e dopo ogni risposta."""
    if automation.disabled():
        return
    payload = {}
    if not sys.stdin.isatty():
        try:
            payload = json.loads(sys.stdin.read() or "{}")
        except (OSError, ValueError):
            payload = {}

    def make_greeting() -> str:
        workspace = Workspace(refresh=False)
        names = workspace.projects()
        alerts = dashboard.alerts_of(names, workspace.days, workspace.store, workspace.entries, workspace.config)
        return automation.greeting(workspace.own, workspace.entries, workspace.config, alerts)

    try:
        answer = automation.on_event(payload if isinstance(payload, dict) else {}, make_greeting)
    except Exception:
        answer = ""
    if answer:
        print(answer)


def command_attiva(options) -> None:
    if options.togli:
        automation.unschedule()
        print(t("Periodic job removed. The data stay."))
        return
    when = automation.schedule(options.ogni)
    print(t("On: collection and dashboard are updated {when}, with any tool.", when=when))


def command_stato(_options) -> None:
    config = storage.load_config()
    store = storage.load_sessions()
    last = store["ultima_raccolta"]
    print(f"Gestionale {__version__}")
    print(t("Data: {folder}", folder=storage.data_dir()))
    moment = i18n.show_moment(datetime.fromtimestamp(last / 1000)) if last else t("never")
    print(t("Latest collection: {when}", when=moment))
    tools = defaultdict(int)
    for session in store["sessioni"].values():
        tools[session["strumento"]] += 1
    print(t("Sessions in the register: ") + (", ".join(f"{name} {count}" for name, count in sorted(tools.items())) or t("(none)")))
    print(t("Tools read automatically: {tools}", tools=', '.join(adapter.NAME for adapter in adapters.load_all() if adapter.NAME != 'Eventi')))
    print()
    for key, value in config.items():
        if key != "progetti":
            print(f"  {terms.show_setting(key)} = {_show_setting(value)}")
    entries = storage.load_entries()
    waiting = analysis.pending(store, entries, config)
    print(t("\nDashboard: {path}", path=dashboard.output_path()))
    counts = {"n": analysis.size_of(waiting), "proposals": len(analysis.open_proposals(entries, config))}
    print(t("New things to understand: {n}. Proposals to confirm: {proposals}.", **counts))
    usage = analysis.spent()
    limit = number(config["token_al_mese"], 0) if config["token_al_mese"] else t("no limit")
    print(t("Automatic analysis this month: {tokens} tokens in {rounds} rounds (limit: {limit}).", tokens=number(usage["token"], 0), rounds=usage["giri"], limit=limit))
    programs = [name for name in ("claude", "codex", "gemini") if analysis.find_program(name)]
    print(t("Programs available for the analysis: {list}", list=", ".join(programs) or t("(none)")))
    print(t("Periodic job of the system: {state}", state=t("on") if automation.is_scheduled() else t("off")))
    problem = storage.read_state("ultimo_errore") or {}
    errors = storage.read_state("analisi").get("errori") or ([problem["errore"]] if problem else [])
    for error in errors:
        print(t("Latest problem: {error}", error=error))


def _show_setting(value) -> str:
    if isinstance(value, bool):
        return t("yes") if value else t("no")
    if isinstance(value, float):
        return i18n.quantity(value)
    if isinstance(value, dict):
        return ", ".join(f"{name} {i18n.quantity(amount)}" for name, amount in value.items()) or "—"
    return terms.show(str(value)) if value not in ("", None) else "—"


CHOICES = {
    "regime": ("nessuno", "semplice", "ordinario", "forfettario"),
    "criterio": pricing.CRITERIA,
    "analisi_con": ("", "claude", "codex", "gemini"),
}


def parse_bool(text: str) -> bool:
    value = i18n.parse_bool(text)
    if value is None:
        raise GestionaleError(t("Invalid value: {text} (use yes or no).", text=text))
    return value


def _shared_folder(text: str) -> str:
    """La cartella deve esserci già: crearla qui vorrebbe dire non averla in comune con nessuno."""
    if i18n.is_word("no", text):
        return ""
    folder = Path(text.strip()).expanduser()
    if not folder.is_dir():
        raise GestionaleError(t("The folder {path} cannot be found. It must be one you already share: OneDrive, Dropbox, Google Drive, a network drive.", path=text))
    return str(folder.resolve())


def command_imposta(options) -> None:
    key = terms.setting(options.chiave)
    if key == "progetti" or key not in storage.DEFAULT_CONFIG:
        valid = ", ".join(terms.show_setting(name) for name in storage.DEFAULT_CONFIG if name != "progetti")
        raise GestionaleError(t("Unknown setting: {key}. Available: {list}.", key=options.chiave, list=valid))
    default = storage.DEFAULT_CONFIG[key]
    if isinstance(default, bool):
        value = parse_bool(options.valore)
    elif isinstance(default, (int, float)):
        try:
            value = parse_number(options.valore.rstrip("%"))
        except argparse.ArgumentTypeError as error:
            raise GestionaleError(str(error)) from error
        if options.valore.endswith("%") or (key.startswith("aliquota_") and value > 1):
            value = value / 100
        if value < 0:
            raise GestionaleError(t("The value cannot be negative."))
    elif key == "logo":
        value = "" if i18n.is_word("no", options.valore) else branding.save_logo(options.valore, "generale")
    elif key == "colore":
        value = branding.parse_color(options.valore)
    elif key == "persona":
        value = " ".join(options.valore.split())[:40]
    elif key == "cartella_comune":
        value = _shared_folder(options.valore)
    else:
        value = options.valore.strip()
        if key in CHOICES:
            same = key == "analisi_con" and (value.lower() in ("stesso", "same") or i18n.is_word("no", value))
            value = "" if same else terms.canonical(value, filter(None, CHOICES[key]))
            if not value and not same:
                choices = ", ".join(terms.show(code) for code in CHOICES[key] if code)
                raise GestionaleError(t("{setting} can be: {list}.", setting=terms.show_setting(key), list=choices))
        elif key == "lingua":
            value = _language_code(value)
    with storage.locked():
        config = storage.load_config()
        config[key] = value
        storage.save_config(config)
    if key == "lingua":
        set_language(config)
    print(f"{terms.show_setting(key)} = {_show_setting(value)}")


STATES = ("in corso", "in attesa", "conclusa")


def _language_code(text: str) -> str:
    """Vuoto per tornare alla lingua del computer."""
    if not text or text.lower() == "auto":
        return ""
    code = i18n.supported(text)
    if not code:
        known = ", ".join(i18n.codes())
        message = t("The language \"{text}\" is not there yet. Available: {list}.", text=text, list=known)
        raise GestionaleError(message + " " + t("To add it: {command}.", command=terms.command(f"lingua {text} --modello FILE")))
    return code


def command_commessa(options) -> None:
    with storage.locked():
        config = storage.load_config()
        name = options.nome
        for known in config["progetti"]:
            if known.lower() == name.lower():
                name = known
        if options.elimina:
            if name not in config["progetti"]:
                raise GestionaleError(t("\"{name}\" has no settings to delete.", name=name))
            del config["progetti"][name]
            storage.save_config(config)
            print(t("Settings of {name} removed. The hours stay in the register.", name=name))
            return
        settings = config["progetti"].setdefault(name, {})
        if options.persona:
            if options.tariffa is None:
                raise GestionaleError(t("Also give the rate of {person}: {command}.", person=options.persona, command=terms.command('commessa NOME --persona "NOME" --tariffa N')))
            rates = settings.setdefault("tariffe", {})
            known = next((person for person in rates if team.same_person(person, options.persona)), " ".join(options.persona.split()))
            rates[known] = options.tariffa
        if options.cartella_comune is not None:
            settings["cartella_comune"] = _shared_folder(options.cartella_comune) or None
        if options.condivisa is not None:
            _share(settings, options.condivisa, config)
        if options.capofila is not None:
            settings["capofila"] = parse_bool(options.capofila)
        simple = {
            "cliente": options.cliente,
            "stato": options.stato,
            "scadenza": options.scadenza.isoformat() if options.scadenza else None,
            "criterio": options.criterio,
            "tariffa": None if options.persona else options.tariffa,
            "prezzo": options.prezzo,
            "ore_previste": options.ore_previste,
            "revisioni_incluse": options.revisioni_incluse,
            "studio": options.studio,
            "recapiti": options.recapiti,
            "lingua": _language_code(options.lingua) if options.lingua is not None else None,
        }
        for key, value in simple.items():
            if value is not None:
                settings[key] = value
        if options.senza_prezzo:
            settings["prezzo"] = None
        if options.logo is not None:
            settings["logo"] = "" if i18n.is_word("no", options.logo) else branding.save_logo(options.logo, f"commessa_{name}")
        if options.interna is not None:
            settings["interno"] = parse_bool(options.interna)
        if options.ritenuta is not None:
            settings["ritenuta"] = parse_bool(options.ritenuta)
        for folder in options.cartella or []:
            folders = settings.setdefault("cartelle", [])
            absolute = folder if re.match(r"^([A-Za-z]:|/|\\\\)", folder) else str(Path(folder).resolve())
            if absolute not in folders:
                folders.append(absolute)
        for word in options.parola or []:
            words = settings.setdefault("parole", [])
            if word not in words:
                words.append(word)
        complete = storage.project_settings(config, name)
        switched = options.prezzo is not None and complete["criterio"] == pricing.BY_HOURS
        if switched:
            settings["criterio"] = pricing.BY_PRODUCT
            complete["criterio"] = pricing.BY_PRODUCT
        storage.save_config(config)
    print(t("Job {name}", name=name))
    for key, value in complete.items():
        if isinstance(value, list):
            value = ", ".join(value) or "—"
        label = "interna" if terms.italian() and key == "interno" else terms.show_setting(key)
        print(f"  {label} = {_show_setting(value)}")
    if switched:
        print("\n" + t("With an agreed price the pricing basis becomes \"product\". To add the extra hours: {command}.", command=terms.command("commessa NOME --criterio entrambi") if terms.italian() else "`job NAME --basis both`"))


def _share(settings: dict, text: str, config: dict) -> None:
    """Condivide la commessa con i colleghi, con il suo nome o con quello che le danno loro."""
    answer = i18n.parse_bool(text)
    if answer is False:
        settings["condivisa"] = None
        return
    missing = []
    if not config["persona"]:
        missing.append(terms.command('imposta persona "NOME"'))
    if not (settings.get("cartella_comune") or config["cartella_comune"]):
        missing.append(terms.command("imposta cartella_comune PERCORSO"))
    if missing:
        raise GestionaleError(t("To share a job, first: {list}.", list=", ".join(missing)))
    settings["condivisa"] = True if answer else " ".join(text.split())[:80]


def command_lingua(options) -> None:
    """Sceglie la lingua, oppure ne aggiunge una tradotta dall'assistente."""
    folder = storage.data_dir() / "lingue"
    code = (options.codice or "").strip().lower()
    if not code:
        print(t("Language in use: {name}", name=i18n.name_of(i18n.current())))
        print(t("Available: {list}", list=", ".join(f"{code} ({i18n.name_of(code)})" for code in i18n.codes())))
        return
    if options.modello:
        target = Path(options.modello).expanduser()
        target.write_text(json.dumps(i18n.template(), ensure_ascii=False, indent=1), encoding="utf-8")
        print(t("Translate the values in {path}, leaving keys and words in curly brackets as they are.", path=target))
        print(t("Then: {command}", command=terms.command(f"lingua {code} --carica {target}")))
        return
    if options.carica:
        source = Path(options.carica).expanduser()
        try:
            texts, wrong = i18n.check(json.loads(source.read_text(encoding="utf-8-sig")))
        except (OSError, ValueError, AttributeError) as error:
            raise GestionaleError(t("Cannot read {source}: {error}", source=source, error=error)) from error
        if not re.fullmatch(r"[a-z]{2,3}(-[a-z0-9]{2,8})*", code):
            raise GestionaleError(t("\"{text}\" is not a language code: use for example {example}.", text=code, example="ja"))
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{code}.json").write_text(json.dumps(texts, ensure_ascii=False, indent=1), encoding="utf-8")
        i18n.add_folder(None)
        i18n.add_folder(folder)
        print(t("{n} texts loaded, {wrong} left in English.", n=len(texts) - 1, wrong=len(wrong)))
        for text in wrong[:10]:
            print(f"  {text}")
    options.chiave, options.valore = "lingua", code
    command_imposta(options)


def set_language(config: dict) -> None:
    """La lingua scelta, altrimenti quella del computer. I lavori pianificati usano l'ultima vista."""
    i18n.add_folder(storage.data_dir() / "lingue")
    chosen = os.environ.get("GESTIONALE_LINGUA") or config["lingua"]
    if not chosen:
        chosen = i18n.detect()
        known = storage.read_state("lingua").get("codice") or ""
        if chosen and chosen != known and storage.data_dir().exists():
            storage.write_state("lingua", {"codice": chosen})
        chosen = chosen or known
    i18n.use(chosen)


# --- Il lavoro e il prodotto ------------------------------------------------


def command_lavoro(options) -> None:
    """Le prove di cosa è stato prodotto, per chi deve descriverlo e valutarlo."""
    workspace = Workspace(refresh=not options.fermo)
    project = workspace.resolve(options.commessa)
    start, end = period_of(options)
    folders = evidence.project_folders(project, workspace.store, workspace.config, workspace.entries)
    content = {
        "commessa": project,
        "cliente": storage.project_settings(workspace.config, project)["cliente"],
        "cartelle": [evidence.describe_folder(folder, start, end) for folder in folders],
        "giornate": [
            {
                "data": item.day,
                "attivita": report.day_description(project, item.day, [item], workspace.store, workspace.entries, True),
            }
            for item in hr.in_period(workspace.days, start, end)
            if item.project == project
        ],
        "consegne_registrate": product.load(workspace.entries, project)["consegne"],
    }
    if options.richieste:
        content["richieste"] = evidence.requests_of(
            project, workspace.store, workspace.config, workspace.entries, start, end
        )
    if options.json:
        print_json(content)
        return
    _print_work(content, options.richieste)


def _print_work(content: dict, with_requests: bool) -> None:
    print(f"{content['commessa']}{' – ' + content['cliente'] if content['cliente'] else ''}")
    if not content["cartelle"]:
        print("\n" + t("No folder of this job on this computer. Give it with {command}.", command=terms.command("commessa NOME --cartella PERCORSO")))
    for folder in content["cartelle"]:
        print(t("\nFolder {folder}", folder=folder['cartella']))
        counts = ", ".join(f"{terms.show(name)} {count}" for name, count in folder["file"].items())
        partial = f" ({t('partial list')})" if folder["elenco_parziale"] else ""
        print(t("Contents: {list}", list=counts or t("empty")) + partial)
        if folder["righe_di_codice"]:
            print(t("Code: {lines} lines, {tests} test files", lines=folder['righe_di_codice'], tests=folder['file_di_collaudo']))
        if folder["presentazione"]:
            print(t("Introduction:"))
            print("  " + folder["presentazione"].replace("\n", "\n  "))
        if folder["moduli"]:
            print(t("Main modules:"))
            for item in folder["moduli"]:
                print(t("  {file} ({lines} lines) {what}", file=item['file'], lines=item['righe'], what=item['cosa_fa']).rstrip())
        if folder["documenti"]:
            print(t("Documents, models and drawings:"))
            for item in folder["documenti"]:
                print(f"  {item['modificato']}  {item['file']} ({item['kb']} KB)")
        if folder["versioni"]:
            shown = folder["versioni"][:60]
            latest = ", " + t("the latest {n}", n=60) if len(folder["versioni"]) > 60 else ""
            print(t("Versions saved with git: {n}", n=len(folder["versioni"])) + latest)
            for item in shown:
                print(t("  {date}  {text} ({file} files)", date=item['data'], text=item['testo'], file=item['file']))
        elif folder["file_recenti"]:
            print(t("Files changed in the period:"))
            for item in folder["file_recenti"]:
                print(f"  {item['modificato']}  {item['file']}")
    if content["giornate"]:
        print("\nGiornate:")
        for item in content["giornate"]:
            print(f"  {item['data'].isoformat()}  {item['attivita'][:160]}")
    if with_requests:
        found = content["richieste"]
        latest = ", " + t("the latest {n}", n=30) if len(found) > 30 else ""
        print("\n" + t("Requests made to the AI: {n}", n=len(found)) + latest)
        for item in found[-30:]:
            print(f"  {item['data']}  {item['testo']}")
    if content["consegne_registrate"]:
        print(t("\nDeliverables already saved:"))
        for item in content["consegne_registrate"]:
            print(f"  {item['nome']} ({terms.show(item['stato'])})")


def command_prodotto(options) -> None:
    project = existing_project(options.commessa)
    if options.da:
        source = Path(options.da).expanduser()
        try:
            raw = json.loads(source.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as error:
            raise GestionaleError(t("Cannot read {source}: {error}", source=source, error=error)) from error
        card = product.clean(raw)

        def action(entries):
            entries["prodotti"][project] = card

        change_entries(action)
    entries = storage.load_entries()
    card = product.load(entries, project)
    config = storage.load_config()
    if options.json:
        print_json(card)
        return
    value = product.valuation(card, storage.project_settings(config, project)["tariffa"])
    print(project)
    for text in (card["problema"], card["descrizione"]):
        if text:
            print(text)
    if not value["consegne"]:
        commands = {"one": terms.command("consegna"), "two": terms.command("prodotto COMMESSA --da FILE")}
        print("\n" + t("No deliverable saved: use {one} or {two}.", **commands))
        return
    print()
    rows = []
    for item in value["consegne"]:
        amount = report.euro(item["importo"], config) if item["importo"] is not None else t("to be priced")
        rows.append([item["nome"], terms.show(item["stato"]), f"{report.quantity(item['quantita'])} {terms.show(item['um'])}", amount])
    for item in value["adeguamenti"]:
        rows.append([item["motivo"], "", f"{report.quantity(item['percentuale'])}%", report.euro(item["importo"], config)])
    if value["totale"] is not None:
        rows.append([t("Total"), "", "", report.euro(value["totale"], config)])
    print_table([t("Deliverable"), t("Status"), t("Quantity"), t("Amount")], rows, right=(3,))


def command_consegna(options) -> None:
    project = existing_project(options.commessa)

    def action(entries):
        card = product.load(entries, project)
        found = None
        for item in card["consegne"]:
            if item["nome"].lower() == options.nome.lower():
                found = item
        if options.togli:
            if found is None:
                raise GestionaleError(t("{job} has no deliverable \"{name}\".", job=project, name=options.nome))
            card["consegne"].remove(found)
        else:
            updated = dict(found or {"nome": options.nome})
            changes = {
                "dettaglio": options.dettaglio,
                "quantita": options.quantita,
                "um": options.um,
                "prezzo": options.prezzo,
                "ore_riferimento": options.ore_riferimento,
                "motivo": options.motivo,
                "stato": options.stato,
            }
            updated.update({key: value for key, value in changes.items() if value is not None})
            if options.stato == product.DONE or (options.data and updated.get("stato") == product.DONE):
                updated["data_consegna"] = (options.data or date.today()).isoformat()
            elif options.stato:
                updated["data_consegna"] = ""
            updated = product.clean_item(updated)
            if found is None:
                card["consegne"].append(updated)
            else:
                card["consegne"][card["consegne"].index(found)] = updated
        entries["prodotti"][project] = card
        return product.progress(card)

    done, total = change_entries(action)
    outcome = t("{name} removed", name=options.nome) if options.togli else t("{name} saved", name=options.nome)
    print(f"{project}: {outcome}. " + t("Deliverables completed: {done} of {total}.", done=done, total=total))


def command_listino(options) -> None:
    """I prezzi già applicati, per restare coerenti da una commessa all'altra."""
    entries = storage.load_entries()
    config = storage.load_config()
    rows = []
    for project, _card in sorted(entries["prodotti"].items()):
        card = product.load(entries, project)
        rate = storage.project_settings(config, project)["tariffa"]
        for item in card["consegne"]:
            text = f"{item['nome']} {item['dettaglio']}".lower()
            if options.cerca and options.cerca.lower() not in text:
                continue
            unit = item["prezzo"]
            if unit is None and item["ore_riferimento"] is not None:
                unit = item["ore_riferimento"] * rate
            if unit is None:
                continue
            rows.append([item["nome"], terms.show(item["um"]), report.euro(unit, config), project])
    if not rows:
        print(t("No price saved."))
        return
    print_table([t("Item"), t("Unit"), t("Unit price"), t("Job")], rows, right=(2,))


def command_cruscotto(options) -> None:
    workspace = Workspace(refresh=not options.fermo)
    target = Path(options.uscita).expanduser() if options.uscita else None
    if target and target.is_dir():
        target = target / f"{t('dashboard')}.html"
    path = workspace.write_dashboard(target)
    print(t("Dashboard: {path}", path=path))
    if options.apri:
        webbrowser.open(path.resolve().as_uri())


# --- Attività e proposte ----------------------------------------------------


def command_attivita(options) -> None:
    """Quanto su ciascuna attività, e come correggere ciò che è stato riconosciuto."""
    if options.rinomina or options.sposta:
        _change_activity(options)
        return
    workspace = Workspace(refresh=not options.fermo)
    start, end = period_of(options)
    names = [workspace.resolve(options.commessa)] if options.commessa else workspace.projects()
    content = {}
    for name in names:
        found = hr.activity_totals(workspace.days, name, start, end)
        if found:
            content[name] = found
    content = dict(sorted(content.items(), key=lambda pair: -sum(row["ore"] for row in pair[1])))
    if options.json:
        print_json(content)
        return
    if not content:
        print(t("No activity in this period."))
        return
    for name, rows in content.items():
        total = sum(row["ore"] for row in rows)
        print(t("{name}: {total} hours", name=name, total=number(total)))
        table = []
        for row in rows:
            share = f"{row['ore'] / total * 100:.0f}%" if total else "—"
            table.append([terms.show(row["nome"]), number(row["ore"]), share, row["richieste"], report.show_date(row["al"])])
        print_table([t("Activity"), t("Hours"), t("Share"), t("Requests"), t("Last day")], table, right=(1, 2, 3))
        print()
    waiting = len(analysis.unnamed(workspace.store, workspace.entries, workspace.config))
    if waiting:
        print(t("{n} activities still have the name of their files. To name them: {command}.", n=waiting, command=terms.command("analisi")))


def _change_activity(options) -> None:
    if not options.commessa:
        raise GestionaleError(t("Name the job."))
    workspace = Workspace()
    project = workspace.resolve(options.commessa)
    old, new = options.rinomina or options.sposta
    known = {}
    for row in hr.activity_totals(workspace.days, project):
        # «Varie» si può chiamare anche con il nome che ha nella lingua in uso.
        known[row["nome"].lower()] = known[terms.show(row["nome"]).lower()] = row["nome"]
    for item in product.load(workspace.entries, project)["consegne"]:
        known.setdefault(item["nome"].lower(), item["nome"])
    if old.lower() not in known:
        raise GestionaleError(t("{job} has no activity \"{name}\". Activities: {list}.", job=project, name=old, list=", ".join(map(terms.show, known.values())) or t("(none)")))
    if options.rinomina:
        new = known.get(new.lower(), new)
        rule = {"a": new}
    else:
        new = existing_project(new)
        rule = {"a": known[old.lower()], "c": new}
    old = known[old.lower()]
    if options.rinomina and new.lower() == old.lower():
        raise GestionaleError(t("The new name is the same as the old one."))

    def action(entries):
        # Se il nome nuovo era a sua volta un alias, quella regola non serve più.
        target = entries["alias"].setdefault(project if options.rinomina else new, {})
        target.pop(new.lower() if options.rinomina else old.lower(), None)
        entries["alias"].setdefault(project, {})[old.lower()] = rule
        card = product.load(entries, project)
        moved = [item for item in card["consegne"] if item["nome"].lower() == old.lower()]
        if not moved:
            return
        card["consegne"].remove(moved[0])
        destination = card if options.rinomina else product.load(entries, new)
        name = new if options.rinomina else moved[0]["nome"]
        if not any(item["nome"].lower() == name.lower() for item in destination["consegne"]):
            destination["consegne"].append({**moved[0], "nome": name, "origine": "utente"})
        entries["prodotti"][project] = card
        if not options.rinomina:
            entries["prodotti"][new] = destination

    change_entries(action)
    if options.sposta:
        text = t("\"{name}\" is now in {job}", name=terms.show(old), job=new)
    else:
        text = t("\"{old}\" is now \"{new}\"", old=terms.show(old), new=terms.show(new))
    print(f"{project}: {text}. " + t("It also applies from now on."))


def command_analisi(options) -> None:
    """Fa capire ciò che è nuovo a un modello, o alla stessa IA che sta usando il programma."""
    workspace = Workspace(refresh=not options.fermo)
    if options.risposta:
        batch = storage.read_state("domanda")
        if not batch.get("nomi") and not batch.get("testi"):
            raise GestionaleError(t("The question comes first: {command}.", command=terms.command("analisi --domanda")))
        try:
            answer = analysis.parse_answer(Path(options.risposta).expanduser().read_text(encoding="utf-8-sig"))
        except OSError as error:
            raise GestionaleError(t("Cannot read {file}: {error}", file=options.risposta, error=error)) from error
        counts = change_entries(lambda entries: analysis.apply_answer(entries, batch, answer))
        analysis.mark_seen(batch)
        storage.write_state("domanda", {})
        _print_analysis(counts)
        return
    waiting = analysis.pending(workspace.store, workspace.entries, workspace.config, options.tutto)
    if not analysis.size_of(waiting):
        print(t("Nothing new to understand."))
        return
    if options.domanda:
        batch = analysis.first_batch(waiting)
        storage.write_state("domanda", batch)
        print(analysis.INSTRUCTIONS)
        print("\n" + t("Save the answer to a file and record it with {command}.", command=terms.command("analisi --risposta FILE")) + "\n")
        print(analysis.build_question(batch, analysis.known_activities(workspace.days, workspace.entries), workspace.config))
        return
    outcome = analysis.run(workspace.store, workspace.entries, workspace.config, force=True, everything=options.tutto)
    for error in outcome["errori"]:
        print(error)
    _print_analysis(outcome)
    if outcome["token"]:
        print(t("Tokens used: {n}.", n=number(outcome["token"], 0)))
    elif not outcome["errori"]:
        commands = {"one": terms.command("analisi --domanda"), "two": terms.command("analisi --risposta FILE")}
        print(t("No program can do it: read it yourself with {one} and record the answer with {two}.", **commands))


def _print_analysis(counts: dict) -> None:
    print(t("{n} activities named, {proposals} proposals to confirm.", n=counts["nomi"], proposals=counts["proposte"]))


def command_proposte(options) -> None:
    entries = storage.load_entries()
    config = storage.load_config()
    found = analysis.open_proposals(entries, config)
    if options.json:
        print_json([{**item, "testo": analysis.describe_proposal(item, config["valuta"])} for item in found])
        return
    if not found:
        print(t("Nothing to confirm."))
        return
    rows = [[item["id"], item["commessa"], analysis.describe_proposal(item, config["valuta"]), item["perche"][:80]] for item in found]
    print_table([t("No."), t("Job"), t("Proposal"), t("Where it comes from")], rows, right=(0,))


def _pick_proposals(entries: dict, config: dict, wanted: list) -> list:
    found = analysis.open_proposals(entries, config)
    if len(wanted) == 1 and (wanted[0].lower() in ("tutte", "tutto") or i18n.is_word("all", wanted[0])):
        return found
    chosen = []
    for text in wanted:
        match = [item for item in found if str(item["id"]) == text]
        if not match:
            raise GestionaleError(t("There is no proposal {text}: check with {command}.", text=text, command=terms.command("proposte")))
        chosen.append(match[0])
    return chosen


def command_conferma(options) -> None:
    with storage.locked():
        entries = storage.load_entries()
        config = storage.load_config()
        done = [analysis.confirm(item, entries, config) for item in _pick_proposals(entries, config, options.numeri)]
        storage.save_entries(entries)
        storage.save_config(config)
    for line in done:
        print(line)
    if not done:
        print(t("Nothing to confirm."))


def command_scarta(options) -> None:
    config = storage.load_config()

    def action(entries):
        chosen = _pick_proposals(entries, config, options.numeri)
        for item in chosen:
            item["stato"] = "scartata"
        return len(chosen)

    print(t("Discarded: {n}. They will not be proposed again.", n=change_entries(action)))


# --- Ore --------------------------------------------------------------------


def command_riepilogo(options) -> None:
    workspace = Workspace(refresh=not options.fermo)
    start, end = period_of(options)
    names = [workspace.resolve(options.commessa)] if options.commessa else workspace.projects()
    rows = []
    content = []
    for name in names:
        result = pricing.statement(workspace.days, workspace.entries, workspace.config, name, start, end)
        if not result["ore_misurate"] and not result["spese"]:
            continue
        pending = pricing.to_invoice(workspace.days, workspace.entries, workspace.config, name)
        result["da_fatturare"] = pending["da_fatturare"]
        settings = storage.project_settings(workspace.config, name)
        content.append(result)
        rows.append(
            [
                name,
                result["cliente"] or "—",
                number(result["ore_misurate"]),
                number(result["ore_fatturabili"]),
                terms.show("interna" if settings["interno"] else result["criterio"]),
                number(result["totale_spese"]),
                number(result["da_fatturare"]),
            ]
        )
    unassigned = sum(
        item.total_ms for item in hr.in_period(workspace.days, start, end) if item.project == UNASSIGNED
    ) / hr.HOUR
    if options.json:
        print_json({"dal": start, "al": end, "progetti": content, "ore_non_assegnate": round(unassigned, 4)})
        return
    first = report.show_date(start) if start else t("start")
    last = report.show_date(end) if end else t("today")
    print(t("Period: {start} – {end}", start=first, end=last) + "\n")
    if not rows:
        print(t("No hours recorded in this period."))
    else:
        total = sum(result["ore_misurate"] for result in content)
        billable = sum(result["ore_fatturabili"] for result in content)
        rows.append([t("Total"), "", number(total), number(billable), "", "", ""])
        headers = [t("Job"), t("Client"), t("Hours"), t("Billable"), t("Pricing basis"), t("Expenses"), t("To invoice")]
        print_table(headers, rows, right=(2, 3, 5, 6))
        print(t("\n\"To invoice\" covers the whole job, not just the period."))
    if unassigned > 0.05:
        print("\n" + t("Hours without a job: {n}. See them with {command}.", n=number(unassigned), command=terms.command("sessioni --senza-commessa")))
    _warn_long_days(workspace, start, end)


def _warn_long_days(workspace: Workspace, start, end) -> None:
    totals = defaultdict(float)
    for item in hr.in_period(workspace.own, start, end):
        totals[item.day] += item.total_ms / hr.HOUR
    for day, amount in sorted(totals.items()):
        if amount > 12:
            print(t("\nTo check: {amount} hours in all on {day}.", day=report.show_date(day), amount=number(amount)))


def command_giornate(options) -> None:
    workspace = Workspace(refresh=not options.fermo)
    start, end = period_of(options)
    project = workspace.resolve(options.commessa) if options.commessa else None
    rows = []
    for item in hr.in_period(workspace.days, start, end):
        if project and item.project != project:
            continue
        settings = storage.project_settings(workspace.config, item.project)
        text = report.day_description(item.project, item.day, [item], workspace.store, workspace.entries, True)
        rows.append(
            [
                report.show_date(item.day),
                terms.show(item.project) + (f" ({item.person})" if item.person else ""),
                report.kind_label(item, settings),
                number(item.total_ms / hr.HOUR),
                number(hr.round_hours(item.total_ms, workspace.config)) if hr.is_billable(item, settings) else "—",
                item.prompts,
                text[:100],
            ]
        )
    if not rows:
        print(t("No hours recorded in this period."))
        return
    print_table([t("Date"), t("Job"), t("Type"), t("Hours"), t("Billable"), t("Requests"), t("Activity")], rows, right=(3, 4, 5))


def command_sessioni(options) -> None:
    workspace = Workspace(refresh=not options.fermo)
    start, end = period_of(options)
    project = workspace.resolve(options.commessa) if options.commessa else None
    rows = []
    for session_id, session in workspace.store["sessioni"].items():
        owner = project_of(session_id, session, workspace.config, workspace.entries["sessioni"])
        if (project and owner != project) or (options.senza_commessa and owner != UNASSIGNED):
            continue
        first = hr.local_day(session["turni"][0][0])
        last = hr.local_day(session["turni"][-1][1])
        if (start and last < start) or (end and first > end):
            continue
        chosen = (workspace.entries["sessioni"].get(session_id) or {}).get("tipo") or "—"
        owners = attribute(session_id, session, workspace.config, workspace.entries)
        activities = list(dict.fromkeys(activity for _project, activity, _origin in owners))
        rows.append(
            [
                session["turni"][0][0],
                session_id,
                report.show_date(first),
                session["strumento"],
                terms.show(owner),
                terms.show(chosen),
                number(hr.session_hours(session, workspace.config)),
                ", ".join(map(terms.show, activities))[:60] or "—",
                (session["titolo"] or session["prima_richiesta"] or "—")[:50],
            ]
        )
    rows.sort(key=lambda row: row[0])
    if not rows:
        print(t("No sessions."))
        return
    print_table(
        [t("Session"), t("Start"), t("Tool"), t("Job"), t("Type"), t("Hours"), t("Activity"), t("Title")], [row[1:] for row in rows], right=(5,)
    )


def command_assegna(options) -> None:
    if not options.commessa and not options.tipo and not options.attivita:
        flags = ["--commessa", "--attivita", "--tipo"]
        shown = flags if terms.italian() else [terms.OPTIONS[flag] for flag in flags]
        raise GestionaleError(t("Give at least one of: {list}.", list=", ".join(shown)))
    store = storage.load_sessions()
    found = []
    if options.commessa:
        options.commessa = existing_project(options.commessa)
    for text in options.sessione:
        matches = [session_id for session_id in store["sessioni"] if session_id.startswith(text)]
        if len(matches) != 1:
            command = terms.command("sessioni")
            if matches:
                message = t("\"{text}\" matches {n} sessions: copy the whole code from {command}.", text=text, n=len(matches), command=command)
            else:
                message = t("\"{text}\" matches no session: copy the whole code from {command}.", text=text, command=command)
            raise GestionaleError(message)
        found.append(matches[0])

    def action(entries):
        for session_id in found:
            record = entries["sessioni"].setdefault(session_id, {})
            if options.commessa:
                record["progetto"] = options.commessa
            if options.tipo:
                record["tipo"] = options.tipo
            if options.attivita:
                record["attivita"] = options.attivita

    change_entries(action)
    print(t("Updated {n} sessions.", n=len(found)))


def existing_project(name: str) -> str:
    """Le voci manuali vanno solo su commesse che esistono: un nome sbagliato non ne crea una nuova."""
    workspace = Workspace(refresh=False)
    try:
        return workspace.resolve(name)
    except GestionaleError as error:
        raise GestionaleError(f"{error} " + t("To create it: {command}.", command=terms.command("commessa NOME").replace("NOME", f'"{name}"').replace("NAME", f'"{name}"'))) from error


def command_registra(options) -> None:
    project = existing_project(options.commessa)
    person = " ".join((options.persona or "").split())[:40]
    if person and team.same_person(person, storage.load_config()["persona"]):
        person = ""

    def action(entries):
        revision = 0
        kind = options.tipo
        noon = datetime(options.data.year, options.data.month, options.data.day, 23, 59).timestamp() * 1000
        open_revision = hr.revision_at(entries, project, noon)
        if kind is None:
            kind = hr.REVISION if open_revision else hr.WORK
        if kind == hr.REVISION:
            revision = open_revision
        entry = {
            "id": storage.next_id(entries),
            "data": options.data.isoformat(),
            "progetto": project,
            "ore": options.ore,
            "tipo": kind,
            "revisione": revision,
            "attivita": options.attivita or "",
            "nota": options.nota or "",
            "pc": options.pc and not person,
            **({"persona": person} if person else {}),
        }
        entries["ore"].append(entry)
        return entry

    entry = change_entries(action)
    values = {"date": report.show_date(options.data), "type": terms.show(entry["tipo"]), "job": f"{project} ({person})" if person else project}
    print(t("Entry {id}: {hours} hours on {job}, {date}, {type}.", id=entry["id"], hours=number(entry["ore"]), **values))


def command_spesa(options) -> None:
    project = existing_project(options.commessa)

    def action(entries):
        entry = {
            "id": storage.next_id(entries),
            "data": options.data.isoformat(),
            "progetto": project,
            "importo": pricing.money(options.importo),
            "descrizione": options.descrizione,
            "addebita": not options.non_addebitare,
        }
        entries["spese"].append(entry)
        return entry

    entry = change_entries(action)
    target = t("to charge") if entry["addebita"] else t("at your own cost")
    print(t("Expense {id}: {amount} on {job}, {target}.", id=entry["id"], amount=number(entry["importo"]), job=project, target=target))


def command_voci(options) -> None:
    entries = storage.load_entries()
    rows = []
    for entry in entries["ore"]:
        note = ": ".join(filter(None, (entry.get("persona"), entry["nota"])))
        rows.append([entry["id"], entry["data"], entry["progetto"], t("hours"), number(entry["ore"]), note])
    for entry in entries["spese"]:
        rows.append([entry["id"], entry["data"], entry["progetto"], t("expense"), number(entry["importo"]), entry["descrizione"]])
    for entry in entries["revisioni"]:
        day = hr.local_day(entry["dal"]).isoformat()
        state = t("finished") if entry.get("al") else t("still open")
        rows.append([entry["id"], day, entry["progetto"], t("revision {n}", n=entry["numero"]), state, entry["nota"]])
    for entry in entries["fatture"]:
        rows.append([entry["id"], entry["data"], entry["progetto"], t("invoice"), number(entry["importo"]), entry["numero"]])
    for entry in entries["incassi"]:
        rows.append([entry["id"], entry["data"], entry["progetto"], t("payment"), number(entry["importo"]), entry["nota"]])
    if options.commessa:
        rows = [row for row in rows if options.commessa.lower() in row[2].lower()]
    if not rows:
        print(t("No entries added by hand."))
        return
    rows.sort(key=lambda row: (row[1], row[0]))
    print_table([t("No."), t("Date"), t("Job"), t("Item"), t("Value"), t("Note")], rows, right=(0, 4))


def command_elimina(options) -> None:
    def action(entries):
        for group in ("ore", "spese", "revisioni", "fatture", "incassi"):
            for entry in entries[group]:
                if entry["id"] == options.voce:
                    entries[group].remove(entry)
                    return group, entry
        raise GestionaleError(t("There is no entry number {n}: check with {command}.", n=options.voce, command=terms.command("voci")))

    group, entry = change_entries(action)
    print(t("Entry {id} deleted ({job}).", id=entry["id"], job=entry["progetto"]))


def command_revisione(options) -> None:
    project = existing_project(options.commessa)
    now = int(time.time() * 1000)
    if options.data:
        now = int(datetime(options.data.year, options.data.month, options.data.day).timestamp() * 1000)

    def action(entries):
        existing = [item for item in entries["revisioni"] if item["progetto"] == project]
        opened = [item for item in existing if item.get("al") is None]
        if options.chiudi:
            if not opened:
                raise GestionaleError(t("{job} has no open revisions.", job=project))
            if options.data:
                # La data di chiusura è l'ultimo giorno compreso.
                closing = int(datetime.combine(options.data + timedelta(days=1), datetime.min.time()).timestamp() * 1000)
            else:
                closing = now
            if closing <= opened[0]["dal"]:
                raise GestionaleError(t("The closing date comes before the opening one."))
            opened[0]["al"] = closing
            return opened[0], True
        if opened:
            if now <= opened[0]["dal"]:
                raise GestionaleError(t("The new revision starts before the one already open."))
            opened[0]["al"] = now
        entry = {
            "id": storage.next_id(entries),
            "progetto": project,
            "numero": max([item["numero"] for item in existing], default=0) + 1,
            "dal": now,
            "al": None,
            "nota": options.nota or "",
        }
        entries["revisioni"].append(entry)
        return entry, False

    entry, closed = change_entries(action)
    if closed:
        print(t("Revision {number} of {job} closed.", number=entry['numero'], job=project))
        return
    settings = storage.project_settings(storage.load_config(), project)
    included = settings["revisioni_incluse"]
    print(t("Revision {number} of {job} opened: from now on the hours go there, until you close it.", number=entry['numero'], job=project))
    if settings["criterio"] != pricing.BY_HOURS:
        extra = entry["numero"] > (included or 0)
        print(t("It is beyond those included in the price: it is charged separately.") if extra else t("It is included in the price ({included} included).", included=included))


def command_descrivi(options) -> None:
    workspace = Workspace(refresh=False)
    project = workspace.resolve(options.commessa)
    if options.da:
        # Tutte insieme: un comando solo invece di uno per giornata.
        try:
            texts = json.loads(Path(options.da).expanduser().read_text(encoding="utf-8-sig"))
            chosen = {date.fromisoformat(day).isoformat(): str(text) for day, text in texts.items()}
        except (OSError, ValueError, AttributeError) as error:
            raise GestionaleError(t("Cannot read {file}: {error}", file=options.da, error=error)) from error
    elif options.data:
        chosen = {options.data.isoformat(): options.testo}
    else:
        raise GestionaleError(t("Give a date with its text, or a file."))

    def action(entries):
        for day, text in chosen.items():
            if text:
                entries["descrizioni"][f"{project}|{day}"] = text
            else:
                entries["descrizioni"].pop(f"{project}|{day}", None)

    change_entries(action)
    for day, text in chosen.items():
        print(f"{project}, {report.show_date(date.fromisoformat(day))}: {text or t('description removed')}")


def command_fatturato(options) -> None:
    workspace = Workspace(refresh=False)
    project = workspace.resolve(options.commessa)
    settings = storage.project_settings(workspace.config, project)
    if options.fino_a is None and settings["criterio"] == pricing.BY_HOURS:
        raise GestionaleError(
            t(
                "Give with {option} the last day of work covered by the invoice: "
                "the count of the hours still to invoice starts again from there.",
                option="--fino-a" if terms.italian() else "--until",
            )
        )

    def action(entries):
        entry = {
            "id": storage.next_id(entries),
            "data": options.data.isoformat(),
            "progetto": project,
            "numero": options.numero or "",
            "importo": pricing.money(options.importo),
            "fino_a": (options.fino_a or options.data).isoformat(),
        }
        entries["fatture"].append(entry)
        return entry

    entry = change_entries(action)
    covered = report.show_date(date.fromisoformat(entry["fino_a"]))
    print(t("Invoice {number}: {amount} on {job}, hours covered up to {covered}.", number=entry['numero'] or entry['id'], amount=number(entry['importo']), job=project, covered=covered))


def command_incasso(options) -> None:
    """Quanto è entrato davvero. A volte è l'unico importo che si conosce, e solo alla fine."""
    project = existing_project(options.commessa)
    if options.importo <= 0:
        raise GestionaleError(t("The amount must be more than zero."))
    with storage.locked():
        entries = storage.load_entries()
        entry = analysis.record_income(entries, project, pricing.money(options.importo), options.data.isoformat(), options.nota or "")
        storage.save_entries(entries)
        if options.saldo:
            config = storage.load_config()
            config["progetti"].setdefault(project, {})["stato"] = pricing.CLOSED
            storage.save_config(config)
    workspace = Workspace(refresh=False)
    total = pricing.received_total(workspace.entries, project)
    print(t("Payment {id}: {amount} on {job}, {total} in all.", id=entry["id"], amount=number(entry["importo"]), job=project, total=number(total)))
    if not options.saldo:
        print(t("When it is the last one add {option}: the job is closed and you see how much it really yielded.", option="--saldo" if terms.italian() else "--final"))
        return
    result = pricing.review(workspace.days, workspace.entries, workspace.config, project)
    if result["resa_oraria"] is not None:
        print(t("Job closed. Actual yield: {amount} per hour.", amount=report.euro(result["resa_oraria"], workspace.config)))
    for text in pricing.review_texts(result):
        print(f"- {text}")


def command_pc(options) -> None:
    """Quanto è stato usato il computer, anche mentre l'IA lavorava da sola, e quanto è costato."""
    workspace = Workspace(refresh=not options.fermo)
    config = workspace.config
    start, end = period_of(options)
    days = hr.in_period(workspace.own, start, end)
    wanted = workspace.resolve(options.commessa) if options.commessa else None
    found = []
    for name in sorted({item.project for item in days}):
        owned = [item for item in days if item.project == name]
        costs = pricing.computer_costs(owned, config)
        if (wanted and name != wanted) or costs["ore_pc"] < 0.005:
            continue
        present = sum(item.ms + (item.manual_ms if item.pc_ms else 0.0) for item in owned) / hr.HOUR
        found.append({"progetto": name, **costs, "ore_pc_ia_sola": max(0.0, costs["ore_pc"] - present)})
    found.sort(key=lambda item: -item["ore_pc"])
    ever = pricing.computer_costs(workspace.own, config)["ore_pc"]
    if options.json:
        print_json({"dal": start, "al": end, "progetti": found, "ore_totali": ever, "ore_vita": config["pc_ore_vita"]})
        return
    if not found:
        print(t("No hours recorded in this period."))
        return
    rows = [
        [
            terms.show(item["progetto"]),
            number(item["ore_pc"], 1),
            number(item["ore_pc_ia_sola"], 1),
            number(item["usura_pc"]),
            number(item["energia_kwh"], 1),
            number(item["costo_energia"]),
            number(item["costo_pc"]),
        ]
        for item in found
    ]
    if len(found) > 1:
        total = {key: sum(item[key] for item in found) for key in found[0] if key != "progetto"}
        keys = (("ore_pc", 1), ("ore_pc_ia_sola", 1), ("usura_pc", 2), ("energia_kwh", 1), ("costo_energia", 2), ("costo_pc", 2))
        rows.append([t("Total"), *(number(total[key], digits) for key, digits in keys)])
    headers = [t("Job"), t("Computer hours"), t("AI alone"), t("Wear"), "kWh", t("Electricity"), t("Cost")]
    print_table(headers, rows, right=(1, 2, 3, 4, 5, 6))
    if config["pc_ore_vita"]:
        share = number(ever / config["pc_ore_vita"] * 100, 1)
        print(t("\nUse recorded so far: {hours} hours, {percent}% of the {life} expected.", hours=number(ever, 0), percent=share, life=number(config["pc_ore_vita"], 0)))
    if not config["pc_prezzo"] or not (config["pc_watt"] and config["prezzo_energia"]):
        missing = [name for name in ("pc_prezzo", "pc_watt", "prezzo_energia") if not config[name]]
        commands = ", ".join(terms.command(f"imposta {name} N") for name in missing)
        print(t("To count every cost: {list}.", list=commands))


def command_token(options) -> None:
    """Token e parte dell'abbonamento di ogni commessa, e quanto serve per un lavoro nuovo."""
    workspace = Workspace(refresh=not options.fermo)
    if options.usato is not None:
        _save_limit(workspace, options)
        return
    config = workspace.config
    if not options.fermo:
        limits.refresh(workspace.store, config, limits.ON_REQUEST)
    known = limits.readings(workspace.store)
    plans = tokens.capacity(workspace.store, known)
    start, end = period_of(options)
    days = hr.in_period(workspace.own, start, end)
    wanted = workspace.resolve(options.commessa) if options.commessa else ""
    found = []
    for name in sorted({item.project for item in days}):
        owned = [item for item in days if item.project == name]
        totals = tokens.totals(owned)
        if (wanted and name != wanted) or not totals["token"]:
            continue
        found.append(
            {
                "progetto": name,
                **totals,
                "quota": tokens.share_of(days, name),
                "mesi": [{"mese": f"{year}-{month:02d}", "quota": share} for (year, month), share in tokens.shares(workspace.own, name, start, end).items()],
                "quota_ia": pricing.ai_share(workspace.days, config, name, start, end),
                "limiti": tokens.limits_taken(owned, plans),
                "attivita": tokens.by_activity(owned),
            }
        )
    found.sort(key=lambda item: -item["quota"])
    hours = options.ore or (_hours_left(workspace, wanted) if wanted else None)
    ahead = tokens.forecast(workspace.own, plans, hours, wanted) if hours else None
    if options.json:
        listed = [
            {"strumento": tool, "giorni": round(minutes / 1440), "usato": percent, "riparte": datetime.fromtimestamp(ends / 1000), "letto": datetime.fromtimestamp(moment / 1000)}
            for tool, readings in sorted(known.items())
            for minutes, percent, ends, moment in readings[-1:]
        ]
        for item in found:
            del item["peso"]
        print_json(_rounded({"dal": start, "al": end, "progetti": found, "piani": listed, "previsione": ahead}))
        return
    if not found and not ahead:
        print(t("No tokens recorded in this period."))
    elif wanted:
        for item in found:
            _print_job_tokens(item, plans, config)
    elif found:
        _print_tokens(found, plans)
    unknown = tokens.totals([item for item in days if not wanted or item.project == wanted])["ore_senza_token"]
    if found and unknown >= 0.5:
        print(t("\n{hours} hours have no token count: chats, other tools or older logs.", hours=number(unknown, 1)))
    _print_limits(known, plans, days)
    if ahead:
        _print_forecast(ahead, wanted if not options.ore else "", config, plans)
    elif hours:
        print(t("\nNot enough work recorded yet for a forecast: at least one job with an hour of AI work is needed."))


def _rounded(content):
    """Le stime non meritano dieci decimali."""
    if isinstance(content, float):
        return round(content) if content >= 1000 else round(content, 4)
    if isinstance(content, dict):
        return {key: _rounded(value) for key, value in content.items()}
    return [_rounded(value) for value in content] if isinstance(content, list) else content


def _save_limit(workspace: Workspace, options) -> None:
    """La percentuale copiata dall'utente, per gli strumenti che non la scrivono da soli."""
    if not options.riparte:
        raise GestionaleError(t("Also say when the limit resets: {command}.", command=terms.command("token --usato 62 --riparte 2026-12-23")))
    names = sorted({session["strumento"] for session in workspace.store["sessioni"].values()} | {limits.CLAUDE})
    wanted = (options.strumento or limits.CLAUDE).lower()
    tool = next((name for name in names if wanted in name.lower()), "")
    if not tool:
        raise GestionaleError(t("\"{text}\" is not one of: {list}", text=options.strumento, list=", ".join(names)))
    now = datetime.now()
    if not 0 <= options.usato <= 100 or not now < options.riparte <= now + timedelta(days=32):
        raise GestionaleError(t("The percentage goes from 0 to 100, and the reset must be in the coming weeks."))
    limits.save(tool, [limits.WEEK, options.usato, int(options.riparte.timestamp() * 1000), int(now.timestamp() * 1000)])
    print(t("Saved: {tool}, {percent}% of the weekly limit used.", tool=tool, percent=i18n.quantity(options.usato)))


def _hours_left(workspace: Workspace, project: str) -> float | None:
    """Le ore che mancano a una commessa aperta, se ha una stima."""
    settings = storage.project_settings(workspace.config, project)
    if settings["stato"] == "conclusa" or not settings["ore_previste"]:
        return None
    left = settings["ore_previste"] - pricing.review(workspace.days, workspace.entries, workspace.config, project)["ore_usate"]
    return round(left, 2) if left > 0.25 else None


def _percent(share: float) -> str:
    return f"{number(share * 100, 0 if share >= 0.0995 or not share else 1)}%"


def _pace(item: dict) -> str:
    return i18n.compact(item["token_per_ora"]) if item["token_per_ora"] else "—"


def _print_tokens(found: list, plans: dict) -> None:
    tools = [tool for tool in plans if any(tool in item["limiti"] for item in found)]
    headers = [t("Job"), t("Tokens"), t("Written by the AI"), t("Per hour"), t("Share"), *(dashboard.limit_share(plans[tool]["minuti"], tool) for tool in tools)]
    rows = [
        [
            terms.show(item["progetto"]),
            i18n.compact(item["token"]),
            i18n.compact(item["token_scritti"]),
            _pace(item),
            _percent(item["quota"]),
            *(_percent(item["limiti"][tool]) if tool in item["limiti"] else "—" for tool in tools),
        ]
        for item in found
    ]
    print_table(headers, rows, right=tuple(range(1, len(headers))))


def _print_job_tokens(item: dict, plans: dict, config: dict) -> None:
    print(f"{terms.show(item['progetto'])}\n")
    print(t("Tokens: {all}, of which {written} written by the AI", all=i18n.compact(item["token"]), written=i18n.compact(item["token_scritti"])))
    print(t("Per hour of work: {n}", n=_pace(item)))
    months = ", ".join(f"{part['mese'][5:]}/{part['mese'][:4]} {_percent(part['quota'])}" for part in item["mesi"])
    amount = f" = {report.euro(item['quota_ia'], config)}" if item["quota_ia"] else ""
    print(t("Share of your AI use, month by month: {list}{amount}", list=months, amount=amount))
    for tool, share in item["limiti"].items():
        print(f"{dashboard.limit_share(plans[tool]['minuti'], tool)}: {_percent(share)}")
    print()
    rows = [[terms.show(row["nome"]), i18n.compact(row["token"]), _percent(row["quota"])] for row in item["attivita"][:12]]
    print_table([t("Activity"), t("Tokens"), t("Share")], rows, right=(1, 2))


def _print_limits(known: dict, plans: dict, days: list) -> None:
    now = datetime.now().timestamp() * 1000
    lines = []
    for tool, readings in sorted(known.items()):
        minutes, percent, ends, _moment = readings[-1]
        if ends > now:
            reset = i18n.show_moment(datetime.fromtimestamp(ends / 1000))
            lines.append(t("{limit}: {percent}%, until {date}", limit=dashboard.limit_name(minutes, tool), percent=i18n.quantity(round(percent)), date=reset))
    if lines:
        print("\n" + t("Plan used so far by all your work") + "\n" + "\n".join(lines))
    missing = [tool for tool in tokens.by_tool(days) if tool not in plans]
    if missing:
        command = terms.command("token --usato 62 --riparte 2026-12-23")
        print(t("\nPercentage of the plan not known for: {list}. If the tool shows it, save it with {command}.", list=", ".join(missing), command=command))


def _print_forecast(ahead: dict, finishing: str, config: dict, plans: dict) -> None:
    hours = i18n.quantity(round(ahead["ore"], 1))
    print("\n" + (t("To finish, with {hours} hours left of those planned", hours=hours) if finishing else t("Forecast for {hours} hours of work", hours=hours)))
    line = t("Tokens: about {n}", n=i18n.compact(ahead["token"]))
    if ahead["token_minimo"] is not None:
        line += t(", from {low} to {high} depending on the job", low=i18n.compact(ahead["token_minimo"]), high=i18n.compact(ahead["token_massimo"]))
    print(line)
    for tool, share in ahead["limiti"].items():
        print(f"{dashboard.limit_share(plans[tool]['minuti'], tool)}: {_percent(share)}")
    if ahead["quota_mese"]:
        cost = ahead["quota_mese"] * config["abbonamenti_mensili"]
        amount = f" = {report.euro(cost, config)}" if cost else ""
        print(t("Share of a month of your usual AI use: {percent}{amount}", percent=_percent(ahead["quota_mese"]), amount=amount))
    if ahead["progetto"]:
        print(t("Worked out from what this job has used so far."))
    else:
        print(i18n.plural("Worked out from what 1 job has used so far.", "Worked out from what {n} jobs have used so far.", ahead["commesse"]))


def command_gruppo(options) -> None:
    """Chi ha lavorato su una commessa, quanto, e come si divide il compenso."""
    workspace = Workspace(refresh=not options.fermo)
    config = workspace.config
    if not options.fermo:
        # Chi lo chiede vuole i dati di adesso: si riprova anche una cartella che poco fa non rispondeva.
        if any(not team.reachable(folder) for folder in _shared_folders(config)):
            team.gather(config, insist=True)
            workspace = Workspace(refresh=False)
            config = workspace.config
        team.publish(workspace.own, workspace.entries, workspace.mine)
    if options.esporta:
        if not options.commessa:
            raise GestionaleError(t("Name the job."))
        path = team.export(workspace.resolve(options.commessa), workspace.own, workspace.entries, workspace.mine, Path(options.esporta).expanduser())
        print(t("File to send to your colleague, who adds it with {command}: {path}", command=terms.command("importa FILE"), path=path))
        return
    if options.togli:
        if not options.commessa:
            raise GestionaleError(t("Name the job."))
        project = workspace.resolve(options.commessa)
        if not team.forget(project, options.togli, config, workspace.projects()):
            raise GestionaleError(t("No file from {person} on {job}. What comes from the shared folder is removed by that person, with {command}.", person=options.togli, job=project, command=terms.command("commessa NOME --condivisa no")))
        print(t("Removed the work of {person} on {job}.", person=options.togli, job=project))
        return
    names = [workspace.resolve(options.commessa)] if options.commessa else workspace.projects()
    shared = team.shared_jobs(config)
    content = []
    for name in names:
        people = team.people(workspace.days, workspace.entries, config, name)
        if options.commessa or name in shared or len(people) > 1:
            budget = pricing.review(workspace.days, workspace.entries, config, name)
            holder = storage.project_settings(config, name).get("preventivo_di") or ""
            content.append({"commessa": name, "condivisa": name in shared, "preventivo_di": holder, "persone": people, "ore_previste": budget["ore_previste"], "ore_usate": budget["ore_usate"]})
    updated = {}
    for item in workspace.received:
        updated[item["persona"]] = max(updated.get(item["persona"], ""), item["aggiornato"])
    folders = _shared_folders(config)
    if options.json:
        status = [{"cartella_comune": folder, "raggiungibile": team.reachable(folder)} for folder in folders]
        print_json({"persona": config["persona"], "cartelle": status, "aggiornato": updated, "regole_diverse": team.different_rules(workspace.received, config), "commesse": content})
        return
    for position, item in enumerate(content):
        print(("\n" if position else "") + item["commessa"])
        _print_people(item, config, detailed=bool(options.commessa))
    if not content:
        print(t("No job with more than one person."))
    _print_team_notes(workspace, folders, updated)


def _shared_folders(config: dict) -> list:
    found = {config["cartella_comune"], *(settings.get("cartella_comune") for settings in config["progetti"].values())}
    return sorted(filter(None, found))


def _print_people(item: dict, config: dict, detailed: bool) -> None:
    rows = [
        [
            row["persona"] or t("You"),
            ", ".join(row["strumenti"]) or "—",
            number(row["ore"], 1),
            number(row["ore_settimana"], 1),
            _percent(row["quota"]),
            report.euro(row["importo"], config) if row["importo"] is not None else "—",
            report.show_date(row["ultimo_giorno"]),
        ]
        for row in item["persone"]
    ]
    if not rows:
        print(t("No hours recorded in this period."))
        return
    print_table([t("Person"), t("Tools"), t("Hours"), t("This week"), t("Share"), t("Fee"), t("Last day")], rows, right=(2, 3, 4, 5))
    if detailed:
        print()
        for row in item["persone"]:
            names = ", ".join(f"{terms.show(activity['nome'])} {number(activity['ore'], 1)} h" for activity in row["attivita"][:6])
            print(f"{row['persona'] or t('You')}: {names}")
    if item["preventivo_di"]:
        print(t("The quote is held by {person}: here only your own hours are invoiced.", person=item["preventivo_di"]))
    if item["ore_previste"]:
        print(t("Hours used by everyone: {used} of {planned} planned", used=number(item["ore_usate"], 1), planned=number(item["ore_previste"], 1)))


def _print_team_notes(workspace: Workspace, folders: list, updated: dict) -> None:
    config = workspace.config
    if updated:
        dates = ", ".join(f"{person} {report.show_date(date.fromisoformat(day))}" for person, day in sorted(updated.items()))
        print("\n" + t("Data received up to: {list}", list=dates))
    for person in team.different_rules(workspace.received, config):
        print(t("{person} counts breaks in another way: set the same values of {list} to compare the hours.", person=person, list=", ".join(terms.show_setting(key) for key in team.RULES)))
    for folder in folders:
        if not team.reachable(folder):
            print(t("The shared folder {path} cannot be reached: the latest copy is used.", path=folder))
    if not updated and not team.shared_jobs(config):
        steps = ", ".join(terms.command(text) for text in ('imposta persona "NOME"', "imposta cartella_comune PERCORSO", "commessa NOME --condivisa sì"))
        print("\n" + t("To work with colleagues, on each computer: {list}.", list=steps))


def command_prezzo(options) -> None:
    workspace = Workspace(refresh=not options.fermo)
    config = workspace.config
    project = workspace.resolve(options.commessa)
    result = pricing.advice(workspace.days, workspace.entries, config, project)
    if options.json:
        print_json(result)
        return

    def line(label: str, value, mark: bool = False) -> None:
        amount = report.euro(value, config) if value is not None else t("to be priced")
        print(f"{'→ ' if mark else '  '}{label:<40}{amount:>16}")

    criterion = result["criterio"]
    print(f"{project} – {result['cliente'] or t('client not given')}\n")
    print(t("Fee by each pricing basis (the arrow marks the chosen one)"))
    worked = t("Hours: {n} × {rate}", n=number(result["ore_fatturabili"]), rate=report.euro(result["tariffa_media"], config))
    line(worked, result["secondo_le_ore"], criterion == "ore")
    line(t("Product: value of the deliverables"), result["secondo_il_prodotto"], criterion == "prodotto")
    line(t("Both: product plus extra hours"), result["entrambi"], criterion == "entrambi")
    if result["prezzo_concordato"] is not None:
        print()
        line(t("Agreed price for the deliverables"), result["prezzo_concordato"])
        line(t("To ask in all, expenses excluded"), result["da_chiedere"])
    if result["spese_da_addebitare"]:
        line(t("Expenses to add"), result["spese_da_addebitare"])
    if result["valutazione"]["senza_prezzo"]:
        print(t("\nDeliverables without a price: {list}", list=', '.join(result['valutazione']['senza_prezzo'])))
    if result["secondo_il_prodotto"] is None:
        print("\n" + t("Pricing by product needs deliverables with a price: {one}, then {two}.", one=terms.command("lavoro"), two=terms.command("consegna")))
    if result["mesi_di_rientro"] is not None:
        benefit = report.euro(result["beneficio_annuo"], config)
        print(t("\nIt is worth {benefit} a year to the client: the cost pays back in {months} months.", benefit=benefit, months=number(result['mesi_di_rientro'], 1)))
    print(t("\nFor you only"))
    line(t("Internal threshold: not worth it below"), result["soglia_interna"])
    if result["resa_oraria"] is not None and criterion != pricing.BY_HOURS:
        line(t("Yield per hour worked"), result["resa_oraria"])


def command_consuntivo(options) -> None:
    """Preventivo contro consuntivo, commessa per commessa, e cosa imparare per il prossimo."""
    workspace = Workspace(refresh=not options.fermo)
    config = workspace.config
    names = [workspace.resolve(options.commessa)] if options.commessa else workspace.projects()
    found = []
    missing = []
    for name in names:
        settings = storage.project_settings(config, name)
        result = pricing.review(workspace.days, workspace.entries, config, name)
        if result["ore_limite"]:
            done, total = product.progress(product.load(workspace.entries, name))
            finished = settings["stato"] == "conclusa" or bool(total and done == total)
            found.append({**result, "stato": settings["stato"], "finita": finished})
        elif not settings["interno"] and result["ore_usate"]:
            missing.append(name)
    if options.json:
        print_json(found)
        return
    if found:
        rows = []
        for item in found:
            limit = number(item["ore_limite"], 1) + ("" if item["ore_previste"] else " *")
            verdict = "; ".join(pricing.review_texts(item)) or (t("Within the quote") if item["finita"] else t("Within the quote so far"))
            earned = report.euro(item["resa_oraria"], config) if item["resa_oraria"] is not None else "—"
            rows.append([item["progetto"], limit, number(item["ore_usate"], 1), number(item["ore_oltre"], 1), earned, verdict])
        headers = [t("Job"), t("Quoted hours"), t("Used"), t("Over"), t("Yield per hour"), t("Outcome")]
        print_table(headers, rows, right=(1, 2, 3, 4))
        if any(not item["ore_previste"] for item in found):
            print(t("\n* No planned hours: these are the ones the price, or the income, covers at your rate."))
        # Se l'importo si è saputo solo alla fine non c'era nessuna stima da giudicare.
        _lesson([item for item in found if item["finita"] and (item["ore_previste"] or item["ore_coperte"])])
    if missing:
        command = terms.command("commessa NOME --ore-previste N")
        print(t("\nNothing to compare with for: {list}. Give them a price, the planned hours ({command}) or the final payment.", list=", ".join(missing), command=command))


def _lesson(finished: list) -> None:
    """Dalle commesse finite, quanto correggere il prossimo preventivo. Una sola non basta a dirlo."""
    if len(finished) < 2:
        return
    quoted = sum(item["ore_limite"] for item in finished)
    # Il lavoro aggiunto non dice nulla sulla stima: si guarda solo quello previsto.
    planned_work = sum(item["ore_lavoro_previsto"] for item in finished)
    change = round((planned_work / quoted - 1) * 100)
    added = sum(item["ore_aggiunte"] for item in finished)
    print()
    if change >= 5:
        print(t("In the {n} finished jobs the planned work took {percent}% more hours than quoted: allow for it in the next quote.", n=len(finished), percent=change))
    elif change <= -5:
        print(t("In the {n} finished jobs the planned work took {percent}% fewer hours than quoted.", n=len(finished), percent=-change))
    else:
        print(t("In the {n} finished jobs your estimates were right, within 5%.", n=len(finished)))
    if added > pricing.NEGLIGIBLE:
        print(t("Revisions, extras and fixes took {hours} hours beyond the quote: agree with the client how they are paid.", hours=number(added, 1)))


def _document(workspace: Workspace, project: str, result: dict, kind: str, options, settings: dict, extras: dict) -> tuple:
    config = workspace.config
    folder = Path(options.uscita).expanduser() if options.uscita else storage.data_dir() / "documenti"
    folder.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^\w.-]+", "_", project).strip("_")
    stem = f"{report.file_prefix(kind)}_{slug}_{date.today().isoformat()}"
    html_path = folder / f"{stem}.html"
    advice = pricing.advice(workspace.days, workspace.entries, config, project)
    language = _language_code(options.lingua) if getattr(options, "lingua", None) else settings["lingua"]
    with i18n.using(language):
        page = report.build_html(result, advice, workspace.store, workspace.entries, config, kind, extras)
    html_path.write_text(page, encoding="utf-8")
    csv_path = None
    if kind != report.OFFER:
        csv_path = folder / f"{stem}.csv"
        with i18n.using(language):
            report.write_csv(csv_path, result, workspace.store, workspace.entries, config, kind == report.INTERNAL)
    print(t("Document: {path}", path=html_path))
    if csv_path:
        print(t("Table:    {path}", path=csv_path))
    if not settings["logo"] and not settings["studio"]:
        print(t("No letterhead: add it with {one} and {two}.", one=terms.command("imposta studio"), two=terms.command("imposta logo")))
    return html_path, csv_path


def command_offerta(options) -> None:
    workspace = Workspace(refresh=not options.fermo)
    project = workspace.resolve(options.commessa)
    settings = storage.project_settings(workspace.config, project)
    result = pricing.statement(workspace.days, workspace.entries, workspace.config, project, None, None)
    # L'offerta parla del lavoro da fare: niente ore già svolte, spese sostenute o extra maturati.
    result.update(
        {"giornate": [], "spese": [], "totale_spese": 0.0, "extra_revisioni": 0.0, "extra_ore": 0.0, "quota_ia_addebitata": 0.0, "per_tariffa": {}}
    )
    if settings["criterio"] == pricing.BY_HOURS:
        if not settings["ore_previste"] or not settings["tariffa"]:
            raise GestionaleError(t("A quote by hours needs the rate and the planned hours: {command}.", command=terms.command("commessa NOME --ore-previste N")))
        result["ore_fatturabili"] = settings["ore_previste"]
        result["compenso"] = pricing.money(settings["ore_previste"] * settings["tariffa"])
    else:
        result["compenso"] = result["prezzo_prodotto"]
        if not result["compenso"]:
            raise GestionaleError(t("The price is missing: give the deliverables a value or use {command}.", command=terms.command("commessa NOME --prezzo N")))
    result["totale"] = result["compenso"]
    _document(workspace, project, result, report.OFFER, options, settings, {"con_prezzi": options.con_prezzi, "validita": options.validita})
    print(t("Fee quoted: {fee}", fee=report.euro(result['compenso'], workspace.config)))


def command_rendiconto(options) -> None:
    workspace = Workspace(refresh=not options.fermo)
    config = workspace.config
    project = workspace.resolve(options.commessa)
    start, end = period_of(options)
    settings = storage.project_settings(config, project)
    by_hours = settings["criterio"] == pricing.BY_HOURS
    if by_hours:
        if start is None and not options.tutto:
            last = pricing.last_billed_day(workspace.entries, project)
            start = last + timedelta(days=1) if last else None
        result = pricing.statement(workspace.days, workspace.entries, config, project, start, end)
    else:
        result = pricing.to_invoice(workspace.days, workspace.entries, config, project, end)
    card = product.load(workspace.entries, project)
    if not result["giornate"] and not result["spese"] and not card["consegne"]:
        raise GestionaleError(t("{job} has no hours, expenses or deliverables in the chosen period.", job=project))
    if not options.interno:
        if by_hours and not settings["tariffa"]:
            raise GestionaleError(t("The hourly rate is missing: set it with {command}.", command=terms.command("imposta tariffa 50")))
        if not by_hours and not result["prezzo_prodotto"]:
            raise GestionaleError(t("The price is missing: give the deliverables a value or use {command}.", command=terms.command("commessa NOME --prezzo N")))
    kind = report.INTERNAL if options.interno else report.REPORT
    extras = {"con_ore": options.con_ore, "con_prezzi": options.con_prezzi}
    _document(workspace, project, result, kind, options, settings, extras)
    print(t("Total before tax: {total}", total=report.euro(result.get('da_fatturare', result['totale']), config)))
    if options.interno:
        return
    if not card["consegne"]:
        print("\n" + t("The product card is missing: with {one} and {two} the document also explains what you delivered.", one=terms.command("lavoro"), two=terms.command("prodotto")))
    if not by_hours and not options.con_ore:
        return
    plain = []
    for item in result["giornate"]:
        if f"{project}|{item.day.isoformat()}" in workspace.entries["descrizioni"] or not hr.is_billable(item, settings):
            continue
        text = report.day_description(project, item.day, [item], workspace.store, workspace.entries, False)
        plain.append(f"  {item.day.isoformat()}: {text}")
    if plain:
        print("\n" + t("Days described only by activities and notes. To write something better: {command}.", command=terms.command("descrivi NOME --da FILE")))
        print("\n".join(dict.fromkeys(plain)))


def command_fattura(options) -> None:
    workspace = Workspace(refresh=not options.fermo)
    config = workspace.config
    project = workspace.resolve(options.commessa)
    settings = storage.project_settings(config, project)
    if options.importo is not None:
        fees = options.importo
        expenses = options.spese
    else:
        result = pricing.to_invoice(workspace.days, workspace.entries, config, project, options.al)
        expenses = result["spese_da_fatturare"]
        fees = pricing.money(result["da_fatturare"] - expenses)
    lines = pricing.invoice_lines(config, settings, fees, expenses)
    if options.json:
        print_json({label: value for label, value in lines})
        return
    print(t("{job} – indicative breakdown\n", job=project))
    for label, value in lines:
        print(f"{label:<44}{report.euro(value, config):>16}")
    if config["regime"] == "nessuno":
        print("\n" + t("For taxes: {command}.", command=terms.command("imposta regime")))


def command_importa(options) -> None:
    content = team.read_file(Path(options.file).expanduser())
    if content:
        team.accept(content)
        hours = sum(row["ore"] for row in content["giornate"])
        project = team.local_project(content["commessa"], storage.load_config(), Workspace(refresh=False).projects())
        print(t("Added the work of {person} on {job}: {hours} hours, up to {date}.", person=content["persona"], job=project, hours=number(hours, 1), date=report.show_date(date.fromisoformat(content["aggiornato"]))))
        return
    sessions = _chat_export.read_export(Path(options.file).expanduser())
    with storage.locked():
        store = storage.load_sessions()
        for session in sessions:
            store_session(store, session)
        storage.save_sessions(store)
    workspace = Workspace(refresh=False)
    unassigned = 0
    for session in sessions:
        owner = project_of(
            session.id, workspace.store["sessioni"][session.id], workspace.config, workspace.entries["sessioni"]
        )
        unassigned += owner == UNASSIGNED
    print(t("Imported {n} conversations, {unassigned} without a job.", n=len(sessions), unassigned=unassigned))
    if unassigned:
        print(t("To link them: {one} or {two}.", one=terms.command("commessa NOME --parola PAROLA"), two=terms.command("assegna SESSIONE --commessa NOME")))


def command_evento(options) -> None:
    """Per gli hook di altri strumenti: non deve mai bloccarli."""
    try:
        payload = {}
        if not sys.stdin.isatty():
            try:
                payload = json.loads(sys.stdin.read() or "{}")
            except ValueError:
                payload = {}
        if not isinstance(payload, dict):
            payload = {}
        session = options.sessione
        for key in ("session_id", "sessionId", "conversation_id", "conversationId"):
            session = session or payload.get(key)
        roots = payload.get("workspace_roots") or payload.get("workspaceRoots") or [""]
        folder = options.cartella or payload.get("cwd") or roots[0] or str(Path.cwd())
        now = int(time.time() * 1000)
        record = {
            "ora": now,
            "tipo": options.tipo,
            "strumento": options.strumento,
            "sessione": session or date.today().isoformat(),
            "cartella": str(Path(folder).expanduser().resolve()),
        }
        target = storage.data_dir() / "eventi" / f"{date.today():%Y-%m}.jsonl"
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except Exception as error:
        print(t("gestionale: event not recorded ({error})", error=error), file=sys.stderr)


# --- Riga di comando --------------------------------------------------------


class Parser(argparse.ArgumentParser):
    """Ogni opzione si può scrivere anche in inglese, e i valori a scelta in qualunque lingua."""

    def add_argument(self, *flags, **options):
        extra = [terms.OPTIONS[flag] for flag in flags if flag in terms.OPTIONS]
        if extra:
            options.setdefault("dest", flags[0].lstrip("-").replace("-", "_"))
            flags = (*flags, *extra) if terms.italian() else (*extra, *flags)
        codes = options.get("choices")
        if codes and all(isinstance(code, str) for code in codes):
            options["type"] = _one_of(tuple(codes))
            options.setdefault("metavar", "{" + ",".join(terms.show(code) for code in codes) + "}")
            del options["choices"]
        return super().add_argument(*flags, **options)


def _one_of(codes: tuple):
    def convert(text: str) -> str:
        code = terms.canonical(text, codes)
        if not code:
            choices = ", ".join(terms.show(code) for code in codes)
            raise argparse.ArgumentTypeError(t("\"{text}\" is not one of: {list}", text=text, list=choices))
        return code

    return convert


def build_parser() -> argparse.ArgumentParser:
    parser = Parser(prog="gestionale", description=t("Work, value and time of every job."))
    parser.add_argument("--version", action="version", version=f"gestionale {__version__}")
    commands = parser.add_subparsers(dest="comando", required=True, metavar=t("command"))

    def add(name: str, function, text: str):
        english = terms.COMMANDS[name]
        shown, other = (name, english) if terms.italian() else (english, name)
        sub = commands.add_parser(shown, aliases=[other], help=text, description=text)
        # Il nome interno serve a sapere quale comando è stato lanciato, in qualunque lingua.
        sub.set_defaults(function=function, comando=name)
        return sub

    def with_period(sub) -> None:
        sub.add_argument("--dal", type=parse_day)
        sub.add_argument("--al", type=parse_day)
        sub.add_argument("--mese", nargs="?", const="corrente", help=t("2026-12, or no value for the current month"))
        sub.add_argument("--settimana", action="store_true")
        sub.add_argument("--oggi", action="store_true")
        with_frozen(sub)

    def with_frozen(sub) -> None:
        sub.add_argument("--fermo", action="store_true", help=t("use the register as it is, without reading the tools again"))

    sub = add("aggiorna", command_aggiorna, t("Read the new sessions of every tool"))
    sub.add_argument("--silenzioso", action="store_true")

    add("automatico", command_automatico, t("For hooks: greet and start the background work"))
    add("lavora", command_lavora, t("A full background round: collection, dashboard, analysis"))

    sub = add("attiva", command_attiva, t("Periodic update run by the system, with any tool"))
    sub.add_argument("--ogni", type=int, default=1, choices=range(1, 24), metavar="N")
    sub.add_argument("--togli", action="store_true")

    add("stato", command_stato, t("Where the data are, latest collection, settings"))

    sub = add("imposta", command_imposta, t("Change a general setting"))
    sub.add_argument("chiave")
    sub.add_argument("valore")

    sub = add("lingua", command_lingua, t("Show, choose or add a language"))
    sub.add_argument("codice", nargs="?")
    sub.add_argument("--modello", metavar="FILE", help=t("write the texts to translate into a file"))
    sub.add_argument("--carica", metavar="FILE", help=t("load the translated texts"))

    sub = add("commessa", command_commessa, t("Create or change a job"))
    sub.add_argument("nome")
    sub.add_argument("--cliente")
    sub.add_argument("--stato", choices=STATES)
    sub.add_argument("--scadenza", type=parse_day)
    sub.add_argument("--criterio", choices=pricing.CRITERIA, help=t("what the price comes from"))
    sub.add_argument("--prezzo", type=parse_number, help=t("agreed price for the deliverables"))
    sub.add_argument("--senza-prezzo", action="store_true", help=t("go back to the value of the deliverables"))
    sub.add_argument("--tariffa", type=parse_number)
    sub.add_argument("--ore-previste", type=parse_number, help=t("hours you plan to spend on it"))
    sub.add_argument("--revisioni-incluse", type=int)
    sub.add_argument("--interna", help=t("yes or no: an internal job is not invoiced"))
    sub.add_argument("--ritenuta", help=t("yes or no: the client withholds tax (Italy)"))
    sub.add_argument("--cartella", action="append", help=t("can be repeated"))
    sub.add_argument("--parola", action="append", help=t("word in the title of the chat; can be repeated"))
    sub.add_argument("--condivisa", help=t("yes or no, or the name your colleagues give to the job"))
    sub.add_argument("--capofila", help=t("yes or no: the quote and the invoice of a shared job are yours"))
    sub.add_argument("--persona", help=t("with --rate: the rate of this person on the job"))
    sub.add_argument("--cartella-comune", help=t("folder shared with the colleagues of this job only"))
    sub.add_argument("--studio", help=t("letterhead different from the general one"))
    sub.add_argument("--recapiti", help=t("lines separated by |"))
    sub.add_argument("--logo", help=t("logo file, or no"))
    sub.add_argument("--lingua", help=t("language of the documents for this client"))
    sub.add_argument("--elimina", action="store_true")

    sub = add("lavoro", command_lavoro, t("What was produced: folders, versions, documents, requests"))
    sub.add_argument("commessa")
    sub.add_argument("--richieste", action="store_true", help=t("also the requests made to the AI"))
    sub.add_argument("--json", action="store_true")
    with_period(sub)

    sub = add("prodotto", command_prodotto, t("Show or set the product card"))
    sub.add_argument("commessa")
    sub.add_argument("--da", help=t("JSON file with the whole card"))
    sub.add_argument("--json", action="store_true")

    sub = add("consegna", command_consegna, t("Add, update or remove a deliverable"))
    sub.add_argument("commessa")
    sub.add_argument("nome")
    sub.add_argument("--dettaglio")
    sub.add_argument("--quantita", type=parse_number)
    sub.add_argument("--um", help=t("unit: lump sum, no., m², drawings, pages…"))
    sub.add_argument("--prezzo", type=parse_number, help=t("unit price"))
    sub.add_argument("--ore-riferimento", type=parse_number, help=t("hours a job like this normally takes"))
    sub.add_argument("--motivo", help=t("why it is worth this price: stays in the internal sheet"))
    sub.add_argument("--stato", choices=product.STATES)
    sub.add_argument("--data", type=parse_day, help=t("day of delivery"))
    sub.add_argument("--togli", action="store_true")

    sub = add("attivita", command_attivita, t("How much on each activity of a job"))
    sub.add_argument("commessa", nargs="?")
    sub.add_argument("--json", action="store_true")
    sub.add_argument("--rinomina", nargs=2, metavar=("OLD", "NEW"), help=t("if the name already exists they are merged"))
    sub.add_argument("--sposta", nargs=2, metavar=("ACTIVITY", "JOB"), help=t("move it to another job"))
    with_period(sub)

    sub = add("analisi", command_analisi, t("Understand now the requests not yet assigned"))
    sub.add_argument("--domanda", action="store_true", help=t("print the material, for the AI in use to read"))
    sub.add_argument("--tutto", action="store_true", help=t("also the work older than a month"))
    sub.add_argument("--risposta", metavar="FILE", help=t("save the answer to the question"))
    with_frozen(sub)

    sub = add("proposte", command_proposte, t("What is waiting for confirmation"))
    sub.add_argument("--json", action="store_true")

    sub = add("conferma", command_conferma, t("Accept one or more proposals"))
    sub.add_argument("numeri", nargs="+", help=t("numbers of the proposals, or all"))

    sub = add("scarta", command_scarta, t("Reject one or more proposals"))
    sub.add_argument("numeri", nargs="+", help=t("numbers of the proposals, or all"))

    sub = add("listino", command_listino, t("Prices already used for deliverables"))
    sub.add_argument("--cerca")

    sub = add("cruscotto", command_cruscotto, t("Page with every job, day by day"))
    sub.add_argument("--apri", action="store_true", help=t("open it in the browser"))
    sub.add_argument("--uscita", help=t("file or folder to save a copy in"))
    with_frozen(sub)

    sub = add("riepilogo", command_riepilogo, t("Hours, expenses and amounts by job"))
    sub.add_argument("--commessa")
    sub.add_argument("--json", action="store_true")
    with_period(sub)

    sub = add("pc", command_pc, t("How much the computer was used, with wear and electricity"))
    sub.add_argument("commessa", nargs="?")
    sub.add_argument("--json", action="store_true")
    with_period(sub)

    sub = add("token", command_token, t("Tokens and share of the subscription by job, and how much new work will take"))
    sub.add_argument("commessa", nargs="?")
    sub.add_argument("--ore", type=parse_hours, help=t("forecast for this many hours of work"))
    sub.add_argument("--usato", type=parse_number, help=t("percentage of the weekly limit used, as the tool shows it"))
    sub.add_argument("--riparte", type=parse_moment, help=t("when that limit resets: 2026-12-23 or 2026-12-23T10:00"))
    sub.add_argument("--strumento")
    sub.add_argument("--json", action="store_true")
    with_period(sub)

    sub = add("gruppo", command_gruppo, t("Who worked on a job, how much, and how the fee is split"))
    sub.add_argument("commessa", nargs="?")
    sub.add_argument("--esporta", metavar="FILE", help=t("write your hours on this job to a file, for those without the shared folder"))
    sub.add_argument("--togli", metavar=t("person"), help=t("remove what a colleague sent as a file"))
    sub.add_argument("--json", action="store_true")
    with_frozen(sub)

    sub = add("giornate", command_giornate, t("Hours day by day"))
    sub.add_argument("--commessa")
    with_period(sub)

    sub = add("sessioni", command_sessioni, t("List of the collected sessions"))
    sub.add_argument("--commessa")
    sub.add_argument("--senza-commessa", action="store_true")
    with_period(sub)

    sub = add("assegna", command_assegna, t("Move sessions to a job or change their type"))
    sub.add_argument("sessione", nargs="+")
    sub.add_argument("--commessa")
    sub.add_argument("--attivita")
    sub.add_argument("--tipo", choices=hr.KINDS)

    sub = add("registra", command_registra, t("Add hours worked without AI"))
    sub.add_argument("commessa")
    sub.add_argument("ore", type=parse_hours, help=t("1.5 or 1:30 or 45m"))
    sub.add_argument("--data", type=parse_day, default=date.today())
    sub.add_argument("--attivita")
    sub.add_argument("--nota")
    sub.add_argument("--tipo", choices=hr.KINDS)
    sub.add_argument("--persona", help=t("hours of a colleague who does not use Gestionale"))
    sub.add_argument("--pc", action="store_true", help=t("the computer was in use: count its wear and electricity"))

    sub = add("spesa", command_spesa, t("Add an expense"))
    sub.add_argument("commessa")
    sub.add_argument("importo", type=parse_number)
    sub.add_argument("descrizione")
    sub.add_argument("--data", type=parse_day, default=date.today())
    sub.add_argument("--non-addebitare", action="store_true")

    sub = add("voci", command_voci, t("Entries added by hand: hours, expenses, revisions, invoices"))
    sub.add_argument("--commessa")

    sub = add("elimina", command_elimina, t("Delete an entry added by hand"))
    sub.add_argument("voce", type=int)

    sub = add("revisione", command_revisione, t("Open or close a revision round asked by the client"))
    sub.add_argument("commessa")
    sub.add_argument("--nota")
    sub.add_argument("--data", type=parse_day)
    sub.add_argument("--chiudi", action="store_true")

    sub = add("descrivi", command_descrivi, t("Text of a day in the statement"))
    sub.add_argument("commessa")
    sub.add_argument("data", type=parse_day, nargs="?")
    sub.add_argument("testo", nargs="?", default="")
    sub.add_argument("--da", metavar="FILE", help=t("JSON file with several days: date and text"))

    sub = add("prezzo", command_prezzo, t("How much to ask, by each pricing basis"))
    sub.add_argument("commessa")
    sub.add_argument("--json", action="store_true")
    with_frozen(sub)

    sub = add("consuntivo", command_consuntivo, t("Quote against actual work: over budget, or quote wrong"))
    sub.add_argument("commessa", nargs="?")
    sub.add_argument("--json", action="store_true")
    with_frozen(sub)

    def with_document(sub) -> None:
        sub.add_argument("--con-prezzi", action="store_true", help=t("show the amount of every deliverable"))
        sub.add_argument("--lingua", help=t("language of this document"))
        sub.add_argument("--uscita", help=t("folder to save in"))

    sub = add("offerta", command_offerta, t("Quote for the client, before the work"))
    sub.add_argument("commessa")
    sub.add_argument("--validita", type=int, default=30, help=t("days"))
    with_document(sub)
    with_frozen(sub)

    sub = add("rendiconto", command_rendiconto, t("Document for the client once the work is done, or internal sheet"))
    sub.add_argument("commessa")
    sub.add_argument("--interno", action="store_true")
    sub.add_argument("--con-ore", action="store_true", help=t("show the days also when pricing by product"))
    sub.add_argument("--tutto", action="store_true", help=t("also the hours already invoiced"))
    with_document(sub)
    with_period(sub)

    sub = add("fattura", command_fattura, t("Breakdown with taxes"))
    sub.add_argument("commessa")
    sub.add_argument("--importo", type=parse_number, help=t("fee decided by you, instead of the computed one"))
    sub.add_argument("--spese", type=parse_number, default=0.0)
    sub.add_argument("--al", type=parse_day)
    sub.add_argument("--json", action="store_true")
    with_frozen(sub)

    sub = add("fatturato", command_fatturato, t("Record an invoice you issued"))
    sub.add_argument("commessa")
    sub.add_argument("importo", type=parse_number, help=t("fee and expenses, before taxes"))
    sub.add_argument("--numero")
    sub.add_argument("--data", type=parse_day, default=date.today())
    sub.add_argument("--fino-a", type=parse_day, help=t("last day covered"))

    sub = add("incasso", command_incasso, t("Record a payment received, also when the amount is known only at the end"))
    sub.add_argument("commessa")
    sub.add_argument("importo", type=parse_number, help=t("fee and expenses, before taxes"))
    sub.add_argument("--saldo", action="store_true", help=t("last payment: closes the job"))
    sub.add_argument("--data", type=parse_day, default=date.today())
    sub.add_argument("--nota")

    sub = add("importa", command_importa, t("Import the chats exported from claude.ai or ChatGPT"))
    sub.add_argument("file")

    sub = add("evento", command_evento, t("For the hooks of other tools"))
    sub.add_argument("tipo", choices=("utente", "ia"))
    sub.add_argument("--strumento", required=True)
    sub.add_argument("--sessione")
    sub.add_argument("--cartella")
    return parser


def main(arguments: list | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    with contextlib.suppress(GestionaleError):
        set_language(storage.load_config())
    options = build_parser().parse_args(arguments)
    try:
        options.function(options)
    except GestionaleError as error:
        print(t("Error: {error}", error=error), file=sys.stderr)
        return 1
    except BrokenPipeError:
        # Chi leggeva l'uscita ne voleva solo l'inizio, per esempio con `head`.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    analysis.remember_program()
    quiet = ("evento", "cruscotto", "stato", "automatico", "lavora", "attiva")
    if options.comando not in quiet and not getattr(options, "silenzioso", False):
        refresh_dashboard()
    return 0


if __name__ == "__main__":
    sys.exit(main())
