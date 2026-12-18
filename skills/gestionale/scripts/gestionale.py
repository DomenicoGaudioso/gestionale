#!/usr/bin/env python3
"""Il gestionale delle commesse che si compila da solo mentre lavori con l'IA.

Solo libreria standard, nessuna connessione di rete. L'analisi automatica, se è accesa,
fa rileggere le richieste allo strumento di IA che le ha ricevute.
"""

from __future__ import annotations

import argparse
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
    pricing,
    product,
    report,
    storage,
)
from core import hours as hr  # noqa: E402
from core.adapters import _chat_export  # noqa: E402
from core.attribution import UNASSIGNED, attribute, project_of  # noqa: E402
from core.collect import collect, store_session  # noqa: E402
from core.storage import GestionaleError  # noqa: E402

number = report.number


# --- Lettura degli argomenti ------------------------------------------------


def parse_day(text: str) -> date:
    value = text.strip().lower()
    if value == "oggi":
        return date.today()
    if value == "ieri":
        return date.today() - timedelta(days=1)
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(value, pattern).date()
        except ValueError:
            continue
    raise argparse.ArgumentTypeError(f"data non valida: {text} (usa 18/12/2026, oggi o ieri)")


def parse_number(text: str) -> float:
    """Accetta 1.234,56 - 1234,56 - 1234.56."""
    value = text.strip().replace("€", "").replace(" ", "")
    if "," in value:
        value = value.replace(".", "").replace(",", ".")
    try:
        return float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(f"numero non valido: {text}") from error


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
        raise argparse.ArgumentTypeError(f"ore fuori scala per una giornata: {text}")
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
                raise GestionaleError(f"Mese non valido: {month} (usa 2026-12)") from error
        following = (first + timedelta(days=32)).replace(day=1)
        return first, following - timedelta(days=1)
    if start and end and end < start:
        raise GestionaleError("La data finale viene prima di quella iniziale.")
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
                "tipo": value.kind,
                "revisione": value.revision,
                "ore": round(value.total_ms / hr.HOUR, 4),
                "richieste": value.prompts,
                "ore_ia_autonoma": round(value.machine_ms / hr.HOUR, 4),
            }
        raise TypeError(type(value))

    print(json.dumps(content, ensure_ascii=False, indent=1, default=convert))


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
            raise GestionaleError(f"«{text}» corrisponde a più commesse: {', '.join(partial)}.")
        known = ", ".join(names) or "nessuna"
        raise GestionaleError(f"Non conosco la commessa «{text}». Commesse presenti: {known}.")

    def write_dashboard(self, target: Path | None = None) -> Path:
        return dashboard.write(self.projects(), self.days, self.store, self.entries, self.config, target)


def refresh_dashboard() -> None:
    """Il cruscotto segue ogni modifica. Se non riesce, il comando resta valido."""
    try:
        Workspace(refresh=False).write_dashboard()
    except Exception as error:
        print(f"Cruscotto non aggiornato: {error}", file=sys.stderr)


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
    outcome = workspace.outcome
    print(f"Registri letti: {outcome['letti']} nuovi o cambiati.")
    for tool, count in outcome["strumenti"].items():
        print(f"  {tool}: {count} trovati")
    for error in outcome["errori"]:
        print(f"  Non letto: {error}")


def command_lavora(_options) -> None:
    """Il giro completo in sottofondo: raccoglie, aggiorna il cruscotto, analizza. Non disturba mai."""
    if automation.disabled():
        return
    try:
        workspace = Workspace()
        workspace.write_dashboard()
        if workspace.config["analisi"]:
            outcome = analysis.run(workspace.store, workspace.entries, workspace.config)
            if outcome["richieste"]:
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
        return automation.greeting(workspace.days, workspace.entries, workspace.config, alerts)

    try:
        answer = automation.on_event(payload if isinstance(payload, dict) else {}, make_greeting)
    except Exception:
        answer = ""
    if answer:
        print(answer)


def command_attiva(options) -> None:
    if options.togli:
        automation.unschedule()
        print("Lavoro periodico tolto. I dati restano.")
        return
    when = automation.schedule(options.ogni)
    print(f"Attivo: raccolta e cruscotto si aggiornano {when}, con qualunque strumento.")


def command_stato(_options) -> None:
    config = storage.load_config()
    store = storage.load_sessions()
    last = store["ultima_raccolta"]
    print(f"Gestionale {__version__}")
    print(f"Dati: {storage.data_dir()}")
    print(f"Ultima raccolta: {datetime.fromtimestamp(last / 1000):%d/%m/%Y %H:%M}" if last else "Ultima raccolta: mai")
    tools = defaultdict(int)
    for session in store["sessioni"].values():
        tools[session["strumento"]] += 1
    print("Sessioni in registro: " + (", ".join(f"{name} {count}" for name, count in sorted(tools.items())) or "nessuna"))
    print(f"Strumenti letti da soli: {', '.join(adapter.NAME for adapter in adapters.load_all() if adapter.NAME != 'Eventi')}")
    print()
    for key, value in config.items():
        if key != "progetti":
            print(f"  {key} = {_show_setting(value)}")
    entries = storage.load_entries()
    waiting = analysis.pending(store, entries, config)
    print(f"\nCruscotto: {dashboard.output_path()}")
    print(f"Richieste ancora da capire: {len(waiting)}. Proposte da confermare: {len(analysis.open_proposals(entries, config))}.")
    programs = [name for name in ("claude", "codex", "gemini") if analysis.find_program(name)]
    print(f"Programmi disponibili per l'analisi: {', '.join(programs) or 'nessuno'}")
    print(f"Lavoro periodico del sistema: {'attivo' if automation.is_scheduled() else 'non attivo'}")
    problem = storage.read_state("ultimo_errore") or {}
    errors = storage.read_state("analisi").get("errori") or ([problem["errore"]] if problem else [])
    for error in errors:
        print(f"Ultimo problema: {error}")


def _show_setting(value) -> str:
    if isinstance(value, bool):
        return "sì" if value else "no"
    if isinstance(value, float):
        return f"{value:g}".replace(".", ",")
    return str(value) if value != "" else "—"


CHOICES = {
    "regime": ("nessuno", "ordinario", "forfettario"),
    "criterio": pricing.CRITERIA,
    "analisi_con": ("", "claude", "codex", "gemini"),
}


def parse_bool(text: str) -> bool:
    value = text.strip().lower()
    if value in ("sì", "si", "s", "true", "1", "vero"):
        return True
    if value in ("no", "n", "false", "0", "falso"):
        return False
    raise GestionaleError(f"Valore non valido: {text} (usa sì o no).")


def command_imposta(options) -> None:
    key = options.chiave
    if key == "progetti" or key not in storage.DEFAULT_CONFIG:
        valid = ", ".join(name for name in storage.DEFAULT_CONFIG if name != "progetti")
        raise GestionaleError(f"Impostazione sconosciuta: {key}. Disponibili: {valid}.")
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
            raise GestionaleError("Il valore non può essere negativo.")
    elif key == "logo":
        value = "" if options.valore.lower() in ("no", "nessuno") else branding.save_logo(options.valore, "generale")
    elif key == "colore":
        value = branding.parse_color(options.valore)
    else:
        value = options.valore.strip()
        if key in CHOICES:
            value = "" if key == "analisi_con" and value.lower() in ("no", "stesso") else value.lower()
            if value not in CHOICES[key]:
                raise GestionaleError(f"{key} può essere: {', '.join(filter(None, CHOICES[key]))}.")
    with storage.locked():
        config = storage.load_config()
        config[key] = value
        storage.save_config(config)
    print(f"{key} = {_show_setting(value)}")


STATES = ("in corso", "in attesa", "conclusa")


def command_commessa(options) -> None:
    with storage.locked():
        config = storage.load_config()
        name = options.nome
        for known in config["progetti"]:
            if known.lower() == name.lower():
                name = known
        if options.elimina:
            if name not in config["progetti"]:
                raise GestionaleError(f"«{name}» non ha impostazioni da eliminare.")
            del config["progetti"][name]
            storage.save_config(config)
            print(f"Tolte le impostazioni di {name}. Le ore restano nel registro.")
            return
        settings = config["progetti"].setdefault(name, {})
        simple = {
            "cliente": options.cliente,
            "stato": options.stato,
            "scadenza": options.scadenza.isoformat() if options.scadenza else None,
            "criterio": options.criterio,
            "tariffa": options.tariffa,
            "prezzo": options.prezzo,
            "ore_previste": options.ore_previste,
            "revisioni_incluse": options.revisioni_incluse,
            "studio": options.studio,
            "recapiti": options.recapiti,
        }
        for key, value in simple.items():
            if value is not None:
                settings[key] = value
        if options.senza_prezzo:
            settings["prezzo"] = None
        if options.logo is not None:
            settings["logo"] = "" if options.logo.lower() == "no" else branding.save_logo(options.logo, f"commessa_{name}")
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
    print(f"Commessa {name}")
    for key, value in complete.items():
        if isinstance(value, list):
            value = ", ".join(value) or "—"
        label = "interna" if key == "interno" else key
        print(f"  {label} = {'—' if value is None else _show_setting(value)}")
    if switched:
        print("\nCon un prezzo concordato il criterio passa a «prodotto». Per sommare le ore extra: --criterio entrambi.")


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
        print("\nNessuna cartella di questa commessa su questo computer. Indicala con `commessa NOME --cartella PERCORSO`.")
    for folder in content["cartelle"]:
        print(f"\nCartella {folder['cartella']}")
        counts = ", ".join(f"{name} {count}" for name, count in folder["file"].items())
        print(f"Contenuto: {counts or 'vuota'}{' (elenco parziale)' if folder['elenco_parziale'] else ''}")
        if folder["righe_di_codice"]:
            print(f"Codice: {folder['righe_di_codice']} righe, {folder['file_di_collaudo']} file di collaudo")
        if folder["presentazione"]:
            print("Presentazione:")
            print("  " + folder["presentazione"].replace("\n", "\n  "))
        if folder["moduli"]:
            print("Moduli principali:")
            for item in folder["moduli"]:
                print(f"  {item['file']} ({item['righe']} righe) {item['cosa_fa']}".rstrip())
        if folder["documenti"]:
            print("Documenti, modelli e disegni:")
            for item in folder["documenti"]:
                print(f"  {item['modificato']}  {item['file']} ({item['kb']} KB)")
        if folder["versioni"]:
            shown = folder["versioni"][:60]
            print(f"Versioni salvate con git: {len(folder['versioni'])}{', le ultime 60' if len(folder['versioni']) > 60 else ''}")
            for item in shown:
                print(f"  {item['data']}  {item['testo']} ({item['file']} file)")
        elif folder["file_recenti"]:
            print("File modificati nel periodo:")
            for item in folder["file_recenti"]:
                print(f"  {item['modificato']}  {item['file']}")
    if content["giornate"]:
        print("\nGiornate:")
        for item in content["giornate"]:
            print(f"  {item['data'].isoformat()}  {item['attivita'][:160]}")
    if with_requests:
        found = content["richieste"]
        print(f"\nRichieste fatte all'IA: {len(found)}{', le ultime 80' if len(found) > 80 else ''}")
        for item in found[-80:]:
            print(f"  {item['data']}  {item['testo']}")
    if content["consegne_registrate"]:
        print("\nConsegne già registrate:")
        for item in content["consegne_registrate"]:
            print(f"  {item['nome']} ({item['stato']})")


def command_prodotto(options) -> None:
    project = existing_project(options.commessa)
    if options.da:
        source = Path(options.da).expanduser()
        try:
            raw = json.loads(source.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as error:
            raise GestionaleError(f"Non riesco a leggere {source}: {error}") from error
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
        print("\nNessuna consegna registrata: usa `consegna` oppure `prodotto COMMESSA --da scheda.json`.")
        return
    print()
    rows = []
    for item in value["consegne"]:
        amount = report.euro(item["importo"], config) if item["importo"] is not None else "da valutare"
        rows.append([item["nome"], item["stato"], f"{report.quantity(item['quantita'])} {item['um']}", amount])
    for item in value["adeguamenti"]:
        rows.append([item["motivo"], "", f"{report.quantity(item['percentuale'])}%", report.euro(item["importo"], config)])
    if value["totale"] is not None:
        rows.append(["Totale", "", "", report.euro(value["totale"], config)])
    print_table(["Consegna", "Stato", "Quantità", "Importo"], rows, right=(3,))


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
                raise GestionaleError(f"{project} non ha la consegna «{options.nome}».")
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
    print(f"{project}: {options.nome} {'tolta' if options.togli else 'registrata'}. Consegne completate: {done} su {total}.")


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
            rows.append([item["nome"], item["um"], report.euro(unit, config), project])
    if not rows:
        print("Nessun prezzo registrato.")
        return
    print_table(["Voce", "Unità", "Prezzo unitario", "Commessa"], rows, right=(2,))


def command_cruscotto(options) -> None:
    workspace = Workspace(refresh=not options.fermo)
    target = Path(options.uscita).expanduser() if options.uscita else None
    if target and target.is_dir():
        target = target / "cruscotto.html"
    path = workspace.write_dashboard(target)
    print(f"Cruscotto: {path}")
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
        print("Nessuna attività in questo periodo.")
        return
    for name, rows in content.items():
        total = sum(row["ore"] for row in rows)
        print(f"{name}: {number(total)} ore")
        table = []
        for row in rows:
            share = f"{row['ore'] / total * 100:.0f}%" if total else "—"
            table.append([row["nome"], number(row["ore"]), share, row["richieste"], report.show_date(row["al"])])
        print_table(["Attività", "Ore", "Quota", "Richieste", "Ultimo giorno"], table, right=(1, 2, 3))
        print()
    waiting = len(analysis.pending(workspace.store, workspace.entries, workspace.config))
    if waiting:
        print(f"{waiting} richieste sono attribuite solo dagli indizi (file e rami). Per capirle meglio: `analisi`.")


def _change_activity(options) -> None:
    if not options.commessa:
        raise GestionaleError("Indica la commessa.")
    workspace = Workspace()
    project = workspace.resolve(options.commessa)
    old, new = options.rinomina or options.sposta
    known = {row["nome"].lower(): row["nome"] for row in hr.activity_totals(workspace.days, project)}
    for item in product.load(workspace.entries, project)["consegne"]:
        known.setdefault(item["nome"].lower(), item["nome"])
    if old.lower() not in known:
        raise GestionaleError(f"{project} non ha l'attività «{old}». Attività: {', '.join(known.values()) or 'nessuna'}.")
    if options.rinomina:
        new = known.get(new.lower(), new)
        rule = {"a": new}
    else:
        new = existing_project(new)
        rule = {"a": known[old.lower()], "c": new}
    if options.rinomina and new.lower() == old.lower():
        raise GestionaleError("Il nome nuovo è uguale a quello vecchio.")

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
    print(f"{project}: «{known[old.lower()]}» ora è {'in ' + new if options.sposta else '«' + new + '»'}. Vale anche per il futuro.")


def command_analisi(options) -> None:
    """Fa capire le richieste a un modello, o alla stessa IA che sta usando il programma."""
    workspace = Workspace(refresh=not options.fermo)
    waiting = analysis.pending(workspace.store, workspace.entries, workspace.config)
    if options.domanda:
        if not waiting:
            print("Non c'è nulla da capire: tutte le richieste sono già attribuite.")
            return
        batch = waiting[-analysis.BATCH :]
        storage.write_state("domanda", {"richieste": batch})
        names = analysis.known_activities(workspace.days, workspace.entries)
        print(analysis.INSTRUCTIONS)
        print("\nSalva la risposta in un file e registrala con: analisi --risposta FILE\n")
        print(analysis.build_question(batch, names))
        return
    if options.risposta:
        batch = storage.read_state("domanda").get("richieste")
        if not batch:
            raise GestionaleError("Prima serve la domanda: `analisi --domanda`.")
        try:
            answer = analysis.parse_answer(Path(options.risposta).expanduser().read_text(encoding="utf-8-sig"))
        except OSError as error:
            raise GestionaleError(f"Non riesco a leggere {options.risposta}: {error}") from error
        counts = change_entries(lambda entries: analysis.apply_answer(entries, batch, answer))
        _print_analysis(counts, max(0, len(waiting) - counts["richieste"]))
        return
    if not waiting:
        print("Non c'è nulla da capire: tutte le richieste sono già attribuite.")
        return
    outcome = analysis.run(workspace.store, workspace.entries, workspace.config, force=True)
    for error in outcome["errori"]:
        print(error)
    _print_analysis(outcome, max(0, len(waiting) - outcome["richieste"]))


def _print_analysis(counts: dict, left: int) -> None:
    print(
        f"Capite {counts['richieste']} richieste, {counts['attivita']} attività nuove, "
        f"{counts['proposte']} proposte da confermare."
    )
    if left:
        print(f"Ne restano {left}: puoi leggerle tu con `analisi --domanda` e registrarle con `analisi --risposta FILE`.")


def command_proposte(options) -> None:
    entries = storage.load_entries()
    found = analysis.open_proposals(entries, storage.load_config())
    if options.json:
        print_json([{**item, "testo": analysis.describe_proposal(item)} for item in found])
        return
    if not found:
        print("Niente da confermare.")
        return
    rows = [[item["id"], item["commessa"], analysis.describe_proposal(item), item["perche"][:80]] for item in found]
    print_table(["N.", "Commessa", "Proposta", "Da dove viene"], rows, right=(0,))


def _pick_proposals(entries: dict, config: dict, wanted: list) -> list:
    found = analysis.open_proposals(entries, config)
    if [text.lower() for text in wanted] in (["tutte"], ["tutto"]):
        return found
    chosen = []
    for text in wanted:
        match = [item for item in found if str(item["id"]) == text]
        if not match:
            raise GestionaleError(f"Non c'è la proposta {text}: controlla con `proposte`.")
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
        print("Niente da confermare.")


def command_scarta(options) -> None:
    config = storage.load_config()

    def action(entries):
        chosen = _pick_proposals(entries, config, options.numeri)
        for item in chosen:
            item["stato"] = "scartata"
        return len(chosen)

    print(f"Scartate: {change_entries(action)}. Non verranno riproposte.")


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
                "interna" if settings["interno"] else result["criterio"],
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
    print(f"Periodo: {report.show_date(start) if start else 'inizio'} – {report.show_date(end) if end else 'oggi'}\n")
    if not rows:
        print("Nessuna ora registrata in questo periodo.")
    else:
        total = sum(result["ore_misurate"] for result in content)
        billable = sum(result["ore_fatturabili"] for result in content)
        rows.append(["Totale", "", number(total), number(billable), "", "", ""])
        headers = ["Commessa", "Cliente", "Ore", "Fatturabili", "Criterio", "Spese", "Da fatturare"]
        print_table(headers, rows, right=(2, 3, 5, 6))
        print("\n«Da fatturare» considera tutta la commessa, non solo il periodo.")
    if unassigned > 0.05:
        print(f"\nOre senza commessa: {number(unassigned)}. Vedile con `sessioni --senza-commessa`.")
    _warn_long_days(workspace, start, end)


def _warn_long_days(workspace: Workspace, start, end) -> None:
    totals = defaultdict(float)
    for item in hr.in_period(workspace.days, start, end):
        totals[item.day] += item.total_ms / hr.HOUR
    for day, amount in sorted(totals.items()):
        if amount > 12:
            print(f"\nDa controllare: il {report.show_date(day)} risultano {number(amount)} ore in tutto.")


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
                item.project,
                report.kind_label(item, settings),
                number(item.total_ms / hr.HOUR),
                number(hr.round_hours(item.total_ms, workspace.config)) if hr.is_billable(item, settings) else "—",
                item.prompts,
                text[:100],
            ]
        )
    if not rows:
        print("Nessuna ora registrata in questo periodo.")
        return
    print_table(["Data", "Commessa", "Tipo", "Ore", "Fatturabili", "Richieste", "Attività"], rows, right=(3, 4, 5))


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
                owner,
                chosen,
                number(hr.session_hours(session, workspace.config)),
                ", ".join(activities)[:60] or "—",
                (session["titolo"] or session["prima_richiesta"] or "—")[:50],
            ]
        )
    rows.sort(key=lambda row: row[0])
    if not rows:
        print("Nessuna sessione.")
        return
    print_table(
        ["Sessione", "Inizio", "Strumento", "Commessa", "Tipo", "Ore", "Attività", "Titolo"], [row[1:] for row in rows], right=(5,)
    )


def command_assegna(options) -> None:
    if not options.commessa and not options.tipo and not options.attivita:
        raise GestionaleError("Indica almeno uno fra --commessa, --attivita e --tipo.")
    store = storage.load_sessions()
    found = []
    if options.commessa:
        options.commessa = existing_project(options.commessa)
    for text in options.sessione:
        matches = [session_id for session_id in store["sessioni"] if session_id.startswith(text)]
        if len(matches) != 1:
            problem = "nessuna sessione" if not matches else f"{len(matches)} sessioni"
            raise GestionaleError(f"«{text}» corrisponde a {problem}: copia il codice intero da `sessioni`.")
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
    print(f"Aggiornate {len(found)} sessioni.")


def existing_project(name: str) -> str:
    """Le voci manuali vanno solo su commesse che esistono: un nome sbagliato non ne crea una nuova."""
    workspace = Workspace(refresh=False)
    try:
        return workspace.resolve(name)
    except GestionaleError as error:
        raise GestionaleError(f"{error} Per crearla: commessa \"{name}\"") from error


def command_registra(options) -> None:
    project = existing_project(options.commessa)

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
        }
        entries["ore"].append(entry)
        return entry

    entry = change_entries(action)
    print(
        f"Voce {entry['id']}: {number(entry['ore'])} ore su {project}, "
        f"{report.show_date(options.data)}, {entry['tipo']}."
    )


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
    target = "da addebitare" if entry["addebita"] else "a carico tuo"
    print(f"Spesa {entry['id']}: {number(entry['importo'])} su {project}, {target}.")


def command_voci(options) -> None:
    entries = storage.load_entries()
    rows = []
    for entry in entries["ore"]:
        rows.append([entry["id"], entry["data"], entry["progetto"], "ore", number(entry["ore"]), entry["nota"]])
    for entry in entries["spese"]:
        rows.append([entry["id"], entry["data"], entry["progetto"], "spesa", number(entry["importo"]), entry["descrizione"]])
    for entry in entries["revisioni"]:
        day = hr.local_day(entry["dal"]).isoformat()
        state = "chiusa" if entry.get("al") else "aperta"
        rows.append([entry["id"], day, entry["progetto"], f"revisione {entry['numero']}", state, entry["nota"]])
    for entry in entries["fatture"]:
        rows.append([entry["id"], entry["data"], entry["progetto"], "fattura", number(entry["importo"]), entry["numero"]])
    if options.commessa:
        rows = [row for row in rows if options.commessa.lower() in row[2].lower()]
    if not rows:
        print("Nessuna voce inserita a mano.")
        return
    rows.sort(key=lambda row: (row[1], row[0]))
    print_table(["N.", "Data", "Commessa", "Voce", "Valore", "Nota"], rows, right=(0, 4))


def command_elimina(options) -> None:
    def action(entries):
        for group in ("ore", "spese", "revisioni", "fatture"):
            for entry in entries[group]:
                if entry["id"] == options.voce:
                    entries[group].remove(entry)
                    return group, entry
        raise GestionaleError(f"Non c'è nessuna voce numero {options.voce}: controlla con `voci`.")

    group, entry = change_entries(action)
    print(f"Eliminata la voce {entry['id']} ({group}, {entry['progetto']}).")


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
                raise GestionaleError(f"{project} non ha revisioni aperte.")
            if options.data:
                # La data di chiusura è l'ultimo giorno compreso.
                closing = int(datetime.combine(options.data + timedelta(days=1), datetime.min.time()).timestamp() * 1000)
            else:
                closing = now
            if closing <= opened[0]["dal"]:
                raise GestionaleError("La chiusura viene prima dell'apertura.")
            opened[0]["al"] = closing
            return opened[0], True
        if opened:
            if now <= opened[0]["dal"]:
                raise GestionaleError("La nuova revisione inizia prima di quella già aperta.")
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
        print(f"Chiusa la revisione {entry['numero']} di {project}.")
        return
    settings = storage.project_settings(storage.load_config(), project)
    included = settings["revisioni_incluse"]
    print(f"Aperta la revisione {entry['numero']} di {project}: da ora le ore vanno lì, finché non la chiudi.")
    if settings["criterio"] != pricing.BY_HOURS:
        extra = entry["numero"] > (included or 0)
        print("È oltre quelle comprese nel prezzo: si fattura a parte." if extra else f"È compresa nel prezzo ({included} incluse).")


def command_descrivi(options) -> None:
    workspace = Workspace(refresh=False)
    project = workspace.resolve(options.commessa)
    key = f"{project}|{options.data.isoformat()}"

    def action(entries):
        if options.testo:
            entries["descrizioni"][key] = options.testo
        else:
            entries["descrizioni"].pop(key, None)

    change_entries(action)
    print(f"{project}, {report.show_date(options.data)}: {options.testo or 'descrizione tolta'}")


def command_fatturato(options) -> None:
    workspace = Workspace(refresh=False)
    project = workspace.resolve(options.commessa)
    settings = storage.project_settings(workspace.config, project)
    if options.fino_a is None and settings["criterio"] == pricing.BY_HOURS:
        raise GestionaleError(
            "Indica con --fino-a l'ultimo giorno di lavoro compreso nella fattura: "
            "da lì riparte il conto delle ore ancora da fatturare."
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
    print(f"Fattura {entry['numero'] or entry['id']}: {number(entry['importo'])} su {project}, ore coperte fino al {covered}.")


def command_prezzo(options) -> None:
    workspace = Workspace(refresh=not options.fermo)
    config = workspace.config
    project = workspace.resolve(options.commessa)
    result = pricing.advice(workspace.days, workspace.entries, config, project)
    if options.json:
        print_json(result)
        return

    def line(label: str, value, mark: bool = False) -> None:
        amount = report.euro(value, config) if value is not None else "da valutare"
        print(f"{'→ ' if mark else '  '}{label:<40}{amount:>16}")

    criterion = result["criterio"]
    print(f"{project} – {result['cliente'] or 'cliente non indicato'}\n")
    print("Compenso secondo ciascun criterio (la freccia indica quello scelto)")
    line(f"Ore: {number(result['ore_fatturabili'])} × {report.euro(result['tariffa'], config)}", result["secondo_le_ore"], criterion == "ore")
    line("Prodotto: valore delle consegne", result["secondo_il_prodotto"], criterion == "prodotto")
    line("Entrambi: prodotto più ore extra", result["entrambi"], criterion == "entrambi")
    if result["prezzo_concordato"] is not None:
        print()
        line("Prezzo concordato per le consegne", result["prezzo_concordato"])
        line("Da chiedere in tutto, spese escluse", result["da_chiedere"])
    if result["spese_da_addebitare"]:
        line("Spese da aggiungere", result["spese_da_addebitare"])
    if result["valutazione"]["senza_prezzo"]:
        print(f"\nConsegne senza prezzo: {', '.join(result['valutazione']['senza_prezzo'])}")
    if result["secondo_il_prodotto"] is None:
        print("\nPer il criterio del prodotto servono le consegne con un prezzo: `lavoro`, poi `prodotto` o `consegna`.")
    if result["mesi_di_rientro"] is not None:
        benefit = report.euro(result["beneficio_annuo"], config)
        print(f"\nPer il cliente vale {benefit} l'anno: la spesa rientra in {number(result['mesi_di_rientro'], 1)} mesi.")
    print("\nSolo per te")
    line("Soglia interna: sotto non conviene", result["soglia_interna"])
    if result["resa_oraria"] is not None and criterion != pricing.BY_HOURS:
        line("Resa per ora lavorata", result["resa_oraria"])


def _document(workspace: Workspace, project: str, result: dict, kind: str, options, settings: dict, extras: dict) -> tuple:
    config = workspace.config
    folder = Path(options.uscita).expanduser() if options.uscita else storage.data_dir() / "documenti"
    folder.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^\w.-]+", "_", project).strip("_")
    stem = f"{kind}_{slug}_{date.today().isoformat()}"
    html_path = folder / f"{stem}.html"
    advice = pricing.advice(workspace.days, workspace.entries, config, project)
    page = report.build_html(result, advice, workspace.store, workspace.entries, config, kind, extras)
    html_path.write_text(page, encoding="utf-8")
    csv_path = None
    if kind != report.OFFER:
        csv_path = folder / f"{stem}.csv"
        report.write_csv(csv_path, result, workspace.store, workspace.entries, config, kind == report.INTERNAL)
    print(f"Documento: {html_path}")
    if csv_path:
        print(f"Tabella:   {csv_path}")
    if not settings["logo"] and not settings["studio"]:
        print("Senza intestazione: aggiungila con `imposta studio` e `imposta logo`.")
    return html_path, csv_path


def command_offerta(options) -> None:
    workspace = Workspace(refresh=not options.fermo)
    project = workspace.resolve(options.commessa)
    settings = storage.project_settings(workspace.config, project)
    result = pricing.statement(workspace.days, workspace.entries, workspace.config, project, None, None)
    # L'offerta parla del lavoro da fare: niente ore già svolte, spese sostenute o extra maturati.
    result.update(
        {"giornate": [], "spese": [], "totale_spese": 0.0, "extra_revisioni": 0.0, "extra_ore": 0.0, "quota_ia_addebitata": 0.0}
    )
    if settings["criterio"] == pricing.BY_HOURS:
        if not settings["ore_previste"] or not settings["tariffa"]:
            raise GestionaleError("Per un'offerta a ore servono la tariffa e le ore previste: `commessa NOME --ore-previste N`.")
        result["ore_fatturabili"] = settings["ore_previste"]
        result["compenso"] = pricing.money(settings["ore_previste"] * settings["tariffa"])
    else:
        result["compenso"] = result["prezzo_prodotto"]
        if not result["compenso"]:
            raise GestionaleError("Manca il prezzo: dai un valore alle consegne oppure `commessa NOME --prezzo N`.")
    result["totale"] = result["compenso"]
    _document(workspace, project, result, report.OFFER, options, settings, {"con_prezzi": options.con_prezzi, "validita": options.validita})
    print(f"Compenso offerto: {report.euro(result['compenso'], workspace.config)}")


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
        raise GestionaleError(f"{project} non ha ore, spese o consegne nel periodo scelto.")
    if not options.interno:
        if by_hours and not settings["tariffa"]:
            raise GestionaleError("Manca la tariffa oraria: impostala con `imposta tariffa 50`.")
        if not by_hours and not result["prezzo_prodotto"]:
            raise GestionaleError("Manca il prezzo: dai un valore alle consegne oppure `commessa NOME --prezzo N`.")
    kind = report.INTERNAL if options.interno else report.REPORT
    extras = {"con_ore": options.con_ore, "con_prezzi": options.con_prezzi}
    _document(workspace, project, result, kind, options, settings, extras)
    print(f"Totale prima delle imposte: {report.euro(result.get('da_fatturare', result['totale']), config)}")
    if options.interno:
        return
    if not card["consegne"]:
        print("\nManca la scheda del lavoro: con `lavoro` e `prodotto` il documento spiega anche cosa hai consegnato.")
    if not by_hours and not options.con_ore:
        return
    missing = []
    automatic = []
    for item in result["giornate"]:
        key = f"{project}|{item.day.isoformat()}"
        if key in workspace.entries["descrizioni"] or not hr.is_billable(item, settings):
            continue
        if key in workspace.entries["descrizioni_auto"]:
            automatic.append(f"  {report.show_date(item.day)}: {workspace.entries['descrizioni_auto'][key]}")
        elif not item.notes:
            missing.append(report.show_date(item.day))
    if automatic:
        print("\nDescrizioni scritte dall'analisi, da rileggere prima dell'invio:")
        print("\n".join(dict.fromkeys(automatic)))
    if missing:
        days = ", ".join(dict.fromkeys(missing))
        print(f"\nGiornate senza descrizione (nel documento: «Attività di commessa»): {days}")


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
    print(f"{project} – prospetto indicativo\n")
    for label, value in lines:
        print(f"{label:<44}{report.euro(value, config):>16}")
    if config["regime"] == "nessuno":
        print("\nPer IVA, cassa e ritenuta imposta `regime` e `cassa`.")


def command_importa(options) -> None:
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
    print(f"Importate {len(sessions)} conversazioni, {unassigned} senza commessa.")
    if unassigned:
        print("Per collegarle: `commessa NOME --parola PAROLA` oppure `assegna SESSIONE --commessa NOME`.")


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
        print(f"gestionale: evento non registrato ({error})", file=sys.stderr)


# --- Riga di comando --------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gestionale", description="Lavoro, valore e tempo di ogni commessa.")
    parser.add_argument("--version", action="version", version=f"gestionale {__version__}")
    commands = parser.add_subparsers(dest="comando", required=True, metavar="comando")

    def add(name: str, function, text: str):
        sub = commands.add_parser(name, help=text, description=text)
        sub.set_defaults(function=function)
        return sub

    def with_period(sub) -> None:
        sub.add_argument("--dal", type=parse_day)
        sub.add_argument("--al", type=parse_day)
        sub.add_argument("--mese", nargs="?", const="corrente", help="2026-12, o senza valore per il mese in corso")
        sub.add_argument("--settimana", action="store_true")
        sub.add_argument("--oggi", action="store_true")
        with_frozen(sub)

    def with_frozen(sub) -> None:
        sub.add_argument("--fermo", action="store_true", help="usa il registro così com'è, senza rileggere gli strumenti")

    sub = add("aggiorna", command_aggiorna, "Legge le sessioni nuove di tutti gli strumenti")
    sub.add_argument("--silenzioso", action="store_true")

    add("automatico", command_automatico, "Per gli hook: saluta e avvia il lavoro in sottofondo")
    add("lavora", command_lavora, "Un giro completo in sottofondo: raccolta, cruscotto, analisi")

    sub = add("attiva", command_attiva, "Aggiornamento periodico a cura del sistema, con qualunque strumento")
    sub.add_argument("--ogni", type=int, default=1, choices=range(1, 24), metavar="ORE")
    sub.add_argument("--togli", action="store_true")

    add("stato", command_stato, "Dove sono i dati, ultima raccolta, impostazioni")

    sub = add("imposta", command_imposta, "Cambia un'impostazione generale")
    sub.add_argument("chiave")
    sub.add_argument("valore")

    sub = add("commessa", command_commessa, "Crea o modifica una commessa")
    sub.add_argument("nome")
    sub.add_argument("--cliente")
    sub.add_argument("--stato", choices=STATES)
    sub.add_argument("--scadenza", type=parse_day)
    sub.add_argument("--criterio", choices=pricing.CRITERIA, help="da cosa nasce il prezzo")
    sub.add_argument("--prezzo", type=parse_number, help="prezzo concordato per le consegne")
    sub.add_argument("--senza-prezzo", action="store_true", help="torna al valore delle consegne")
    sub.add_argument("--tariffa", type=parse_number)
    sub.add_argument("--ore-previste", type=parse_number, help="ore che prevedi di dedicarci")
    sub.add_argument("--revisioni-incluse", type=int)
    sub.add_argument("--interna", help="sì o no: una commessa interna non si fattura")
    sub.add_argument("--ritenuta", help="sì o no: il cliente trattiene la ritenuta d'acconto")
    sub.add_argument("--cartella", action="append", help="si può ripetere")
    sub.add_argument("--parola", action="append", help="parola nel titolo della chat; si può ripetere")
    sub.add_argument("--studio", help="intestazione diversa da quella generale")
    sub.add_argument("--recapiti", help="righe separate da |")
    sub.add_argument("--logo", help="file del logo, oppure no")
    sub.add_argument("--elimina", action="store_true")

    sub = add("lavoro", command_lavoro, "Cosa è stato prodotto: cartelle, versioni, documenti, richieste")
    sub.add_argument("commessa")
    sub.add_argument("--richieste", action="store_true", help="anche le richieste fatte all'IA")
    sub.add_argument("--json", action="store_true")
    with_period(sub)

    sub = add("prodotto", command_prodotto, "Mostra o imposta la scheda del prodotto")
    sub.add_argument("commessa")
    sub.add_argument("--da", help="file JSON con la scheda completa")
    sub.add_argument("--json", action="store_true")

    sub = add("consegna", command_consegna, "Aggiunge, aggiorna o toglie una consegna")
    sub.add_argument("commessa")
    sub.add_argument("nome")
    sub.add_argument("--dettaglio")
    sub.add_argument("--quantita", type=parse_number)
    sub.add_argument("--um", help="unità di misura: a corpo, n., m², tavole, pagine…")
    sub.add_argument("--prezzo", type=parse_number, help="prezzo unitario")
    sub.add_argument("--ore-riferimento", type=parse_number, help="ore che un lavoro così richiede di norma")
    sub.add_argument("--motivo", help="perché vale questo prezzo: resta nella scheda interna")
    sub.add_argument("--stato", choices=product.STATES)
    sub.add_argument("--data", type=parse_day, help="giorno della consegna")
    sub.add_argument("--togli", action="store_true")

    sub = add("attivita", command_attivita, "Quanto su ciascuna attività di una commessa")
    sub.add_argument("commessa", nargs="?")
    sub.add_argument("--json", action="store_true")
    sub.add_argument("--rinomina", nargs=2, metavar=("DA", "A"), help="se il nome esiste già le unisce")
    sub.add_argument("--sposta", nargs=2, metavar=("ATTIVITA", "COMMESSA"), help="la porta su un'altra commessa")
    with_period(sub)

    sub = add("analisi", command_analisi, "Capisce ora le richieste non ancora attribuite")
    sub.add_argument("--domanda", action="store_true", help="stampa il materiale, perché lo legga l'IA in uso")
    sub.add_argument("--risposta", metavar="FILE", help="registra la risposta alla domanda")
    with_frozen(sub)

    sub = add("proposte", command_proposte, "Cosa aspetta una conferma")
    sub.add_argument("--json", action="store_true")

    sub = add("conferma", command_conferma, "Accetta una o più proposte")
    sub.add_argument("numeri", nargs="+", help="numeri delle proposte, oppure tutte")

    sub = add("scarta", command_scarta, "Rifiuta una o più proposte")
    sub.add_argument("numeri", nargs="+", help="numeri delle proposte, oppure tutte")

    sub = add("listino", command_listino, "Prezzi già applicati alle consegne")
    sub.add_argument("--cerca")

    sub = add("cruscotto", command_cruscotto, "Pagina con tutte le commesse, giorno per giorno")
    sub.add_argument("--apri", action="store_true", help="la apre nel browser")
    sub.add_argument("--uscita", help="file o cartella in cui salvarne una copia")
    with_frozen(sub)

    sub = add("riepilogo", command_riepilogo, "Ore, spese e importi per commessa")
    sub.add_argument("--commessa")
    sub.add_argument("--json", action="store_true")
    with_period(sub)

    sub = add("giornate", command_giornate, "Ore giorno per giorno")
    sub.add_argument("--commessa")
    with_period(sub)

    sub = add("sessioni", command_sessioni, "Elenco delle sessioni raccolte")
    sub.add_argument("--commessa")
    sub.add_argument("--senza-commessa", action="store_true")
    with_period(sub)

    sub = add("assegna", command_assegna, "Sposta sessioni su una commessa o ne cambia il tipo")
    sub.add_argument("sessione", nargs="+")
    sub.add_argument("--commessa")
    sub.add_argument("--attivita")
    sub.add_argument("--tipo", choices=hr.KINDS)

    sub = add("registra", command_registra, "Aggiunge ore svolte senza IA")
    sub.add_argument("commessa")
    sub.add_argument("ore", type=parse_hours, help="1,5 oppure 1:30 oppure 45m")
    sub.add_argument("--data", type=parse_day, default=date.today())
    sub.add_argument("--attivita")
    sub.add_argument("--nota")
    sub.add_argument("--tipo", choices=hr.KINDS)

    sub = add("spesa", command_spesa, "Aggiunge una spesa")
    sub.add_argument("commessa")
    sub.add_argument("importo", type=parse_number)
    sub.add_argument("descrizione")
    sub.add_argument("--data", type=parse_day, default=date.today())
    sub.add_argument("--non-addebitare", action="store_true")

    sub = add("voci", command_voci, "Voci inserite a mano: ore, spese, revisioni, fatture")
    sub.add_argument("--commessa")

    sub = add("elimina", command_elimina, "Elimina una voce inserita a mano")
    sub.add_argument("voce", type=int)

    sub = add("revisione", command_revisione, "Apre o chiude un giro di revisione chiesto dal cliente")
    sub.add_argument("commessa")
    sub.add_argument("--nota")
    sub.add_argument("--data", type=parse_day)
    sub.add_argument("--chiudi", action="store_true")

    sub = add("descrivi", command_descrivi, "Testo di una giornata nel rendiconto")
    sub.add_argument("commessa")
    sub.add_argument("data", type=parse_day)
    sub.add_argument("testo", nargs="?", default="")

    sub = add("prezzo", command_prezzo, "Quanto chiedere, secondo ciascun criterio")
    sub.add_argument("commessa")
    sub.add_argument("--json", action="store_true")
    with_frozen(sub)

    def with_document(sub) -> None:
        sub.add_argument("--con-prezzi", action="store_true", help="mostra l'importo di ogni consegna")
        sub.add_argument("--uscita", help="cartella in cui salvare")

    sub = add("offerta", command_offerta, "Offerta per il cliente, prima del lavoro")
    sub.add_argument("commessa")
    sub.add_argument("--validita", type=int, default=30, help="giorni")
    with_document(sub)
    with_frozen(sub)

    sub = add("rendiconto", command_rendiconto, "Documento per il cliente a lavoro svolto, o scheda interna")
    sub.add_argument("commessa")
    sub.add_argument("--interno", action="store_true")
    sub.add_argument("--con-ore", action="store_true", help="mostra le giornate anche con il criterio del prodotto")
    sub.add_argument("--tutto", action="store_true", help="anche le ore già fatturate")
    with_document(sub)
    with_period(sub)

    sub = add("fattura", command_fattura, "Prospetto con cassa, IVA e ritenuta")
    sub.add_argument("commessa")
    sub.add_argument("--importo", type=parse_number, help="compenso deciso da te, al posto di quello calcolato")
    sub.add_argument("--spese", type=parse_number, default=0.0)
    sub.add_argument("--al", type=parse_day)
    sub.add_argument("--json", action="store_true")
    with_frozen(sub)

    sub = add("fatturato", command_fatturato, "Segna una fattura emessa")
    sub.add_argument("commessa")
    sub.add_argument("importo", type=parse_number, help="compenso e spese, senza cassa e IVA")
    sub.add_argument("--numero")
    sub.add_argument("--data", type=parse_day, default=date.today())
    sub.add_argument("--fino-a", type=parse_day, help="ultimo giorno coperto")

    sub = add("importa", command_importa, "Importa le chat esportate da claude.ai o ChatGPT")
    sub.add_argument("file")

    sub = add("evento", command_evento, "Per gli hook di altri strumenti")
    sub.add_argument("tipo", choices=("utente", "ia"))
    sub.add_argument("--strumento", required=True)
    sub.add_argument("--sessione")
    sub.add_argument("--cartella")
    return parser


def main(arguments: list | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    options = build_parser().parse_args(arguments)
    try:
        options.function(options)
    except GestionaleError as error:
        print(f"Errore: {error}", file=sys.stderr)
        return 1
    except BrokenPipeError:
        # Chi leggeva l'uscita ne voleva solo l'inizio, per esempio con `head`.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    quiet = ("evento", "cruscotto", "stato", "automatico", "lavora", "attiva")
    if options.comando not in quiet and not getattr(options, "silenzioso", False):
        refresh_dashboard()
    return 0


if __name__ == "__main__":
    sys.exit(main())
