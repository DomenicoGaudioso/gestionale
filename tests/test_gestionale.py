"""Collaudo con casi calcolati a mano. Si lancia con: python -m unittest discover tests"""

import ast
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills" / "gestionale" / "scripts"))

import gestionale  # noqa: E402
from core import (  # noqa: E402
    analysis,
    attribution,
    automation,
    branding,
    dashboard,
    i18n,
    limits,
    names,
    pricing,
    product,
    storage,
    team,
    tokens,
)
from core import hours as hr  # noqa: E402
from core.adapters import (  # noqa: E402
    _chat_export,
    claude_code,
    codex,
    copilot,
    gemini_cli,
    kimi_code,
    opencode,
    qwen_code,
)
from core.adapters.base import MINUTE, build_turns, normalize_path, to_ms  # noqa: E402

# I casi di questo file sono scritti in italiano; le altre lingue hanno i loro.
os.environ["GESTIONALE_LINGUA"] = "it"
i18n.use("it")

HUMAN = "human"
ACTIVITY = "activity"
AUTOMATIC = "automatic"


def at(hour, minute=0, day=10):
    """Istante locale: i test valgono in qualsiasi fuso orario."""
    return int(datetime(2026, 11, day, hour, minute).timestamp() * 1000)


def iso(hour, minute=0, second=0, day=10):
    moment = datetime(2026, 11, day, hour, minute, second).astimezone(timezone.utc)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.000Z")


def config(**changes):
    result = json.loads(json.dumps(storage.DEFAULT_CONFIG))
    result.update({"arrotonda_min": 0, "tariffa": 50.0})
    result.update(changes)
    return result


def entries():
    return json.loads(json.dumps(storage.DEFAULT_ENTRIES))


def session(project, events, tool="Claude Code"):
    folder = f"/lavori/clienti/{project}"
    return {
        "strumento": tool,
        "cartella": folder,
        "radice": folder,
        "titolo": "",
        "prima_richiesta": "",
        "turni": build_turns(events),
    }


def days_of(sessions, settings=None, manual=None):
    store = {"sessioni": sessions}
    return hr.build_days(store, manual or entries(), settings or config())


def minutes(days, project=None):
    return round(sum(item.total_ms for item in days if project in (None, item.project)) / MINUTE, 3)


class Presence(unittest.TestCase):
    def test_single_request(self):
        # 2 min per scrivere + 5 di risposta + 2 per leggere
        events = [(at(10), HUMAN, "", 0), (at(10, 5), ACTIVITY, "", 0)]
        self.assertEqual(minutes(days_of({"a": session("CAP", events)})), 9)

    def test_short_pause_counts_and_long_pause_does_not(self):
        events = [
            (at(10), HUMAN, "", 0),
            (at(10, 5), ACTIVITY, "", 0),
            (at(10, 15), HUMAN, "", 0),  # 10 min di lettura e prova: contano
            (at(10, 18), ACTIVITY, "", 0),
            (at(12), HUMAN, "", 0),  # 102 min di pausa: non contano
            (at(12, 1), ACTIVITY, "", 0),
        ]
        # 2 + 18 + 2 e poi 2 + 1 + 2
        self.assertEqual(minutes(days_of({"a": session("CAP", events)})), 27)

    def test_machine_running_alone_is_not_human_time(self):
        events = [(at(10), HUMAN, "", 0)]
        for minute in range(5, 65, 5):
            events.append((at(10) + minute * MINUTE, ACTIVITY, "", 0))
        days = days_of({"a": session("CAP", events)})
        self.assertEqual(minutes(days), 12)  # 2 per scrivere + 10 di presidio
        self.assertEqual(days[0].machine_ms / MINUTE, 50)

    def test_the_computer_also_works_while_the_ai_is_alone(self):
        events = [(at(10), HUMAN, "", 0)]
        for minute in range(5, 65, 5):
            events.append((at(10) + minute * MINUTE, ACTIVITY, "", 0))
        day = days_of({"a": session("CAP", events)})[0]
        self.assertEqual(day.pc_ms / MINUTE, 62)  # 2 per scrivere + 60 di lavoro dell'IA

    def test_one_computer_shared_by_two_jobs_counts_once(self):
        events = [(at(10), HUMAN, "", 0), (at(10, 30), ACTIVITY, "", 0)]
        store = {"a": session("CAP", events), "b": session("Muro", [(at(10), HUMAN, "", 0), (at(10, 30), ACTIVITY, "", 0)], tool="Codex")}
        days = days_of(store)
        self.assertEqual(len(days), 2)
        # 30 minuti dell'IA: un turno fermo oltre la pausa massima conta solo la parte attiva.
        used = sum(day.pc_ms for day in days)
        self.assertEqual(days[0].pc_ms, days[1].pc_ms)
        self.assertEqual(used, days_of({"a": store["a"]})[0].pc_ms)

    def test_waiting_for_a_permission_is_not_machine_time(self):
        events = [(at(10), HUMAN, "", 0), (at(10, 1), ACTIVITY, "", 0), (at(13), ACTIVITY, "", 0)]
        turn = build_turns(events)[0]
        self.assertEqual(turn[2], MINUTE)

    def test_automatic_session_has_no_human_time(self):
        events = [(at(3), AUTOMATIC, "", 0), (at(3, 8), ACTIVITY, "", 0)]
        days = days_of({"a": session("CAP", events)})
        self.assertEqual(minutes(days), 0)
        self.assertEqual(days[0].prompts, 0)
        self.assertEqual(days[0].machine_ms / MINUTE, 8)

    def test_parallel_sessions_share_the_clock(self):
        events = [(at(10), HUMAN, "", 0), (at(10, 6), ACTIVITY, "", 0)]
        days = days_of({"a": session("CAP", events), "b": session("Muro", events, "Codex")})
        self.assertEqual(minutes(days), 10)
        self.assertEqual(minutes(days, "CAP"), 5)
        self.assertEqual(minutes(days, "Muro"), 5)

    def test_parallel_sessions_on_one_project_do_not_double(self):
        events = [(at(10), HUMAN, "", 0), (at(10, 6), ACTIVITY, "", 0)]
        later = [(at(10, 3), HUMAN, "", 0), (at(10, 9), ACTIVITY, "", 0)]
        days = days_of({"a": session("CAP", events), "b": session("CAP", later)})
        self.assertEqual(minutes(days), 13)  # dalle 9:58 alle 10:11

    def test_midnight_splits_the_day(self):
        events = [(at(23, 58), HUMAN, "", 0), (at(23, 58) + 4 * MINUTE, ACTIVITY, "", 0)]
        days = days_of({"a": session("CAP", events)})
        self.assertEqual([(item.day.day, item.total_ms / MINUTE) for item in days], [(10, 4), (11, 4)])

    def test_resumed_copy_counts_once(self):
        events = [(at(10), HUMAN, "", 0), (at(10, 5), ACTIVITY, "", 0)]
        days = days_of({"a": session("CAP", events), "copia": session("CAP", events)})
        self.assertEqual(minutes(days), 9)
        self.assertEqual(sum(item.prompts for item in days), 1)

    def test_rounding(self):
        quarter = config(arrotonda_min=15)
        self.assertEqual(hr.round_hours(52 * MINUTE, quarter), 0.75)
        self.assertEqual(hr.round_hours(53 * MINUTE, quarter), 1.0)
        self.assertEqual(hr.round_hours(5 * MINUTE, quarter), 0.0)


class Projects(unittest.TestCase):
    def test_windows_folders(self):
        settings = config(progetti={"CAP Ponte": {"cartelle": ["C:\\Lavori\\CAP"]}})
        record = {"radice": "c:/lavori/cap", "cartella": "C:\\Lavori\\CAP\\src"}
        self.assertEqual(attribution.project_of("x", record, settings, {}), "CAP Ponte")
        other = {"radice": "C:\\Lavori\\CAPANNONE", "cartella": "C:\\Lavori\\CAPANNONE"}
        self.assertEqual(attribution.project_of("x", other, settings, {}), "CAPANNONE")

    def test_home_folder_is_not_a_project(self):
        for folder in ("C:\\Users\\mario", "/home/mario", "C:\\", ""):
            record = {"radice": folder, "cartella": folder}
            self.assertEqual(attribution.project_of("x", record, config(), {}), attribution.UNASSIGNED)

    def test_keyword_and_override(self):
        settings = config(progetti={"Ponte Esempio": {"parole": ["esempio"]}})
        record = {"titolo": "Soletta ponte esempio"}
        self.assertEqual(attribution.project_of("x", record, settings, {}), "Ponte Esempio")
        self.assertEqual(attribution.project_of("x", record, settings, {"x": {"progetto": "Altro"}}), "Altro")

    def test_normalize_path(self):
        self.assertEqual(normalize_path("C:\\Lavori\\CAP\\"), "c:/lavori/cap")


def item(name, **changes):
    return product.clean_item({"nome": name, **changes})


class Prices(unittest.TestCase):
    def manual(self, *rows):
        """Ore a mano: (ore, tipo, giorno, revisione)."""
        manual = entries()
        for hours, kind, day, revision in rows:
            manual["ore"].append(
                {"data": f"2026-11-{day}", "progetto": "CAP", "ore": hours, "tipo": kind, "revisione": revision, "nota": ""}
            )
        return manual

    def statement(self, manual, settings):
        return pricing.statement(days_of({}, settings, manual), manual, settings, "CAP", None, None)

    def test_three_criteria(self):
        manual = self.manual((10, "lavoro", 10, 0), (2, "extra", 11, 0))
        manual["prodotti"]["CAP"] = {"consegne": [item("Calcolo", prezzo=900), item("Tavole", quantita=3, prezzo=200)]}
        totals = {}
        for criterion in pricing.CRITERIA:
            settings = config(progetti={"CAP": {"criterio": criterion}})
            totals[criterion] = self.statement(manual, settings)["totale"]
        # 12 ore × 50; 900 + 600; 1500 + 2 ore × 50
        self.assertEqual(totals, {"ore": 600, "prodotto": 1500, "entrambi": 1600})

    def test_advice_compares_every_criterion(self):
        manual = self.manual((10, "lavoro", 10, 0), (2, "extra", 11, 0))
        manual["prodotti"]["CAP"] = {"consegne": [item("Calcolo", prezzo=1500)], "beneficio_annuo": 9600}
        settings = config(progetti={"CAP": {"criterio": "entrambi"}})
        result = pricing.advice(days_of({}, settings, manual), manual, settings, "CAP")
        self.assertEqual((result["secondo_le_ore"], result["secondo_il_prodotto"], result["entrambi"]), (600, 1500, 1600))
        self.assertEqual(result["proposto"], 1600)
        self.assertEqual(result["soglia_interna"], 600)
        self.assertEqual(result["mesi_di_rientro"], 2)
        self.assertAlmostEqual(result["resa_oraria"], 1600 / 12)

    def test_product_without_prices_is_not_zero(self):
        manual = self.manual((10, "lavoro", 10, 0))
        manual["prodotti"]["CAP"] = {"consegne": [item("Calcolo")]}
        settings = config(progetti={"CAP": {"criterio": "prodotto"}})
        result = pricing.advice(days_of({}, settings, manual), manual, settings, "CAP")
        self.assertIsNone(result["proposto"])
        self.assertEqual(result["valutazione"]["senza_prezzo"], ["Calcolo"])

    def test_valuation(self):
        card = product.clean(
            {
                "consegne": [
                    {"nome": "Relazione", "prezzo": 500},
                    {"nome": "Tavole", "quantita": 2, "um": "tavole", "ore_riferimento": 3},
                ],
                "adeguamenti": [{"motivo": "Urgenza", "percentuale": 10}, {"motivo": "Cliente abituale", "percentuale": -5}],
            }
        )
        value = product.valuation(card, 50)
        self.assertEqual(value["subtotale"], 800)  # 500 + 2 × 3 h × 50
        self.assertEqual(value["totale"], 840)  # +80 −40

    def test_agreed_price_is_spread_on_deliverables(self):
        rows = product.valuation(product.clean({"consegne": [{"nome": "A", "prezzo": 100}, {"nome": "B", "prezzo": 200}]}), 50)
        amounts = product.spread(rows["consegne"], 1000)
        self.assertEqual(amounts, [333.33, 666.67])
        self.assertEqual(sum(amounts), 1000)

    def test_card_errors_are_explained(self):
        for wrong in (
            {"consegna": []},
            {"consegne": [{"titolo": "x"}]},
            {"consegne": [{"nome": "x", "prezzo": "mille"}]},
            {"consegne": [{"nome": "x", "stato": "fatta"}]},
            {"consegne": [{"nome": "x"}, {"nome": "X"}]},
            {"adeguamenti": [{"motivo": "Urgenza"}]},
        ):
            with self.assertRaises(storage.GestionaleError):
                product.clean(wrong)

    def test_revisions_beyond_those_included(self):
        manual = self.manual((10, "lavoro", 10, 0), (2, "revisione", 12, 1), (3, "revisione", 12, 2))
        settings = config(progetti={"CAP": {"criterio": "prodotto", "prezzo": 1000, "revisioni_incluse": 1}})
        result = self.statement(manual, settings)
        self.assertEqual((result["extra_revisioni"], result["totale"]), (150, 1150))
        manual["fatture"].append({"progetto": "CAP", "importo": 400, "fino_a": "2026-11-11"})
        pending = pricing.to_invoice(days_of({}, settings, manual), manual, settings, "CAP")
        self.assertEqual(pending["da_fatturare"], 750)

    def test_hours_after_the_last_invoice(self):
        manual = self.manual((10, "lavoro", 10, 0), (4, "lavoro", 20, 0))
        manual["fatture"].append({"progetto": "CAP", "importo": 500, "fino_a": "2026-11-15"})
        pending = pricing.to_invoice(days_of({}, config(), manual), manual, config(), "CAP")
        self.assertEqual(pending["da_fatturare"], 200)

    def test_fixes_are_logged_but_not_billed(self):
        result = self.statement(self.manual((10, "correzione", 10, 0)), config())
        self.assertEqual((result["totale"], result["ore_escluse"], result["ore_misurate"]), (0, 10, 10))

    def test_subscription_is_shared_by_hours(self):
        one = [(at(10), HUMAN, "", 0), (at(10, 5), ACTIVITY, "", 0)]
        three = [(at(15), HUMAN, "", 0), (at(15, 8), ACTIVITY, "", 0), (at(15, 23), HUMAN, "", 0)]
        # 9 minuti su CAP, 2 + 23 + 2 = 27 su Muro: un quarto e tre quarti
        days = days_of({"a": session("CAP", one), "b": session("Muro", three)})
        settings = config(abbonamenti_mensili=100.0)
        if (date.today().year, date.today().month) == (2026, 11):
            self.skipTest("il mese in corso si ripartisce in proporzione ai giorni")
        self.assertEqual(pricing.ai_share(days, settings, "CAP", None, None), 25)
        self.assertEqual(pricing.ai_share(days, settings, "Muro", None, None), 75)

    def test_invoice_ordinary(self):
        settings = config(regime="ordinario", cassa="Inarcassa")
        lines = dict(pricing.invoice_lines(settings, {"ritenuta": True}, 5000, 0))
        self.assertEqual(lines["Contributo integrativo Inarcassa 4%"], 200)
        self.assertEqual(lines["Totale fattura"], 6344)
        self.assertEqual(lines["Netto a pagare"], 5344)

    def test_invoice_expenses_have_no_withholding(self):
        settings = config(regime="ordinario", cassa="Inarcassa")
        lines = dict(pricing.invoice_lines(settings, {"ritenuta": True}, 1000, 100))
        self.assertEqual(lines["Imponibile IVA"], 1144)
        self.assertEqual(lines["Ritenuta d'acconto 20%"], -200)
        self.assertEqual(lines["Netto a pagare"], 1195.68)

    def test_invoice_other_funds(self):
        settings = config(regime="ordinario", cassa="Cassa Geometri", aliquota_cassa=0.05)
        lines = dict(pricing.invoice_lines(settings, {"ritenuta": False}, 1000, 0))
        self.assertEqual(lines["Contributo integrativo Cassa Geometri 5%"], 50)
        self.assertEqual(lines["Netto a pagare"], 1281)

    def test_invoice_inps(self):
        settings = config(regime="ordinario", cassa="inps")
        lines = dict(pricing.invoice_lines(settings, {"ritenuta": True}, 1000, 0))
        self.assertEqual(lines["Ritenuta d'acconto 20%"], -208)
        self.assertEqual(lines["Netto a pagare"], 1060.8)

    def test_invoice_flat_rate(self):
        settings = config(regime="forfettario", cassa="Inarcassa")
        lines = dict(pricing.invoice_lines(settings, {"ritenuta": True}, 1500, 0))
        self.assertEqual(lines["Netto a pagare"], 1562)
        small = dict(pricing.invoice_lines(settings, {"ritenuta": True}, 50, 0))
        self.assertNotIn("Imposta di bollo", small)


def turn(minute, text="", files=(), branch="", hour=10):
    """Una richiesta con la risposta un minuto dopo, e gli indizi che lascia."""
    start = at(hour, minute)
    hints = {key: value for key, value in (("t", text), ("f", list(files)), ("r", branch)) if value}
    return [start, start + MINUTE, MINUTE, 0, 1, hints]


def work(project, *turns, tool="Claude Code", title=""):
    folder = f"/lavori/clienti/{project}" if project else "/home/mario"
    return {"strumento": tool, "cartella": folder, "radice": folder, "titolo": title, "prima_richiesta": "", "turni": list(turns)}


class Activities(unittest.TestCase):
    """Più attività nella stessa sessione, riconosciute richiesta per richiesta."""

    def areas(self, *turns, title=""):
        return attribution.infer(work("Sito", *turns, title=title))

    def test_files_tell_the_activity(self):
        base = "/lavori/clienti/Sito"
        found = self.areas(
            turn(0, files=[f"{base}/src/contatti/form.py"]),
            turn(5),  # senza indizi: segue la precedente
            turn(10, files=[f"{base}/carrello.py", f"{base}/tests/test_carrello.py", f"{base}/README.md"]),
        )
        self.assertEqual(found, ["Contatti", "Contatti", "Carrello"])

    def test_first_request_follows_the_next_one(self):
        self.assertEqual(self.areas(turn(0, "ciao"), turn(5, files=["relazione_calcolo.md"])), ["Relazione calcolo"] * 2)

    def test_branch_and_ticket(self):
        self.assertEqual(self.areas(turn(0, branch="funzione/pagina-contatti")), ["Pagina contatti"])
        self.assertEqual(self.areas(turn(0, "sistema il #42", branch="main")), ["Ticket #42"])
        self.assertEqual(self.areas(turn(0, "verifica secondo UNI-11104"), title="Muro"), ["Muro"])
        self.assertEqual(self.areas(turn(0, branch="a1b2c3d4e5")), [attribution.GENERIC])

    def test_files_outside_the_project_say_nothing(self):
        self.assertEqual(self.areas(turn(0, files=["/tmp/prova.py"])), [attribution.GENERIC])

    def test_hours_are_split_between_activities(self):
        base = "/lavori/clienti/Sito"
        record = work("Sito", turn(0, files=[f"{base}/contatti.py"]), turn(40, files=[f"{base}/carrello.py"]))
        days = days_of({"a": record})
        rows = {row["nome"]: round(row["ore"] * 60) for row in hr.activity_totals(days, "Sito")}
        self.assertEqual(rows, {"Contatti": 5, "Carrello": 5})
        self.assertEqual(minutes(days), 10)

    def test_activities_always_add_up_to_the_project(self):
        base = "/lavori/clienti/Sito"
        turns = [turn(minute, files=[f"{base}/{name}.py"]) for minute, name in ((0, "a1x"), (4, "b1x"), (9, "a1x"), (30, "c1x"))]
        other = work("Sito", turn(2, files=[f"{base}/d1x.py"]), tool="Codex")
        days = days_of({"a": work("Sito", *turns), "b": other})
        total = sum(row["ore"] for row in hr.activity_totals(days, "Sito"))
        self.assertAlmostEqual(total * 60, minutes(days), places=2)

    def test_choices_of_the_user_win(self):
        record = work("Sito", turn(0, files=["contatti.py"]), turn(5, files=["contatti.py"]))
        manual = entries()
        manual["attribuzioni"]["a"] = {str(record["turni"][0][0]): {"a": "Modulo", "o": attribution.AUTO}}
        found = attribution.attribute("a", record, config(), manual)
        self.assertEqual([row[1] for row in found], ["Modulo", "Contatti"])
        manual["alias"]["Sito"] = {"modulo": {"a": "Pagina contatti"}, "contatti": {"a": "Contatti", "c": "Altro"}}
        found = attribution.attribute("a", record, config(), manual)
        self.assertEqual([row[:2] for row in found], [("Sito", "Pagina contatti"), ("Altro", "Contatti")])
        manual["sessioni"]["a"] = {"attivita": "Assistenza"}
        self.assertEqual([row[1] for row in attribution.attribute("a", record, config(), manual)], ["Assistenza"] * 2)

    def test_circular_renames_do_not_hang(self):
        manual = entries()
        manual["alias"]["Sito"] = {"a": {"a": "b"}, "b": {"a": "a"}}
        self.assertIn(attribution.follow_alias(manual, "Sito", "a")[1], ("a", "b"))


def recent(text="", files=(), branch="", days=1, minute=0):
    """Una richiesta di pochi giorni fa: l'analisi automatica non guarda il lavoro vecchio."""
    start = int((datetime.now() - timedelta(days=days, minutes=-minute)).timestamp() * 1000)
    return [start, start + MINUTE, MINUTE, 0, 1, turn(0, text, files, branch)[5]]


class Analysis(unittest.TestCase):
    """Il modello propone; il codice decide cosa accettare, e quando vale la pena di chiedere."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.patch = mock.patch.dict(os.environ, {"GESTIONALE_HOME": self.temporary.name})
        self.patch.start()
        self.store = {
            "sessioni": {
                "a": work(
                    "Muro",
                    recent("imposta il modello", ["modello_muro.py"]),
                    recent("scrivi la relazione, è per l'impresa Verdi entro il 20", ["relazione.docx"], minute=5),
                    recent("correggi la tabella", minute=10),
                ),
                "b": work("", recent("bozza del volantino", days=2)),
            }
        }
        self.entries = entries()
        self.batch = analysis.pending(self.store, self.entries, config())

    def tearDown(self):
        self.patch.stop()
        self.temporary.cleanup()

    def answer(self, **changes):
        result = {
            "names": {"1": "Relazione", "2": "Verifiche", "3": "Volantino"},
            "jobs": {"3": "Sagra"},
            "facts": [{"text": 1, "type": "client", "value": "Impresa Verdi"}],
        }
        result.update(changes)
        return result

    def test_only_what_is_new_is_asked(self):
        self.assertEqual([unit["indizio"] for unit in self.batch["nomi"]], ["Relazione", "Modello muro", attribution.GENERIC])
        self.assertEqual([item["testo"] for item in self.batch["testi"]], ["scrivi la relazione, è per l'impresa Verdi entro il 20"])
        question = analysis.build_question(self.batch, {"Muro": ["Tavole"]})
        self.assertIn("A Muro (Italiano): Tavole", question)
        self.assertIn("1 A Relazione | relazione.docx | scrivi la relazione", question)
        self.assertIn("3 - Varie | bozza del volantino", question)
        self.assertLess(len(analysis.INSTRUCTIONS) + len(question), 1800)  # circa 450 token

    def test_a_name_is_asked_once_and_lasts(self):
        counts = analysis.apply_answer(self.entries, self.batch, self.answer())
        self.assertEqual(counts, {"nomi": 3, "proposte": 1})
        # Lavoro nuovo sugli stessi file: riconosciuto senza chiedere più nulla.
        self.store["sessioni"]["c"] = work("Muro", recent("rivedi", ["relazione.docx"], days=0), tool="Codex")
        self.assertEqual(analysis.unnamed(self.store, self.entries, config()), [])
        days = days_of(self.store["sessioni"], manual=self.entries)
        found = {(day.project, name) for day in days for name in day.activities}
        self.assertEqual(found, {("Muro", "Relazione"), ("Muro", "Verifiche"), ("Sagra", "Volantino")})
        card = product.load(self.entries, "Muro")["consegne"][0]
        self.assertEqual((card["stato"], card["origine"], card["prezzo"]), ("in corso", "auto", None))

    def test_clear_clues_cost_nothing(self):
        store = {"sessioni": {"a": work("Sito", recent("x", branch="pagina-contatti"), recent("vedi #42"), recent("y", ["README.md"], days=3))}}
        self.assertEqual(analysis.pending(store, entries(), config()), {"nomi": [], "testi": []})

    def test_old_work_is_left_alone_unless_asked(self):
        store = {"sessioni": {"a": work("Muro", recent("x", ["vecchio.py"], days=90))}}
        self.assertEqual(analysis.unnamed(store, entries(), config()), [])
        self.assertEqual(len(analysis.unnamed(store, entries(), config(), everything=True)), 1)

    def test_signals_in_every_language(self):
        for text in (
            "il cliente è Rossi", "consegna entro venerdì", "ho speso 64 euro di stampe", "the client is Smith", "deliver it by Friday",
            "I paid $40 for prints", "le client veut un autre logo", "entrega antes del lunes", "Der Kunde heißt Müller", "o prazo é sexta",
        ):  # fmt: skip
            self.assertTrue(analysis.SIGNALS.search(text), text)
        for text in ("aggiungi la verifica a scorrimento", "fix the margin of the table", "ok procedi", "rendi il titolo più grande", "disegna due tavole"):
            self.assertIsNone(analysis.SIGNALS.search(text), text)

    def test_nonsense_is_dropped(self):
        answer = self.answer(
            names={"99": "x", "uno": "x", "1": 5, "2": "  "},
            jobs=["x"],
            internal=["x", 99],
            facts=[
                {"text": 1, "type": "delete", "value": "x"},
                {"text": 1, "type": "expense", "value": "senza importo"},
                {"text": 1, "type": "deadline", "date": "presto"},
                {"text": 7, "type": "client", "value": "x"},
                "testo",
            ],
        )
        self.assertEqual(analysis.apply_answer(self.entries, self.batch, answer), {"nomi": 0, "proposte": 0})
        self.assertEqual(analysis.apply_answer(self.entries, self.batch, {"names": [], "facts": {}}), {"nomi": 0, "proposte": 0})
        for text in ("niente", "[1]", "{rotto}"):
            with self.assertRaises(storage.GestionaleError):
                analysis.parse_answer(text)

    def test_the_model_never_overrides(self):
        self.entries["prodotti"]["Muro"] = {"consegne": [item("Relazione", prezzo=900, dettaglio="Mia", stato="consegnata")]}
        analysis.apply_answer(self.entries, self.batch, self.answer())
        card = product.load(self.entries, "Muro")["consegne"][0]
        self.assertEqual((card["dettaglio"], card["prezzo"], card["stato"]), ("Mia", 900, "consegnata"))

    def test_internal_work_is_not_shown_to_the_client(self):
        analysis.apply_answer(self.entries, self.batch, self.answer(internal=[2]))
        self.assertEqual([row["nome"] for row in product.load(self.entries, "Muro")["consegne"]], ["Relazione"])
        self.assertEqual(attribution.presentable("Muro", self.entries), {"Relazione", "Volantino"})

    def test_a_payment_is_proposed_and_recorded_once_confirmed(self):
        self.batch["testi"][0]["testo"] = "Rossi ha fatto il bonifico, 1.200 euro per la perizia"
        self.assertTrue(analysis.SIGNALS.search(self.batch["testi"][0]["testo"]))
        answer = {"facts": [{"text": 1, "type": "payment", "value": "1200 perizia"}, {"text": 1, "type": "payment", "value": "senza importo"}]}
        self.assertEqual(analysis.apply_answer(self.entries, self.batch, answer)["proposte"], 1)
        proposal = self.entries["proposte"][0]
        self.assertIn("Incasso di 1.200,00", analysis.describe_proposal(proposal))
        self.assertEqual(self.entries["incassi"], [])
        analysis.confirm(proposal, self.entries, config())
        self.assertEqual(self.entries["incassi"][0]["importo"], 1200)

    def test_discarded_proposals_do_not_come_back(self):
        analysis.apply_answer(self.entries, self.batch, self.answer())
        self.entries["proposte"][0]["stato"] = "scartata"
        self.assertEqual(analysis.apply_answer(self.entries, self.batch, self.answer())["proposte"], 0)

    def test_what_the_user_already_wrote_is_not_asked(self):
        analysis.apply_answer(self.entries, self.batch, self.answer())
        self.assertEqual(len(analysis.open_proposals(self.entries, config())), 1)
        known = config(progetti={"Muro": {"cliente": "Impresa Verdi S.r.l."}})
        self.assertEqual(analysis.open_proposals(self.entries, known), [])

    def test_confirm(self):
        today = date.today().isoformat()
        facts = [
            {"type": "client", "value": "Impresa Verdi"},
            {"type": "deadline", "date": "2027-11-20"},
            {"type": "expense", "value": "64,40 Stampe", "date": today},
            {"type": "revision", "value": "Cambiare il paramento", "date": date.fromtimestamp(self.batch["testi"][0]["inizio"] / 1000).isoformat()},
            {"type": "delivered", "value": "relazione", "date": today},
        ]
        analysis.apply_answer(self.entries, self.batch, self.answer(facts=[{"text": 1, **fact} for fact in facts]))
        settings = config()
        for proposal in analysis.open_proposals(self.entries, settings):
            analysis.confirm(proposal, self.entries, settings)
        self.assertEqual(settings["progetti"]["Muro"], {"cliente": "Impresa Verdi", "scadenza": "2027-11-20"})
        self.assertEqual((self.entries["spese"][0]["importo"], self.entries["spese"][0]["descrizione"]), (64.40, "Stampe"))
        states = {row["nome"]: row["stato"] for row in product.load(self.entries, "Muro")["consegne"]}
        self.assertEqual(states, {"Relazione": "consegnata", "Verifiche": "in corso"})
        days = days_of(self.store["sessioni"], settings, self.entries)
        self.assertEqual({day.project for day in days if day.kind == "revisione"}, {"Muro"})
        self.assertEqual(analysis.open_proposals(self.entries, settings), [])

    def test_expenses(self):
        self.assertEqual(analysis.parse_expense("1.200 euro Prove di carico"), (1200, "Prove di carico"))
        self.assertEqual(analysis.parse_expense("€ 64,40"), (64.40, "Spesa"))
        self.assertEqual(analysis.parse_expense("$40 prints"), (40, "prints"))
        self.assertIsNone(analysis.parse_expense("0 niente"))

    def test_at_most_once_a_day_and_never_for_nothing(self):
        now = datetime.now().timestamp()
        empty = {"nomi": [], "testi": []}
        self.assertFalse(analysis.due(empty))
        self.assertTrue(analysis.due(self.batch))
        fresh = {"nomi": [], "testi": [{"inizio": now * 1000}]}
        self.assertFalse(analysis.due(fresh))  # una cosa sola può aspettare domani
        self.assertTrue(analysis.due(fresh, now + 90_000))
        storage.write_state("analisi", {"ultima": now - 3600 * 10})
        self.assertFalse(analysis.due(self.batch))

    def test_monthly_limit(self):
        settings = config(token_al_mese=1000)
        with mock.patch.object(analysis, "find_program", lambda name: name), mock.patch.object(analysis, "ask", return_value=("{}", 1200)) as ask:
            analysis.run(self.store, self.entries, settings)
            self.assertEqual((analysis.spent(), ask.call_count), ({"token": 1200, "giri": 1}, 1))
            storage.write_state("analisi", {})
            analysis.run(self.store, self.entries, settings)
            self.assertEqual(ask.call_count, 1)  # tetto raggiunto: fermo fino al mese dopo
            analysis.run(self.store, self.entries, settings, force=True)
            self.assertEqual(ask.call_count, 2)  # se lo chiede l'utente, sì

    def test_tokens_declared_by_each_program(self):
        claude = {"result": "ciao", "usage": {"input_tokens": 10, "cache_read_input_tokens": 5, "output_tokens": 2}}
        self.assertEqual(analysis.read_output("claude", json.dumps(claude)), ("ciao", 17))
        lines = [
            {"type": "item.completed", "item": {"type": "error", "message": "avviso"}},
            {"type": "item.completed", "item": {"type": "agent_message", "text": "ciao"}},
            {"type": "turn.completed", "usage": {"input_tokens": 11, "output_tokens": 7}},
        ]
        self.assertEqual(analysis.read_output("codex", "\n".join(map(json.dumps, lines))), ("ciao", 18))
        gemini = {"response": "ciao", "stats": {"models": {"x": {"tokens": {"total": 18}}, "y": {"tokens": {"total": 2}}}}}
        self.assertEqual(analysis.read_output("gemini", json.dumps(gemini)), ("ciao", 20))
        self.assertEqual(analysis.read_output("claude", "errore"), ("", 0))

    def test_old_versions_get_a_simpler_command(self):
        calls = []

        def program(command, **options):
            calls.append((command, options["input"].decode()))
            good = "--effort" not in command and "--append-system-prompt-file" not in command
            output = json.dumps({"result": "{}"}) if good else ""
            return subprocess.CompletedProcess(command, 0 if good else 1, output.encode(), b"unknown option")

        with mock.patch.object(analysis, "find_program", lambda name: name), mock.patch.object(analysis.subprocess, "run", program):
            text, tokens = analysis.ask("claude", "domanda")
        self.assertEqual((text, len(calls)), ("{}", 3))
        self.assertGreater(tokens, 0)  # non dichiarati: stimati
        self.assertNotIn("You sort", calls[0][1])
        self.assertIn("You sort", calls[2][1])

    def test_errors_are_readable(self):
        wrong = '{\n  "error": {\n    "type": "Error",\n    "message": "Please set \\"GEMINI_API_KEY\\"",\n    "code": 41\n  }\n}'
        self.assertEqual(analysis._reason("gemini", "", wrong), 'Please set "GEMINI_API_KEY"')
        self.assertEqual(analysis._reason("codex", '{"type":"error","message":"usage limit reached"}', ""), "usage limit reached")
        self.assertEqual(analysis._reason("claude", '{"is_error":true,"result":"Please run /login"}', ""), "Please run /login")
        self.assertEqual(analysis._reason("claude", "", "prima\nultima riga"), "ultima riga")

    def test_settings_unknown_to_codex_are_dropped(self):
        calls = []

        def program(command, **_options):
            if "debug" in command:
                models = [{"slug": "grande", "visibility": "list", "priority": 1, "description": "Most capable"}]
                models.append({"slug": "piccolo", "visibility": "list", "priority": 8, "description": "Fast and affordable"})
                return subprocess.CompletedProcess(command, 0, json.dumps({"models": models}).encode(), b"")
            calls.append(command)
            if "features.goals=false" in command:
                return subprocess.CompletedProcess(command, 1, b"", b"Error: unknown configuration field `features.goals` for -c")
            line = {"type": "item.completed", "item": {"type": "agent_message", "text": "{}"}}
            return subprocess.CompletedProcess(command, 0, json.dumps(line).encode(), b"")

        with mock.patch.object(analysis, "find_program", lambda name: name), mock.patch.object(analysis.subprocess, "run", program):
            analysis.ask("codex", "domanda")
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(calls[0]) - len(calls[1]), 2)
        self.assertIn("catalogo-codex.json", " ".join(calls[1]))
        self.assertIn("piccolo", calls[1])
        self.assertIn("features.hooks=false", calls[1])

    def test_environment_cannot_start_itself_again(self):
        with mock.patch.dict(os.environ, {"CLAUDECODE": "1", "CLAUDE_CODE_SSE_PORT": "1", "CLAUDE_CODE_USE_BEDROCK": "1"}):
            environment = analysis.clean_environment()
        self.assertNotIn("CLAUDECODE", environment)
        self.assertNotIn("CLAUDE_CODE_SSE_PORT", environment)
        self.assertEqual((environment["CLAUDE_CODE_USE_BEDROCK"], environment[analysis.GUARD]), ("1", "1"))
        with mock.patch.dict(os.environ, {analysis.GUARD: "1"}):
            self.assertTrue(automation.disabled())


class Adapters(unittest.TestCase):
    """Stessa struttura dei registri scritti da Claude Code 2.1.352, Codex 0.179.0 e Gemini CLI 0.74.1."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.folder = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def write(self, name, records):
        path = self.folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(json.dumps(record, separators=(",", ":")) for record in records), encoding="utf-8")
        return path

    def test_claude_code(self):
        common = {"isSidechain": False, "cwd": "/lavori/clienti/CAP", "entrypoint": "cli"}
        human = {"origin": {"kind": "human"}, "promptSource": "typed"}
        usage = {"input_tokens": 2, "cache_creation_input_tokens": 100, "cache_read_input_tokens": 900, "output_tokens": 1}
        reply = {"id": "m1", "role": "assistant", "content": [], "usage": usage}
        complete = {**reply, "usage": {**usage, "output_tokens": 7}}
        inner = {"id": "m2", "role": "assistant", "content": [], "usage": {"input_tokens": 10, "output_tokens": 5}}
        result = [{"type": "tool_result", "content": "ok"}]
        path = self.write(
            "s1.jsonl",
            [
                {"type": "mode", "mode": "normal"},
                {"type": "user", "timestamp": iso(10), "message": {"role": "user", "content": "verifica"}, **human, **common},
                {"type": "assistant", "timestamp": iso(10, 1), "message": reply, **common},
                {"type": "assistant", "timestamp": iso(10, 2), "message": complete, **common},
                {"type": "user", "timestamp": iso(10, 3), "message": {"role": "user", "content": result}, "toolUseResult": {}, **common},
                {"type": "user", "timestamp": iso(10, 3), "message": {"role": "user", "content": "x"}, **{**common, "isSidechain": True}},
                {"type": "assistant", "timestamp": iso(10, 9), "message": inner, **{**common, "isSidechain": True}},
                {"type": "user", "timestamp": iso(10, 20), "message": {"role": "user", "content": "<task-notification>"}, **common},
                {"type": "user", "timestamp": iso(10, 30), "message": {"role": "user", "content": "nota"}, "isMeta": True, **common},
                {"type": "user", "timestamp": iso(11), "message": {"role": "user", "content": "senza origine"}, **common},
                {"type": "ai-title", "aiTitle": "Verifica CAP"},
            ],
        )
        agent = {"id": "a1", "usage": {"cache_read_input_tokens": 50, "output_tokens": 3}}
        self.write(
            "s1/subagents/agent-x.jsonl",
            [
                {"type": "user", "timestamp": iso(10, 1), "isSidechain": True, "message": {"role": "user", "content": "cerca"}},
                {"type": "assistant", "timestamp": iso(10, 8), "isSidechain": True, "message": agent},
                {"type": "assistant", "timestamp": iso(10, 8), "isSidechain": True, "message": agent},
            ],
        )
        record = claude_code.read_file(path)[0]
        self.assertEqual([turn[4] for turn in record.turns], [1, 0, 1])
        # Una risposta su più righe conta una volta, la più completa. Gli agenti secondari aggiungono token, non tempo.
        self.assertEqual(record.turns[0][1:4], [to_ms(iso(10, 3)), 3 * MINUTE, [112, 950, 15]])
        self.assertEqual(record.turns[1][3], 0)
        self.assertEqual(record.title, "Verifica CAP")
        self.assertEqual(record.cwd, "/lavori/clienti/CAP")

    def test_claude_code_script(self):
        path = self.write(
            "s2.jsonl",
            [
                {
                    "type": "user",
                    "timestamp": iso(10),
                    "message": {"role": "user", "content": "da script"},
                    "promptSource": "sdk",
                    "entrypoint": "sdk-cli",
                    "cwd": "/lavori/clienti/CAP",
                }
            ],
        )
        self.assertEqual(claude_code.read_file(path)[0].turns[0][4], 0)

    def codex_lines(self, originator="codex-tui", trigger="user"):
        def event(when, payload):
            return {"timestamp": when, "type": "event_msg", "payload": payload}

        item = {"type": "UserMessage", "content": [{"type": "text", "text": "verifica"}]}
        usage = {"last_token_usage": {"input_tokens": 50, "cached_input_tokens": 40, "output_tokens": 9}, "total_token_usage": {"total_tokens": 59}}
        ends = to_ms(iso(10, day=14)) // 1000
        limits = {"primary": {"used_percent": 80.0, "window_minutes": 300, "resets_at": 1}, "secondary": {"used_percent": 12.0, "window_minutes": 10080, "resets_at": ends}}
        return [
            {
                "timestamp": iso(10),
                "type": "session_meta",
                "payload": {"id": "cx1", "cwd": "/lavori/clienti/CAP", "originator": originator, "thread_source": "user"},
            },
            event(iso(10), {"type": "task_started", "turn_attribution": {"turn_trigger": trigger}}),
            event(iso(10), {"type": "item_completed", "item": item}),
            event(iso(10, 3), {"type": "token_count", "info": None, "rate_limits": {"primary": None, "secondary": None}}),
            event(iso(10, 4), {"type": "token_count", "info": usage, "rate_limits": limits}),
            event(iso(10, 4), {"type": "token_count", "info": usage, "rate_limits": limits}),
            event(iso(10, 5), {"type": "task_complete"}),
        ]

    def test_codex(self):
        path = self.write("rollout-a.jsonl", self.codex_lines())
        record = codex.read_file(path)[0]
        self.assertEqual(record.id, "cx1")
        self.assertEqual(record.turns, [[to_ms(iso(10)), to_ms(iso(10, 5)), 5 * MINUTE, [10, 40, 9], 1, {"t": "verifica"}]])
        # Del piano conta la finestra più lunga, non quella di cinque ore.
        self.assertEqual(record.to_dict()["limiti"], [[10080, 12.0, to_ms(iso(10, day=14)), to_ms(iso(10, 4))]])
        path = self.write("rollout-b.jsonl", self.codex_lines("codex_exec", "exec"))
        self.assertEqual(codex.read_file(path)[0].turns[0][4], 0)

    def test_codex_previous_format(self):
        lines = self.codex_lines()
        lines[2]["payload"] = {"type": "user_message", "message": "verifica"}
        path = self.write("rollout-c.jsonl", lines)
        self.assertEqual(codex.read_file(path)[0].turns[0][4], 1)

    def test_gemini(self):
        chat = [
            {"sessionId": "g1", "startTime": iso(10), "kind": "main"},
            {"id": "0", "timestamp": iso(9), "type": "user", "content": [{"text": "<session_context>"}]},
            {"id": "1", "timestamp": iso(10), "type": "user", "content": [{"text": "verifica"}]},
            {"id": "2", "timestamp": iso(10, 3), "type": "gemini", "content": "ok", "tokens": {"input": 30, "cached": 20, "output": 3, "thoughts": 1}},
            {"$set": {"summary": "Verifica soletta"}},
        ]
        path = self.write("CAP/chats/session-x.jsonl", chat)
        (self.folder / "CAP" / ".project_root").write_text("/lavori/clienti/CAP", encoding="utf-8")
        record = gemini_cli.read_file(path)[0]
        self.assertEqual((record.id, record.cwd, record.title), ("g1", "/lavori/clienti/CAP", "Verifica soletta"))
        self.assertEqual(record.turns, [[to_ms(iso(10)), to_ms(iso(10, 3)), 3 * MINUTE, [10, 20, 4], 1, {"t": "verifica"}]])
        (self.folder / "CAP" / "logs.json").write_text('[{"sessionId":"altra"}]', encoding="utf-8")
        self.assertEqual(gemini_cli.read_file(path)[0].turns[0][4], 0)

    def test_touched_files_are_hints(self):
        common = {"cwd": "/lavori/sito", "gitBranch": "funzione/contatti"}
        call = {"type": "tool_use", "name": "Edit", "input": {"file_path": "/lavori/sito/src/contatti/form.py"}}
        path = self.write(
            "s3.jsonl",
            [
                {"type": "user", "timestamp": iso(10), "message": {"role": "user", "content": "campo telefono"}, **common},
                {"type": "assistant", "timestamp": iso(10, 1), "message": {"role": "assistant", "content": [call]}, **common},
            ],
        )
        hints = claude_code.read_file(path)[0].turns[0][5]
        self.assertEqual(hints, {"t": "campo telefono", "f": ["/lavori/sito/src/contatti/form.py"], "r": "funzione/contatti"})

    def test_copilot(self):
        def lines(system):
            return [
                {"type": "session.start", "timestamp": iso(10), "data": {"sessionId": "cp1", "context": {"cwd": "/lavori/CAP"}}},
                {"type": "user.message", "timestamp": iso(10), "data": {"content": "verifica", "source": "user"}},
                {"type": "system.message", "timestamp": iso(10), "data": {"content": system}},
                {
                    "type": "tool.execution_start",
                    "timestamp": iso(10, 2),
                    "data": {"toolName": "create", "arguments": {"path": "/lavori/CAP/trave.md"}},
                },
                {"type": "assistant.message", "timestamp": iso(10, 3), "data": {"outputTokens": 5}},
                closing(4, 100, 60),
                closing(5, 150, 80),
                closing(6, 10, 0),
            ]

        def closing(minute, read, again):
            usage = {"inputTokens": read, "cacheReadTokens": again, "outputTokens": 5}
            return {"type": "session.shutdown", "timestamp": iso(10, minute), "data": {"modelMetrics": {"m": {"usage": usage}}}}

        record = copilot.read_file(self.write("cp1/events.jsonl", lines("You are Copilot.")))[0]
        self.assertEqual((record.id, record.cwd, record.turns[0][2:5]), ("cp1", "/lavori/CAP", [3 * MINUTE, [80, 80, 5], 1]))
        self.assertEqual(record.turns[0][5]["f"], ["/lavori/CAP/trave.md"])
        script = copilot.read_file(self.write("cp2/events.jsonl", lines("You run in non-interactive mode.")))[0]
        self.assertEqual(script.turns[0][4], 0)

    def test_qwen(self):
        def line(minute, kind, parts, **more):
            return {
                "sessionId": "q1",
                "timestamp": iso(10, minute),
                "type": kind,
                "cwd": "/lavori/CAP",
                "message": {"parts": parts},
                **more,
            }

        call = {"functionCall": {"name": "write_file", "args": {"file_path": "/lavori/CAP/trave.md"}}}
        path = self.write(
            "chats/q1.jsonl",
            [
                line(0, "user", [{"text": "verifica"}], provenance="real_user"),
                line(2, "assistant", [call], usageMetadata={"promptTokenCount": 20, "cachedContentTokenCount": 15, "candidatesTokenCount": 4, "totalTokenCount": 26}),
            ],
        )
        record = qwen_code.read_file(path)[0]
        self.assertEqual((record.id, record.cwd, record.turns[0][3:5]), ("q1", "/lavori/CAP", [[5, 15, 6], 1]))
        self.assertEqual(record.turns[0][5]["f"], ["/lavori/CAP/trave.md"])

    def test_kimi(self):
        write = {"type": "tool.call", "name": "Write", "args": {"path": "/lavori/CAP/trave.md"}}
        spent = {"inputOther": 11, "inputCacheCreation": 1, "inputCacheRead": 30, "output": 7}
        path = self.write(
            "gruppo/k1/agents/main/wire.jsonl",
            [
                {"type": "turn.prompt", "time": at(10), "input": [{"type": "text", "text": "verifica"}], "origin": {"kind": "user"}},
                {"type": "context.append_loop_event", "time": at(10, 2), "event": write},
                {"type": "context.append_loop_event", "time": at(10, 2), "event": {"type": "step.end", "usage": spent}},
                {"type": "usage.record", "time": at(10, 2), "usage": spent},
                {"type": "turn.ended", "time": at(10, 3)},
            ],
        )
        self.write("gruppo/k1/agents/cerca/wire.jsonl", [{"type": "context.append_loop_event", "time": at(10, 9), "event": {"usage": spent}}])
        (self.folder / "gruppo" / "k1" / "state.json").write_text('{"id":"k1","cwd":"/lavori/CAP"}', encoding="utf-8")
        record = kimi_code.read_file(path)[0]
        self.assertEqual((record.id, record.cwd, record.turns[0][2], record.turns[0][4]), ("k1", "/lavori/CAP", 3 * MINUTE, 1))
        self.assertEqual(record.turns[0][3], [24, 60, 14])
        self.assertEqual(record.turns[0][5]["f"], ["/lavori/CAP/trave.md"])

    def test_opencode(self):
        path = self.folder / "opencode.db"
        with closing(sqlite3.connect(path)) as database, database:
            database.execute("create table session (id, directory, title, parent_id)")
            database.execute("create table message (id, session_id, data)")
            database.execute("create table part (message_id, session_id, time_created, time_updated, data)")
            database.execute("insert into session values ('o1', '/lavori/CAP', 'Trave', null), ('o2', '/lavori/CAP', 'x', 'o1')")
            database.execute("insert into session values ('o3', '/lavori/CAP', 'y', 'o2')")
            database.execute("insert into message values ('m1', 'o1', ?), ('m2', 'o1', ?)", ('{"role":"user"}', '{"role":"assistant"}'))
            spent = {"type": "step-finish", "tokens": {"input": 10, "output": 5, "reasoning": 2, "cache": {"read": 40, "write": 3}}}
            for owner in ("o1", "o2", "o3"):
                database.execute("insert into part values ('m9', ?, ?, ?, ?)", (owner, at(10, 2), at(10, 2), json.dumps(spent)))
            parts = [
                ("m1", at(10), at(10), {"type": "text", "text": "verifica"}),
                ("m2", at(10, 1), at(10, 3), {"type": "patch", "files": ["/lavori/CAP/trave.md"]}),
            ]
            for message, created, updated, data in parts:
                database.execute("insert into part values (?, 'o1', ?, ?, ?)", (message, created, updated, json.dumps(data)))
        records = opencode.read_file(path)
        self.assertEqual([record.id for record in records], ["o1"])  # l'agente secondario non si conta due volte
        self.assertEqual((records[0].turns[0][2], records[0].turns[0][5]["f"]), (3 * MINUTE, ["/lavori/CAP/trave.md"]))
        self.assertEqual(records[0].turns[0][3], [39, 120, 21])  # i suoi token sì, anche se ne avvia un altro

    def test_chat_exports(self):
        claude = [
            {
                "uuid": "c1",
                "name": "Ponte Esempio",
                "chat_messages": [
                    {"sender": "human", "created_at": iso(10), "text": "ciao"},
                    {"sender": "assistant", "created_at": iso(10, 1), "text": "ok"},
                ],
            }
        ]
        openai = [
            {
                "id": "o1",
                "title": "Muro",
                "mapping": {
                    "a": {"message": None},
                    "b": {"message": {"author": {"role": "user"}, "create_time": at(11) / 1000, "content": {"parts": ["x"]}}},
                },
            }
        ]
        path = self.folder / "conversations.json"
        path.write_text(json.dumps(claude), encoding="utf-8")
        self.assertEqual(_chat_export.read_export(path)[0].turns[0][:2], [to_ms(iso(10)), to_ms(iso(10, 1))])
        path.write_text(json.dumps(openai), encoding="utf-8")
        self.assertEqual(_chat_export.read_export(path)[0].turns[0][0], at(11))
        path.write_text("[]", encoding="utf-8")
        with self.assertRaises(storage.GestionaleError):
            _chat_export.read_export(path)


def busy(project, day, spent, hours=1, tool="Claude Code"):
    """Una sessione di lavoro con i suoi token, di tante richieste quante ne servono per quelle ore."""
    turns = []
    count = round(hours * 6)
    for index in range(count):
        start = at(9, 0, day) + index * 10 * MINUTE
        turns.append([start, start + 9 * MINUTE, 9 * MINUTE, [amount / count for amount in spent], 1, {}])
    return work(project, *turns, tool=tool)


class Plans(unittest.TestCase):
    """Token, quote dell'abbonamento, limite del piano e previsioni."""

    TODAY = date(2026, 11, 30)

    def test_rereading_weighs_little_and_writing_a_lot(self):
        days = days_of({"a": busy("CAP", 10, [0, 1_000_000, 0]), "b": busy("Sito", 11, [0, 0, 100_000])})
        totals = tokens.totals([item for item in days if item.project == "CAP"])
        self.assertEqual((round(totals["token"]), round(totals["token_scritti"])), (1_000_000, 0))
        self.assertAlmostEqual(tokens.share_of(days, "CAP"), 100_000 / 600_000)

    def test_subscription_is_shared_by_tokens(self):
        sessions = {"a": busy("CAP", 10, [0, 0, 300]), "b": busy("Sito", 11, [0, 0, 100])}
        settings = config(abbonamenti_mensili=200.0)
        days = days_of(sessions, settings)
        self.assertAlmostEqual(pricing.ai_share(days, settings, "CAP", None, None), 150.0)
        self.assertEqual(tokens.shares(days, "CAP", date(2026, 11, 11)), {})

    def test_work_without_tokens_is_estimated_from_its_hours(self):
        chat = busy("Studio", 12, [0, 0, 0])
        for turn in chat["turni"]:
            turn[3] = 0
        days = days_of({"a": busy("CAP", 10, [0, 0, 300]), "b": busy("Sito", 11, [0, 0, 100]), "c": chat})
        self.assertAlmostEqual(tokens.share_of(days, "Studio"), 200 / 600, places=3)

    def test_old_registers_keep_sharing_by_hours(self):
        sessions = {"a": busy("CAP", 10, [0, 0, 300], hours=3), "b": busy("Sito", 11, [0, 0, 100])}
        for session_record in sessions.values():
            for turn in session_record["turni"]:
                turn[3] = 900
        days = days_of(sessions)
        self.assertEqual(tokens.totals(days)["token"], 0)
        self.assertAlmostEqual(tokens.share_of(days, "CAP"), 183 / 246, places=3)

    def plan(self, percent=20.0):
        ends = at(9, 0, 15)
        return {"Claude Code": [[limits.WEEK, percent, ends, at(20, 0, 11)]]}

    def test_share_of_the_weekly_limit(self):
        sessions = {
            "a": busy("CAP", 10, [0, 0, 300]),
            "b": busy("Sito", 11, [0, 0, 100]),
            "c": busy("Sito", 2, [0, 0, 1000]),  # la settimana prima: non c'entra con la lettura
            "d": busy("Sito", 12, [0, 0, 1000]),  # dopo la lettura
        }
        known = tokens.capacity({"sessioni": sessions}, self.plan())
        self.assertAlmostEqual(known["Claude Code"]["peso"], 400 * 5 / 0.2)
        days = days_of(sessions)
        self.assertAlmostEqual(tokens.limits_taken([item for item in days if item.project == "CAP"], known)["Claude Code"], 0.15)

    def test_limit_needs_reliable_readings(self):
        sessions = {"a": busy("CAP", 10, [0, 0, 300])}
        self.assertEqual(tokens.capacity({"sessioni": sessions}, self.plan(1.0)), {})
        sessions["a"]["turni"][0][3] = 50  # un turno senza il conto completo: la finestra non è misurabile
        self.assertEqual(tokens.capacity({"sessioni": sessions}, self.plan()), {})

    def test_copied_turns_are_counted_once(self):
        sessions = {"a": busy("CAP", 10, [0, 0, 300])}
        sessions["copia"] = json.loads(json.dumps(sessions["a"]))
        self.assertAlmostEqual(tokens.capacity({"sessioni": sessions}, self.plan())["Claude Code"]["peso"], 7500)
        self.assertEqual(round(tokens.totals(days_of(sessions))["token"]), 300)

    def test_forecast_for_new_work(self):
        sessions = {"a": busy("CAP", 10, [0, 900, 100], hours=2), "b": busy("Sito", 11, [0, 0, 100])}
        days = days_of(sessions)
        known = {"Claude Code": {"minuti": limits.WEEK, "peso": 2180.0}}
        ahead = tokens.forecast(days, known, 10, today=self.TODAY)
        self.assertEqual(ahead["commesse"], 2)
        self.assertLess(ahead["token_minimo"], ahead["token"])
        self.assertLess(ahead["token"], ahead["token_massimo"])
        self.assertAlmostEqual(ahead["limiti"]["Claude Code"], 0.5 * 10 / (186 / 60))
        self.assertGreater(ahead["quota_mese"], 1)
        self.assertIsNone(tokens.forecast([], known, 10))

    def test_started_job_is_forecast_at_its_own_pace(self):
        days = days_of({"a": busy("CAP", 10, [0, 0, 4000], hours=4), "b": busy("Sito", 11, [0, 0, 10])})
        ahead = tokens.forecast(days, {}, 2, "CAP", today=self.TODAY)
        self.assertEqual((ahead["progetto"], ahead["token_minimo"], round(ahead["token"], -2)), ("CAP", None, 2000))
        self.assertEqual(tokens.forecast(days, {}, 2, "Sito", today=self.TODAY)["progetto"], "")

    def test_usual_month_needs_a_week_of_history(self):
        days = days_of({"a": busy("CAP", 10, [0, 0, 73])})
        self.assertIsNone(tokens.monthly_weight(days, date(2026, 11, 12)))
        self.assertAlmostEqual(tokens.monthly_weight(days, date(2026, 11, 19)), 73 * 5 / 10 * 365 / 12, places=3)

    def test_usage_command_is_understood(self):
        now = datetime(2026, 12, 29, 15, 0)
        page = "Current session: 12% used · resets 6pm (Europe/Rome)\nCurrent week (all models): 38% used · resets {}\nCurrent week (Fable): 4% used"
        moments = {
            "Dec 31 at 10am (Europe/Rome)": datetime(2026, 12, 31, 10),
            "Dec 31, 7:59pm (Europe/Rome)": datetime(2026, 12, 31, 19, 59),
            "Jan 2, 12am (Europe/Rome)": datetime(2027, 1, 2),
            "4pm (Europe/Rome)": datetime(2026, 12, 29, 16),
            "1am (Europe/Rome)": datetime(2026, 12, 30, 1),
            "Jan 2, 2027 at 13:00": datetime(2027, 1, 2, 13),
        }
        for text, expected in moments.items():
            minutes_long, percent, ends, read = limits.parse_usage(page.format(text), now)
            self.assertEqual((minutes_long, percent, datetime.fromtimestamp(ends / 1000)), (limits.WEEK, 38.0, expected), text)
            self.assertEqual(read, int(now.timestamp() * 1000))
        for text in ("Estimated cost: $0.55", "Current week (all models): 38% used", "Current week: 38% used · resets Feb 31 at 1am"):
            self.assertIsNone(limits.parse_usage(text, now), text)

    def reading(self, *outputs, minutes=limits.ON_REQUEST, **changes):
        """Esegue la lettura con un finto programma, che dà queste risposte."""
        moment = int(time.time() * 1000)
        store = {"sessioni": {"a": work("CAP", [moment - MINUTE, moment, MINUTE, 0, 1, {}])}}
        answers = [mock.Mock(stdout=json.dumps(output).encode(), returncode=0) for output in outputs]
        with mock.patch.object(analysis, "find_program", lambda name: name), mock.patch.object(limits.subprocess, "run", side_effect=answers) as run:
            limits.refresh(store, config(**changes), minutes)
        return run

    def test_claude_is_asked_without_spending_tokens(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"GESTIONALE_HOME": folder}):
            resets = datetime.now() + timedelta(days=2)
            page = f"Current week (all models): 38% used · resets {resets:%b} {resets.day} at 10am"
            self.assertEqual(self.reading(limiti=False).call_count, 0)
            run = self.reading({"result": page, "usage": {"output_tokens": 0}})
            self.assertIn("/usage", run.call_args.args[0])
            self.assertIn("--safe-mode", run.call_args.args[0])
            self.assertEqual(run.call_args.kwargs["env"][analysis.GUARD], "1")
            self.assertEqual(limits.readings({"sessioni": {}})["Claude Code"][0][:2], [limits.WEEK, 38.0])
            self.assertEqual(self.reading().call_count, 0)  # appena letto: non si richiede
            self.assertEqual(analysis.spent()["token"], 0)

    def test_claude_that_does_not_know_the_command_is_left_alone(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"GESTIONALE_HOME": folder}):
            run = self.reading({"result": "", "is_error": True}, {"result": "What is /usage?", "usage": {"output_tokens": 40}})
            self.assertEqual(run.call_count, 2)
            self.assertEqual(analysis.spent()["token"], 40)
            self.assertEqual(self.reading(minutes=0).call_count, 0)

    def test_one_reading_per_window(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.dict(os.environ, {"GESTIONALE_HOME": folder}):
            week = at(9, 0, 15)
            session_record = {**work("CAP", tool="Codex"), "limiti": [[10080, 10.0, week, at(9)], [10080, 30.0, week - 7 * 86_400_000, at(9, 0, 5)]]}
            limits.save("Codex", [10079, 25.0, week + 2000, at(18)])
            found = limits.readings({"sessioni": {"a": session_record}})["Codex"]
            self.assertEqual([reading[1] for reading in found], [30.0, 25.0])

    def test_desktop_app_tells_where_claude_is(self):
        with tempfile.TemporaryDirectory() as folder:
            program = Path(folder) / "claude-dell-app"
            program.write_text("", encoding="utf-8")
            environment = {"GESTIONALE_HOME": folder, analysis.CLAUDE_PATH: str(program)}
            with mock.patch.dict(os.environ, environment), mock.patch.object(analysis.shutil, "which", return_value=None):
                self.assertEqual((analysis.find_program("claude"), analysis.find_program("codex")), (str(program), ""))
                analysis.remember_program()
                del os.environ[analysis.CLAUDE_PATH]
                self.assertEqual(analysis.find_program("claude"), str(program))  # dal lavoro pianificato
                program.unlink()
                self.assertEqual(analysis.find_program("claude"), "")


class CommandLine(unittest.TestCase):
    """Giro completo dalla riga di comando, su una cartella utente finta."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        home = Path(self.temporary.name)
        self.home = home
        self.saved = dict(os.environ)
        os.environ.update(
            {
                "HOME": str(home),
                "USERPROFILE": str(home),
                "GESTIONALE_HOME": str(home / "dati"),
                "CLAUDE_CONFIG_DIR": str(home / ".claude"),
                "CODEX_HOME": str(home / ".codex"),
            }
        )
        os.environ.pop("CLAUDE_CODE_REMOTE", None)
        os.environ.pop(analysis.GUARD, None)
        os.environ.pop(analysis.CLAUDE_PATH, None)
        # I test non devono mai avviare il programma vero.
        reading = mock.patch.object(gestionale.limits, "refresh")
        self.refresh = reading.start()
        self.addCleanup(reading.stop)
        self.log = home / ".claude" / "projects" / "p" / "s1.jsonl"
        self.log.parent.mkdir(parents=True)
        lines = []
        for minute, kind in ((0, "user"), (5, "assistant"), (15, "user"), (25, "assistant"), (35, "user"), (45, "assistant")):
            record = {
                "type": kind,
                "timestamp": iso(10, minute),
                "cwd": "/lavori/clienti/CAP",
                "message": {"role": kind, "content": "segreto del cliente"},
            }
            lines.append(json.dumps(record))
        self.log.write_text("\n".join(lines), encoding="utf-8")

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)
        i18n.add_folder(None)
        i18n.use("it")
        self.temporary.cleanup()

    def run_command(self, *arguments, code=0):
        output = io.StringIO()
        errors = io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            result = gestionale.main(list(arguments))
        self.assertEqual(result, code, errors.getvalue())
        return output.getvalue() + errors.getvalue()

    def test_full_cycle(self):
        self.run_command("imposta", "tariffa", "60")
        self.run_command("commessa", "CAP", "--cliente", "Rossi & Figli")
        summary = json.loads(self.run_command("riepilogo", "--json"))
        # 2 + 45 + 2 = 49 minuti, arrotondati a 0,75 ore
        self.assertAlmostEqual(summary["progetti"][0]["ore_misurate"], 49 / 60, places=3)
        self.assertEqual(summary["progetti"][0]["ore_fatturabili"], 0.75)
        self.run_command("registra", "cap", "1:30", "--data", "11/11/2026", "--nota", "Riunione")
        self.run_command("spesa", "CAP", "80,50", "Prova di carico", "--data", "11/11/2026")
        price = json.loads(self.run_command("prezzo", "CAP", "--json"))
        self.assertEqual((price["proposto"], price["spese_da_addebitare"]), (2.25 * 60, 80.5))
        output = self.run_command("rendiconto", "CAP")
        document = next((self.home / "dati" / "documenti").glob("*.html")).read_text(encoding="utf-8")
        self.assertIn("Rossi &amp; Figli", document)
        self.assertIn("Riunione", document)
        self.assertNotIn("segreto del cliente", document)
        self.assertIn("2026-11-10: Attività di commessa", output)  # giornata senza descrizione segnalata
        self.run_command("fatturato", "CAP", "215,50", code=1)
        self.run_command("fatturato", "CAP", "215,50", "--fino-a", "30/11/2026", "--numero", "1/2026")
        summary = json.loads(self.run_command("riepilogo", "--json"))
        self.assertEqual(summary["progetti"][0]["da_fatturare"], 0)

    def job(self, name, hours, *settings, kind=None):
        """Una commessa inventata con le ore segnate a mano, una voce per giorno."""
        self.run_command("commessa", name, *settings)
        for index, amount in enumerate(hours):
            extra = ("--tipo", kind[index]) if kind and kind[index] else ()
            self.run_command("registra", name, str(amount), "--data", f"{index + 2}/11/2026", *extra)

    def review(self, name):
        return json.loads(self.run_command("consuntivo", name, "--json"))[0]

    def test_wrong_quote_is_told_apart_from_added_work(self):
        self.run_command("imposta", "tariffa", "50")
        # Stima bassa: lavoro previsto, ma più lungo del previsto.
        self.job("Muro", (6, 7), "--prezzo", "500", "--ore-previste", "10")
        found = self.review("Muro")
        self.assertEqual((found["esiti"], found["ore_oltre"], found["ore_sottostimate"]), (["stima bassa"], 3, 3))
        self.assertIn("Preventivo sottostimato: il lavoro previsto ha preso il 130% delle ore", self.run_command("consuntivo", "Muro"))
        # Budget sforato: il previsto ci stava, lo hanno superato correzioni e lavoro in più.
        self.job("Ponte", (6, 3, 4), "--prezzo", "500", "--ore-previste", "10", kind=(None, "correzione", "extra"))
        found = self.review("Ponte")
        self.assertEqual((found["esiti"], found["ore_aggiunte"], found["ore_sottostimate"]), (["lavoro aggiunto"], 3, 0))
        self.assertIn("Budget sforato: 3,0 ore", self.run_command("consuntivo", "Ponte"))
        # Prezzo basso in partenza: si sa prima ancora di cominciare.
        self.job("Scala", (1,), "--prezzo", "300", "--ore-previste", "10")
        self.assertEqual(self.review("Scala")["esiti"], ["prezzo basso"])
        self.job("Tetto", (4,), "--prezzo", "500", "--ore-previste", "10")
        self.assertIn("Finora nei limiti", self.run_command("consuntivo", "Tetto"))

    def test_without_planned_hours_the_price_sets_the_limit(self):
        self.run_command("imposta", "tariffa", "50")
        self.job("Muro", (6,), "--prezzo", "500")
        self.assertEqual((self.review("Muro")["ore_limite"], self.review("Muro")["esiti"]), (10, []))
        self.run_command("registra", "Muro", "6", "--data", "20/11/2026")
        self.assertIn("120% delle ore coperte dal prezzo", self.run_command("consuntivo", "Muro"))

    def test_hours_paid_apart_do_not_use_up_the_quote(self):
        self.run_command("imposta", "tariffa", "50")
        self.job("Muro", (8, 5), "--prezzo", "500", "--criterio", "entrambi", kind=(None, "extra"))
        found = self.review("Muro")
        self.assertEqual((found["ore_usate"], found["ore_a_parte"], found["esiti"]), (8, 5, []))

    def test_amount_known_only_at_the_end(self):
        self.run_command("imposta", "tariffa", "50")
        self.run_command("imposta", "criterio", "prodotto")
        self.job("Perizia", (10, 10))
        self.assertIn("Nessun confronto possibile per: ", self.run_command("consuntivo"))
        self.assertIn("--saldo", self.run_command("incasso", "Perizia", "300"))
        output = self.run_command("incasso", "Perizia", "400", "--saldo")
        self.assertIn("700,00 in tutto", output)
        self.assertIn("Resa effettiva: 35,00 €", output)
        self.assertIn("il lavoro ha preso il 143% delle ore che copre", output)
        found = self.review("Perizia")
        self.assertEqual((found["ore_limite"], found["incassato"], found["definitivo"], found["finita"]), (14, 700, True, True))
        self.assertIn("incasso", self.run_command("voci"))

    def test_client_who_pays_less(self):
        self.run_command("imposta", "tariffa", "50")
        self.job("Muro", (8,), "--prezzo", "500")
        self.run_command("incasso", "Muro", "450", "--saldo")
        found = self.review("Muro")
        self.assertEqual((found["esiti"], found["resa_oraria"]), (["incasso basso"], 56.25))
        self.assertIn("Il cliente ha pagato il 90% del dovuto", self.run_command("consuntivo"))
        # Resta da fatturare ciò che è stato pagato, non la differenza persa.
        summary = json.loads(self.run_command("riepilogo", "--json"))
        self.assertEqual(next(item for item in summary["progetti"] if item["progetto"] == "Muro")["da_fatturare"], 450)
        self.run_command("fatturato", "Muro", "450")
        summary = json.loads(self.run_command("riepilogo", "--json"))
        self.assertEqual(next(item for item in summary["progetti"] if item["progetto"] == "Muro")["da_fatturare"], 0)
        self.run_command("incasso", "Muro", "0", code=1)

    def test_wear_and_electricity_are_own_costs(self):
        self.run_command("imposta", "tariffa", "50")
        self.job("Muro", (10,), "--prezzo", "1000")
        for day in (18, 19, 20):
            self.run_command("registra", "Muro", "10", "--data", f"{day}/11/2026", "--pc")
        before = json.loads(self.run_command("prezzo", "Muro", "--json"))
        output = self.run_command("pc", "Muro")
        self.assertIn("30,0", output)
        self.assertIn("`imposta pc_prezzo N`", output)
        for key, value in (("pc_prezzo", "1800"), ("pc_watt", "150"), ("prezzo_energia", "0,30")):
            self.run_command("imposta", key, value)
        found = json.loads(self.run_command("pc", "Muro", "--json"))["progetti"][0]
        # 30 ore su 10.000 di un computer da 1.800 euro, e 4,5 kWh
        self.assertEqual((found["usura_pc"], found["energia_kwh"], found["costo_energia"], found["costo_pc"]), (5.4, 4.5, 1.35, 6.75))
        after = json.loads(self.run_command("prezzo", "Muro", "--json"))
        self.assertAlmostEqual(after["soglia_interna"] - before["soglia_interna"], 6.75, places=2)
        self.assertAlmostEqual(before["resa_oraria"] - after["resa_oraria"], 6.75 / 40, places=4)
        self.assertNotIn("Per contare tutti i costi", self.run_command("pc"))
        self.run_command("rendiconto", "Muro", "--con-prezzi", "--con-ore")
        document = next((self.home / "dati" / "documenti").glob("*.html")).read_text(encoding="utf-8")
        self.assertNotIn("usura", document)
        self.run_command("rendiconto", "Muro", "--interno")
        internal = "".join(path.read_text(encoding="utf-8") for path in (self.home / "dati" / "documenti").glob("*.html"))
        self.assertIn("Computer: usura ed energia", internal)

    def test_no_cost_without_settings(self):
        self.job("Muro", (10,))
        costs = pricing.computer_costs([], config(pc_ore_vita=0, pc_prezzo=1000))
        self.assertEqual(costs["costo_pc"], 0)
        page = Path(self.run_command("cruscotto").split(": ", 1)[1].strip()).read_text(encoding="utf-8")
        self.assertIn('"pc": null', page)

    def test_finished_jobs_teach_the_next_quote(self):
        self.run_command("imposta", "tariffa", "50")
        self.job("Muro", (12,), "--prezzo", "500", "--ore-previste", "10", "--stato", "conclusa")
        self.assertNotIn("commesse finite", self.run_command("consuntivo"))
        self.job("Ponte", (12, 4), "--prezzo", "500", "--ore-previste", "10", "--stato", "conclusa", kind=(None, "correzione"))
        self.job("Perizia", (5,), "--criterio", "prodotto")
        self.run_command("incasso", "Perizia", "100", "--saldo")  # senza stima: non entra nella media
        output = self.run_command("consuntivo")
        self.assertIn("Nelle 2 commesse finite il lavoro previsto ha preso il 20% di ore in più", output)
        self.assertIn("hanno preso 4,0 ore oltre il preventivo", output)

    def test_partial_name_goes_to_the_existing_project(self):
        self.run_command("commessa", "Muro di sostegno")
        self.assertIn("Muro di sostegno", self.run_command("registra", "muro", "2"))
        self.assertIn("Non conosco", self.run_command("registra", "Capannone", "2", code=1))
        self.run_command("commessa", "Passerella nord")
        self.run_command("commessa", "Passerella sud")
        self.assertIn("più commesse", self.run_command("spesa", "passerella", "10", "Prova", code=1))

    def test_hours_survive_deleted_logs(self):
        before = json.loads(self.run_command("riepilogo", "--json"))
        self.log.unlink()
        after = json.loads(self.run_command("riepilogo", "--json"))
        self.assertEqual(before["progetti"][0]["ore_misurate"], after["progetti"][0]["ore_misurate"])
        self.assertGreater(after["progetti"][0]["ore_misurate"], 0)

    def test_revision_round_by_date(self):
        self.run_command("commessa", "CAP", "--prezzo", "1000", "--revisioni-incluse", "0")
        self.run_command("imposta", "tariffa", "100")
        self.run_command("revisione", "CAP", "--data", "10/11/2026")
        self.run_command("revisione", "CAP", "--chiudi", "--data", "10/11/2026")
        summary = json.loads(self.run_command("riepilogo", "--json"))
        self.assertEqual(summary["progetti"][0]["extra_revisioni"], 75)
        self.assertEqual(summary["progetti"][0]["da_fatturare"], 1075)

    def test_silent_collection_never_fails(self):
        (self.home / "dati").mkdir()
        (self.home / "dati" / "sessioni.json").write_text("{rotto", encoding="utf-8")
        self.assertEqual(self.run_command("aggiorna", "--silenzioso"), "")
        self.assertIn("danneggiato", self.run_command("riepilogo", code=1))

    def test_generic_events(self):
        stdin = sys.stdin
        sys.stdin = io.StringIO('{"conversation_id":"abc","workspace_roots":["/lavori/clienti/Muro"]}')
        try:
            self.run_command("evento", "utente", "--strumento", "Cursor")
        finally:
            sys.stdin = stdin
        self.assertIn("Cursor", self.run_command("sessioni"))
        self.assertIn("Muro", self.run_command("sessioni"))

    PIXEL = bytes.fromhex(
        "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
        "1f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082"
    )

    def documents(self, kind):
        return [path.read_text(encoding="utf-8") for path in (self.home / "dati" / "documenti").glob(f"{kind}_*.html")]

    def test_product_document_has_logo_and_no_hours(self):
        logo = self.home / "marchio.dat"  # il tipo si riconosce dal contenuto, non dal nome
        logo.write_bytes(self.PIXEL)
        self.run_command("imposta", "logo", str(logo))
        self.run_command("imposta", "studio", "Studio Esempio")
        self.run_command("imposta", "tariffa", "60")
        self.run_command("commessa", "CAP", "--criterio", "prodotto")
        card = {
            "descrizione": "Verifica della trave",
            "consegne": [{"nome": "Relazione", "prezzo": 800, "motivo": "Responsabilità della firma"}],
            "escluso": ["Direzione lavori"],
        }
        source = self.home / "scheda.json"
        source.write_text(json.dumps(card), encoding="utf-8")
        self.run_command("prodotto", "CAP", "--da", str(source))
        self.run_command("consegna", "CAP", "Relazione", "--stato", "consegnata", "--data", "12/11/2026")
        self.run_command("rendiconto", "CAP")
        self.run_command("offerta", "CAP")
        self.run_command("rendiconto", "CAP", "--interno")
        for page in (*self.documents("rendiconto"), *self.documents("offerta")):
            self.assertIn("data:image/png;base64,", page)
            self.assertIn("Relazione", page)
            self.assertIn("800,00", page)
            for hidden in ("Giornate", "Totale ore", "Soglia", "Responsabilità della firma", "segreto"):
                self.assertNotIn(hidden, page)
        self.assertIn("Consegnata il 12/11/2026", self.documents("rendiconto")[0])
        self.assertIn("Direzione lavori", self.documents("offerta")[0])
        self.assertIn("Responsabilità della firma", self.documents("scheda")[0])

    def test_offer_needs_a_price(self):
        self.run_command("commessa", "CAP", "--criterio", "prodotto")
        self.assertIn("Manca il prezzo", self.run_command("offerta", "CAP", code=1))
        self.run_command("commessa", "CAP", "--criterio", "ore", "--tariffa", "40", "--ore-previste", "10")
        self.assertIn("400,00", self.run_command("offerta", "CAP"))

    def dashboard(self):
        page = (self.home / "dati" / "cruscotto.html").read_text(encoding="utf-8")
        return json.loads(re.search(r'id="data">(.*?)</script>', page, re.S).group(1))

    def test_dashboard_follows_every_change(self):
        self.run_command("commessa", "CAP", "--cliente", "</script><b>Rossi", "--prezzo", "900", "--scadenza", "ieri")
        data = self.dashboard()
        entry = data["commesse"][0]
        self.assertEqual(entry["cliente"], "</script><b>Rossi")
        self.assertEqual((entry["prezzo"], entry["da_fatturare"]), (900, 900))
        self.assertIn(["critico", "Scaduta da 1 giorno"], entry["avvisi"])
        self.run_command("consegna", "CAP", "Relazione", "--stato", "consegnata")
        entry = self.dashboard()["commesse"][0]
        self.assertEqual((entry["consegne_fatte"], entry["consegne_totali"]), (1, 1))
        self.assertIn(["attenzione", "Lavoro completo: puoi fatturare"], entry["avvisi"])
        self.assertEqual(entry["giornale"][0]["consegne"], ["Relazione"])

    def test_data_from_the_first_version(self):
        (self.home / "dati").mkdir()
        old = {"tariffa": 50, "progetti": {"CAP": {"prezzo_corpo": 700, "ore_tradizionali": 30, "concluso": True}}}
        (self.home / "dati" / "impostazioni.json").write_text(json.dumps(old), encoding="utf-8")
        summary = json.loads(self.run_command("riepilogo", "--json"))["progetti"][0]
        self.assertEqual((summary["criterio"], summary["totale"]), ("prodotto", 700))
        self.assertEqual(self.dashboard()["commesse"][0]["stato"], "conclusa")

    @unittest.skipUnless(shutil.which("git"), "serve git")
    def test_work_is_described_from_the_folder(self):
        folder = self.home / "lavori" / "Muro"
        (folder / "tests").mkdir(parents=True)
        (folder / "LEGGIMI.md").write_text("# Verifica di muri", encoding="utf-8")
        (folder / "src.py").write_text('"""Spinta delle terre."""\n\ndef spinta():\n    return 1\n', encoding="utf-8")
        (folder / "tests" / "test_src.py").write_text("x = 1\n", encoding="utf-8")
        (folder / "tavola.dwg").write_bytes(b"x")
        identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
        for command in (["init", "-q"], ["add", "-A"], [*identity, "commit", "-qm", "Prima verifica"]):
            subprocess.run(["git", "-C", str(folder), *command], check=True, capture_output=True)
        self.run_command("commessa", "Muro", "--cartella", str(folder))
        work = json.loads(self.run_command("lavoro", "Muro", "--json"))["cartelle"][0]
        self.assertEqual(work["file"], {"Codice": 2, "Documenti": 1, "Disegni e modelli": 1})
        self.assertEqual((work["righe_di_codice"], work["file_di_collaudo"]), (3, 1))
        self.assertEqual(work["moduli"][0]["cosa_fa"], "Spinta delle terre. [spinta]")
        self.assertEqual(work["versioni"][0]["testo"], "Prima verifica")
        self.assertIn("Verifica di muri", work["presentazione"])

    def test_requests_are_read_but_never_saved(self):
        self.run_command("imposta", "tariffa", "10")
        text = self.run_command("lavoro", "CAP", "--richieste")
        self.assertEqual(text.count("segreto del cliente"), 4)  # tre richieste e il titolo della giornata
        stored = json.loads((self.home / "dati" / "sessioni.json").read_text(encoding="utf-8"))
        self.assertNotIn("requests", json.dumps(stored))

    def event(self, name, session_id="s1"):
        payload = json.dumps({"hook_event_name": name, "session_id": session_id})
        with mock.patch.object(sys, "stdin", io.StringIO(payload)), mock.patch.object(automation, "spawn") as spawned:
            output = self.run_command("automatico")
        return (json.loads(output)["systemMessage"] if output else "", spawned.call_count)

    def test_events_greet_and_collect(self):
        message, launched = self.event("SessionStart")
        self.assertIn("Il gestionale è attivo", message)
        self.assertEqual(launched, 1)
        self.assertEqual(self.event("SessionStart"), ("", 0))  # la stessa chiamata, dal secondo interprete
        with mock.patch.object(sys, "stdin", io.StringIO("")), mock.patch.object(automation, "spawn") as spawned:
            self.run_command("automatico")  # il primo interprete ha già letto l'ingresso
        self.assertEqual(spawned.call_count, 0)
        self.assertEqual(self.event("Stop"), ("", 0))  # raccolto da meno di due minuti
        self.assertEqual(self.event("SessionEnd"), ("", 1))

    def test_morning_greeting(self):
        self.run_command("lavora")
        self.run_command("commessa", "CAP", "--scadenza", "ieri")
        storage.write_state("saluto", {"benvenuto": "2026-11-01", "giorno": "2026-11-01"})
        message, _launched = self.event("SessionStart")
        self.assertIn("CAP 0,8 h", message)
        self.assertIn("CAP (Scaduta da 1 giorno)", message)
        self.assertEqual(self.event("SessionStart", "s2")[0], "")  # una volta al giorno
        self.run_command("imposta", "saluto", "no")
        storage.write_state("saluto", {"benvenuto": "2026-11-01", "giorno": "2026-11-01"})
        self.assertEqual(self.event("SessionStart", "s3")[0], "")

    def test_nothing_happens_inside_the_analysis(self):
        os.environ[analysis.GUARD] = "1"
        self.assertEqual(self.event("SessionStart"), ("", 0))
        self.run_command("lavora")
        self.assertFalse((self.home / "dati" / "sessioni.json").exists())

    def add_recent_work(self):
        lines = []
        moment = datetime.now(timezone.utc) - timedelta(days=1)
        call = {"type": "tool_use", "name": "Edit", "input": {"file_path": "/lavori/clienti/CAP/rel_v2.docx"}}
        for minute, kind, content in ((0, "user", "il cliente è l'impresa Verdi"), (5, "assistant", [call]), (9, "user", "sistema la tabella"), (14, "assistant", "ok")):
            stamp = (moment + timedelta(minutes=minute)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
            message = {"role": kind, "content": content}
            lines.append(json.dumps({"type": kind, "timestamp": stamp, "cwd": "/lavori/clienti/CAP", "message": message}))
        self.log.with_name("s2.jsonl").write_text("\n".join(lines), encoding="utf-8")

    def add_tokens(self):
        """Due ore di lavoro di ieri, con i token, e quanto del piano risultava usato."""
        self.log.unlink()
        moment = datetime.now(timezone.utc) - timedelta(days=1, hours=3)
        for project, spent in (("CAP", 300), ("Sito", 100)):
            lines = []
            # Due richieste nello stesso istante sarebbero la stessa, ricopiata riprendendo una conversazione.
            moment += timedelta(seconds=5)
            for index in range(13):
                for kind, seconds in (("user", 0), ("assistant", 500)):
                    stamp = (moment + timedelta(minutes=10 * index, seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%S.000Z")
                    usage = {"input_tokens": 0, "cache_read_input_tokens": 100_000, "output_tokens": spent * 100}
                    message = {"id": f"{project}{index}", "role": kind, "content": "parte", **({"usage": usage} if kind == "assistant" else {})}
                    lines.append(json.dumps({"type": kind, "timestamp": stamp, "cwd": f"/lavori/clienti/{project}", "message": message}))
            self.log.with_name(f"{project}.jsonl").write_text("\n".join(lines), encoding="utf-8")
        now = int(time.time() * 1000)
        limits.save("Claude Code", [limits.WEEK, 40.0, now + 3 * 86_400_000, now])

    def test_tokens_and_share_of_the_plan(self):
        self.add_tokens()
        self.assertIn("Nessun token registrato", self.run_command("token", "--mese", "2026-01"))
        self.run_command("imposta", "abbonamenti_mensili", "100")
        text = self.run_command("token")
        self.assertEqual(self.refresh.call_count, 2)
        self.assertRegex(text, r"CAP +1,7 M +390 k")
        self.assertIn("Limite settimanale usato, Claude Code: 40%", text)
        found = json.loads(self.run_command("token", "--json", "--fermo"))
        self.assertEqual(self.refresh.call_count, 2)  # con --fermo non si chiede nulla
        cap = found["progetti"][0]
        share = (13 * (10_000 + 150_000)) / (13 * (10_000 + 150_000) + 13 * (10_000 + 50_000))
        self.assertEqual((cap["progetto"], cap["quota"]), ("CAP", round(share, 4)))
        self.assertAlmostEqual(cap["limiti"]["Claude Code"], 0.4 * share, places=3)
        self.assertEqual(found["piani"][0]["usato"], 40.0)
        self.run_command("commessa", "CAP", "--ore-previste", "10")
        text = self.run_command("token", "cap")
        self.assertIn("Di un limite settimanale, Claude Code: 29%", text)
        self.assertIn("ore rimaste di quelle previste", text)
        text = self.run_command("tokens", "--hours", "20")
        self.assertIn("Previsione per 20 ore di lavoro", text)
        self.assertIn("2 commesse", text)

    def test_tokens_in_the_dashboard_and_never_for_the_client(self):
        self.add_tokens()
        self.run_command("imposta", "tariffa", "50")
        self.run_command("aggiorna")
        self.run_command("cruscotto")
        data = self.dashboard()
        self.assertEqual(data["piani"][0][:2], ["Limite settimanale usato, Claude Code", 40])
        self.assertEqual(data["commesse"][0]["ia"]["limiti"][0][0], "Di un limite settimanale, Claude Code")
        self.run_command("rendiconto", "CAP")
        self.run_command("rendiconto", "CAP", "--interno")
        pages = {"Token" in page for page in self.documents("rendiconto")}, {"Token dell" in page for page in self.documents("scheda")}
        self.assertEqual(pages, ({False}, {True}))

    def test_limit_copied_by_hand(self):
        tomorrow = f"{datetime.now() + timedelta(days=1):%Y-%m-%dT%H:%M}"
        self.run_command("aggiorna")
        self.assertIn("quando riparte il limite", self.run_command("token", "--usato", "62", code=1))
        self.assertIn("62% del limite settimanale", self.run_command("token", "--usato", "62", "--riparte", tomorrow))
        self.assertIn("Claude Code: 62%", self.run_command("token"))
        self.run_command("token", "--usato", "162", "--riparte", tomorrow, code=1)
        self.run_command("token", "--usato", "62", "--riparte", "2020-01-01", code=1)
        self.assertIn("non è fra", self.run_command("token", "--usato", "6", "--riparte", tomorrow, "--strumento", "Altro", code=1))

    def test_old_register_is_read_again(self):
        self.add_tokens()
        self.run_command("aggiorna")
        store = storage.load_sessions()
        store["versione"] = 3
        for session_record in store["sessioni"].values():
            for turn in session_record["turni"]:
                turn[3] = 5
        store["sessioni"]["sparita"] = json.loads(json.dumps(store["sessioni"]["CAP"]).replace("CAP", "Vecchia"))
        for turn in store["sessioni"]["sparita"]["turni"]:
            turn[0] -= 90 * 86_400_000
            turn[1] -= 90 * 86_400_000
        storage.save_sessions(store)
        found = json.loads(self.run_command("token", "--json"))["progetti"]
        self.assertEqual([item["progetto"] for item in found], ["CAP", "Sito"])
        self.assertIn("Vecchia", self.run_command("riepilogo"))

    ANSWER = json.dumps({"names": {"1": "Relazione"}, "facts": [{"text": 1, "type": "client", "value": "Impresa Verdi"}]})

    def test_background_round_fills_the_register(self):
        self.add_recent_work()
        programs = mock.patch.object(analysis, "find_program", lambda name: name)
        with programs, mock.patch.object(analysis, "ask", return_value=(self.ANSWER, 900)) as ask:
            storage.write_state("analisi", {})
            with mock.patch.object(analysis, "MIN_ITEMS", 1):
                self.assertEqual(self.run_command("lavora"), "")
                self.run_command("lavora")
                self.assertEqual(ask.call_count, 1)
                storage.write_state("analisi", {**storage.read_state("analisi"), "ultima": 0})
                self.run_command("lavora")
            self.assertEqual(ask.call_count, 1)  # il giorno dopo non c'è nulla di nuovo: costo zero
        data = self.dashboard()
        rows = {row["nome"]: row["stato"] for row in data["commesse"][0]["attivita"]}
        self.assertEqual(rows, {"Relazione": "in corso", "Varie": ""})
        self.assertEqual(data["proposte"][0]["testo"], "Il cliente è Impresa Verdi")
        self.assertIn("900 token in 1 giri", self.run_command("stato"))
        self.run_command("registra", "CAP", "1", "--data", "ieri", "--attivita", "Sopralluogo", "--nota", "Sopralluogo sul ponte")
        self.assertIn("Sopralluogo sul ponte; Relazione", self.run_command("giornate"))
        number = str(data["proposte"][0]["id"])
        self.assertIn("Impresa Verdi", self.run_command("proposte"))
        self.assertIn("Non c'è la proposta 999", self.run_command("conferma", "999", code=1))
        self.run_command("conferma", number)
        data = self.dashboard()
        self.assertEqual((data["commesse"][0]["cliente"], data["proposte"]), ("Impresa Verdi", []))
        self.assertIn("Niente da confermare", self.run_command("proposte"))

    def test_client_document_never_shows_file_names(self):
        self.add_recent_work()
        self.run_command("imposta", "tariffa", "50")
        self.assertIn("Attività di commessa", self.run_command("rendiconto", "CAP"))
        page = self.documents("rendiconto")[0]
        self.assertNotIn("Rel v2", page)
        self.assertIn("Attività di commessa", page)
        texts = self.home / "giornate.json"
        texts.write_text('{"2026-11-10": "Stesura della relazione"}', encoding="utf-8")
        self.run_command("descrivi", "CAP", "--da", str(texts))
        self.run_command("rendiconto", "CAP")
        self.assertIn("Stesura della relazione", self.documents("rendiconto")[0])
        self.run_command("descrivi", "CAP", code=1)

    def test_analysis_can_be_turned_off(self):
        self.run_command("imposta", "analisi", "no")
        with mock.patch.object(analysis, "ask", side_effect=AssertionError("era spenta")):
            self.run_command("lavora")
        self.assertFalse((self.home / "dati" / "stato" / "ultimo_errore.json").exists())
        self.assertEqual(self.dashboard()["commesse"][0]["attivita"][0]["nome"], attribution.GENERIC)

    def test_the_assistant_in_use_can_answer(self):
        self.add_recent_work()
        question = self.run_command("analisi", "--domanda")
        self.assertIn("1 A 2", question)
        self.assertIn("il cliente è l'impresa Verdi", question)
        answer = self.home / "risposta.json"
        answer.write_text(self.ANSWER, encoding="utf-8")
        self.assertIn("1 attività con un nome nuovo, 1 proposte", self.run_command("analisi", "--risposta", str(answer)))
        self.assertIn("Relazione", self.run_command("attivita", "CAP"))
        self.assertIn("Niente di nuovo", self.run_command("analisi", "--domanda"))
        self.assertIn("1 A Varie", self.run_command("analisi", "--domanda", "--tutto"))

    def test_activities_can_be_corrected(self):
        self.run_command("commessa", "Altra")
        self.assertIn("non ha l'attività", self.run_command("attivita", "CAP", "--rinomina", "Boh", "Calcolo", code=1))
        self.run_command("attivita", "CAP", "--rinomina", "Varie", "Calcolo")
        self.assertIn("Calcolo", self.run_command("attivita", "CAP"))
        self.run_command("attivita", "CAP", "--rinomina", "Calcolo", "Varie")  # si può tornare indietro
        self.assertIn("Varie", self.run_command("attivita", "CAP"))
        self.run_command("attivita", "CAP", "--sposta", "Varie", "Altra")
        moved = json.loads(self.run_command("attivita", "--json"))
        self.assertEqual(list(moved), ["Altra"])
        self.run_command("registra", "Altra", "2", "--attivita", "Sopralluogo")
        self.assertIn("Sopralluogo", self.run_command("attivita", "Altra"))

    def test_schedule(self):
        with mock.patch.object(automation, "_run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
            self.assertIn("ogni 2 ore", self.run_command("attiva", "--ogni", "2"))
            self.assertTrue(automation.is_scheduled())
            self.assertIn("attivo", self.run_command("stato"))
            copy = automation.installed_program()
            result = subprocess.run([sys.executable, str(copy), "stato"], capture_output=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.run_command("attiva", "--togli")
            self.assertGreaterEqual(run.call_count, 2)
        self.assertFalse(automation.is_scheduled())

    def test_data_of_the_previous_name_is_kept(self):
        del os.environ["GESTIONALE_HOME"]
        old = self.home / ".capocommessa"
        old.mkdir()
        (old / "impostazioni.json").write_text('{"tariffa": 75}', encoding="utf-8")
        self.assertIn("75", self.run_command("stato"))
        self.assertTrue((self.home / ".gestionale" / "impostazioni.json").exists())
        self.assertTrue((old / "impostazioni.json").exists())

    def speak(self, code):
        os.environ["GESTIONALE_LINGUA"] = code

    def test_full_cycle_in_english(self):
        self.speak("en")
        self.run_command("set", "rate", "60")
        self.run_command("set", "currency", "$")
        self.assertIn("client = Smith Ltd", self.run_command("job", "CAP", "--client", "Smith Ltd", "--basis", "product", "--status", "in progress"))
        card = {
            "description": "Check of the beam",
            "deliverables": [{"name": "Report", "quantity": 2, "unit": "drawings", "price": 1250.5, "status": "ready"}],
            "adjustments": [{"reason": "Urgent job", "percent": 10}],
            "excluded": ["Site supervision"],
        }
        source = self.home / "card.json"
        source.write_text(json.dumps(card), encoding="utf-8")
        self.assertIn("$2,751.10", self.run_command("product", "CAP", "--file", str(source)))
        saved = json.loads(self.run_command("product", "CAP", "--json"))
        self.assertEqual((saved["deliverables"][0]["status"], saved["deliverables"][0]["unit"]), ("ready", "drawings"))
        source.write_text(json.dumps(saved), encoding="utf-8")
        self.run_command("product", "CAP", "--file", str(source))  # ciò che esce si può ricaricare
        self.run_command("quote", "CAP", "--with-prices")
        page = self.documents("quote")[0]
        for text in ('lang="en-GB"', "What is included", "Not included", "$2,751.10", "Signature for acceptance", "2 drawings"):
            self.assertIn(text, page)
        self.assertNotRegex(page, "Offerta|Importi|Firma|Cosa comprende")
        self.assertIn("is not one of: hours, product, both", self.run_command_exit("job", "CAP", "--basis", "boh"))
        self.assertIn("I do not know the job", self.run_command("price", "Nothing", code=1))
        self.run_command("log", "CAP", "1:30", "--date", "2026-11-11", "--type", "fix", "--note", "Phone call")
        self.assertIn("Fix", self.run_command("days"))
        summary = json.loads(self.run_command("summary", "--json"))
        self.assertEqual((summary["jobs"][0]["job"], summary["jobs"][0]["basis"]), ("CAP", "product"))
        # Gli stessi dati, letti in italiano.
        self.speak("it")
        self.assertIn("Correzione", self.run_command("giornate"))
        self.assertIn("criterio = prodotto", self.run_command("commessa", "CAP"))

    def run_command_exit(self, *arguments):
        errors = io.StringIO()
        with redirect_stderr(errors), self.assertRaises(SystemExit):
            gestionale.main(list(arguments))
        return errors.getvalue()

    def test_dashboard_speaks_the_language(self):
        self.run_command("update")
        for code, words in (("en", "Job dashboard"), ("de", "Auftragsübersicht"), ("es", "Panel de encargos")):
            self.speak(code)
            self.run_command("job", "CAP", "--deadline", "yesterday")
            page = (self.home / "dati" / "cruscotto.html").read_text(encoding="utf-8")
            self.assertIn(f"<title>{words}</title>", page)
            self.assertNotRegex(page, r"%[A-Z]+%|\{\{[A-Z]")
        self.assertIn(["critico", "Vencido hace 1 día"], self.dashboard()["commesse"][0]["avvisi"])
        self.assertEqual(self.dashboard()["commesse"][0]["attivita"][0]["nome"], "Varios")

    def test_a_client_can_have_another_language(self):
        self.run_command("imposta", "tariffa", "50")
        self.run_command("commessa", "CAP", "--lingua", "Français")
        self.assertIn("Documento:", self.run_command("rendiconto", "CAP"))  # a chi lavora si parla in italiano
        page = self.documents("rendiconto")[0]
        self.assertIn("Relevé de travaux", page)
        self.assertIn("Total des heures", page)
        self.run_command("rendiconto", "CAP", "--lingua", "de")
        self.assertIn("Leistungsnachweis", self.documents("rendiconto")[0])

    def test_taxes_outside_italy(self):
        self.speak("en")
        for key, value in (("tax_scheme", "simple"), ("tax_rate", "8.1%"), ("tax_name", "MWST"), ("currency", "CHF")):
            self.run_command("set", key, value)
        output = self.run_command("invoice", "CAP", "--amount", "1000")
        self.assertRegex(output, r"MWST 8.1%\s+CHF 81.00")
        self.assertRegex(output, r"Amount due\s+CHF 1,081.00")

    def test_a_new_language_needs_no_code(self):
        self.speak("")
        template = self.home / "ja.json"
        self.assertIn("ja", self.run_command("language", "ja", "--template", str(template)))
        texts = json.loads(template.read_text(encoding="utf-8"))
        texts["@"].update({"name": "日本語", "locale": "ja-JP", "date": "%Y/%m/%d"})
        texts["Quote"] = "見積書"
        texts["Hours: {n} × {rate}"] = "segnaposto persi"
        del texts["Status"]
        template.write_text(json.dumps(texts), encoding="utf-8")
        self.assertIn("2 left in English", self.run_command("language", "ja", "--load", str(template)))
        self.run_command("set", "rate", "50")
        self.run_command("job", "CAP", "--planned-hours", "4")
        self.run_command("quote", "CAP")
        page = self.documents("quote")[0]
        self.assertIn("見積書", page)
        self.assertIn("Hours: 4.00 × €50.00", page)
        self.assertIn("not there yet", self.run_command("language", "xx", code=1))
        self.run_command("language", "auto")

    def test_language_is_remembered_for_scheduled_work(self):
        self.run_command("update")
        self.speak("")
        with mock.patch.object(i18n, "detect", lambda: "fr"):
            self.run_command("status")
        with mock.patch.object(i18n, "detect", lambda: ""):
            self.run_command("status")
            self.assertEqual(i18n.current(), "fr")

    def test_input_formats(self):
        self.assertEqual(gestionale.parse_hours("1:30"), 1.5)
        self.assertEqual(gestionale.parse_hours("1h30"), 1.5)
        self.assertEqual(gestionale.parse_hours("45m"), 0.75)
        self.assertEqual(gestionale.parse_hours("2,5"), 2.5)
        self.assertEqual(gestionale.parse_hours("3h"), 3)
        self.assertEqual(gestionale.parse_number("1.234,56"), 1234.56)
        self.assertEqual(gestionale.parse_day("ieri"), date.today() - timedelta(days=1))


class Team(unittest.TestCase):
    """Due persone sulla stessa commessa, ognuna con il suo computer e il suo strumento."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.home = Path(self.temporary.name)
        self.saved = dict(os.environ)
        self.common = self.home / "Comune"
        self.common.mkdir()
        os.environ.pop("CLAUDE_CODE_REMOTE", None)
        os.environ.pop(analysis.GUARD, None)
        os.environ.pop(analysis.CLAUDE_PATH, None)
        reading = mock.patch.object(gestionale.limits, "refresh")
        reading.start()
        self.addCleanup(reading.stop)
        self.work("anna", "Claude Code", "/lavori/Ponte Rossi", "relazione/a.docx", day=10, requests=12)
        self.work("anna", "Claude Code", "/lavori/Ponte Rossi", "tavole/a.dxf", day=11, requests=6)
        self.work("luca", "Codex", "/home/luca/ponte-rossi", "tavole/b.dxf", day=10, requests=18)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)
        i18n.use("it")
        self.temporary.cleanup()

    def work(self, person, tool, folder, file, day, requests):
        """Una richiesta ogni dieci minuti: sei fanno un'ora, più i due minuti di margine all'inizio e alla fine."""
        lines = []
        for index in range(requests):
            hour, minute = divmod(index * 10, 60)
            asked, done = iso(9 + hour, minute, day=day), iso(9 + hour, minute + 9, day=day)
            if tool == "Codex":
                lines.append({"type": "event_msg", "timestamp": asked, "payload": {"type": "user_message", "message": f"segreto {index}"}})
                lines.append({"type": "event_msg", "timestamp": done, "payload": {"type": "patch_apply_end", "changes": {f"{folder}/{file}": {}}}})
            else:
                call = {"type": "tool_use", "name": "Edit", "input": {"file_path": f"{folder}/{file}"}}
                usage = {"output_tokens": 100}
                lines.append({"type": "user", "timestamp": asked, "cwd": folder, "message": {"role": "user", "content": f"segreto {index}"}})
                lines.append({"type": "assistant", "timestamp": done, "cwd": folder, "message": {"id": f"{day}-{index}", "content": [call], "usage": usage}})
        if tool == "Codex":
            path = self.home / person / ".codex" / "sessions" / f"rollout-{day}.jsonl"
            lines.insert(0, {"type": "session_meta", "timestamp": iso(9, day=day), "payload": {"id": f"c{day}", "cwd": folder}})
        else:
            path = self.home / person / ".claude" / "projects" / "p" / f"s{day}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("\n".join(map(json.dumps, lines)), encoding="utf-8")

    def run_as(self, person, *arguments, code=0):
        home = self.home / person
        os.environ.update(
            {
                "HOME": str(home),
                "USERPROFILE": str(home),
                "GESTIONALE_HOME": str(home / "dati"),
                "CLAUDE_CONFIG_DIR": str(home / ".claude"),
                "CODEX_HOME": str(home / ".codex"),
            }
        )
        output = io.StringIO()
        errors = io.StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            result = gestionale.main(list(arguments))
        self.assertEqual(result, code, errors.getvalue())
        return output.getvalue() + errors.getvalue()

    def share(self):
        self.run_as("anna", "imposta", "arrotonda_min", "0")
        self.run_as("anna", "imposta", "tariffa", "60")
        self.run_as("anna", "commessa", "Ponte Rossi", "--prezzo", "4000", "--ore-previste", "8")
        self.run_as("anna", "consegna", "Ponte Rossi", "Relazione", "--prezzo", "3000")
        self.run_as("anna", "consegna", "Ponte Rossi", "Tavole", "--prezzo", "1000")
        for person, project in (("anna", "Ponte Rossi"), ("luca", "ponte-rossi")):
            self.run_as(person, "aggiorna")
            self.run_as(person, "imposta", "persona", person.capitalize())
            self.run_as(person, "imposta", "cartella_comune", str(self.common))
            self.run_as(person, "commessa", project, "--condivisa", "sì")

    def people(self, person="anna", project="ponte"):
        return {row["persona"]: row for row in json.loads(self.run_as(person, "gruppo", project, "--json"))["commesse"][0]["persone"]}

    def test_one_quote_for_two_people(self):
        self.share()
        found = self.people()
        self.assertEqual({name: row["strumenti"] for name, row in found.items()}, {"Anna": ["Claude Code"], "Luca": ["Codex"]})
        anna, luca = found["Anna"], found["Luca"]
        self.assertAlmostEqual(anna["ore"] + luca["ore"], 6.15, places=1)
        # La relazione l'ha fatta Anna; le tavole si dividono secondo le ore che ognuno ci ha messo.
        drawings = {row["nome"]: row["ore"] for row in anna["attivita"]}["Tavole"]
        expected = 3000 + 1000 * drawings / (drawings + luca["ore"])
        self.assertAlmostEqual(anna["importo"], expected, places=0)
        self.assertAlmostEqual(anna["importo"] + luca["importo"], 4000, places=2)
        review = json.loads(self.run_as("anna", "consuntivo", "ponte", "--json"))[0]
        self.assertAlmostEqual(review["ore_usate"], anna["ore"] + luca["ore"], places=3)
        self.assertIn("Luca", self.run_as("anna", "giornate"))

    def test_only_totals_are_shared(self):
        self.share()
        self.run_as("luca", "commessa", "ponte-rossi", "--cliente", "Impresa Verdi", "--tariffa", "7773")
        self.run_as("luca", "registra", "ponte-rossi", "1", "--nota", "telefonata riservata")
        files = list(self.common.rglob("*"))
        self.assertEqual(len([path for path in files if path.is_file()]), 2)
        self.assertEqual(len([path for path in files if path.is_dir()]), 1)  # nomi diversi, stessa commessa
        for path in files:
            if path.is_file():
                text = path.read_text(encoding="utf-8")
                content = json.loads(text)
                # Il codice del computer è casuale: può contenere qualsiasi cifra.
                text = text.replace(content["computer"], "")
                for private in ("segreto", "riservata", "Verdi", "4000", "7773", ".dxf", "/lavori", "/home"):
                    self.assertNotIn(private, text)
                allowed = {"programma", "formato", "persona", "computer", "commessa", "aggiornato", "regole", "preventivo", "ore_previste", "scadenza", "giornate", "consegnate"}
                self.assertEqual(set(content) - allowed, set())
                fields = {"data", "tipo", "revisione", "ore", "ore_ia_sola", "richieste", "strumenti", "attivita"}
                self.assertEqual({key for row in content["giornate"] for key in row}, fields)

    def test_who_does_not_hold_the_quote_invoices_only_his_hours(self):
        self.share()
        self.run_as("luca", "imposta", "tariffa", "40")
        self.run_as("luca", "imposta", "arrotonda_min", "0")
        result = json.loads(self.run_as("luca", "riepilogo", "--json"))["progetti"][0]
        own = self.people("luca")["Luca"]
        self.assertAlmostEqual(result["ore_fatturabili"], own["ore"], places=1)
        self.assertGreater(result["ore_misurate"], own["ore"] + 2)
        self.assertEqual(own["importo"], None)
        self.assertIn("Il preventivo lo tiene Anna", self.run_as("luca", "gruppo"))
        review = json.loads(self.run_as("luca", "consuntivo", "--json"))[0]
        self.assertEqual(review["ore_previste"], 8)  # le ore previste valgono per tutti
        self.run_as("luca", "commessa", "ponte-rossi", "--capofila", "sì")
        result = json.loads(self.run_as("luca", "riepilogo", "--json"))["progetti"][0]
        self.assertGreater(result["ore_fatturabili"], own["ore"] + 2)

    def test_rate_of_each_person(self):
        self.share()
        self.run_as("anna", "commessa", "Ponte Rossi", "--criterio", "ore", "--persona", "luca", "--tariffa", "30")
        found = self.people()
        anna, luca = found["Anna"], found["Luca"]
        self.assertAlmostEqual(anna["importo"], round(anna["ore_fatturabili"], 2) * 60, delta=1)
        self.assertAlmostEqual(luca["importo"], round(luca["ore_fatturabili"], 2) * 30, delta=1)
        self.run_as("anna", "rendiconto", "Ponte Rossi")
        page = next((self.home / "anna" / "dati" / "documenti").glob("rendiconto*.html")).read_text(encoding="utf-8")
        self.assertIn("× 60,00 €", page)
        self.assertIn("× 30,00 €", page)
        self.assertNotIn("Luca", page)  # al cliente non si dice chi ha fatto cosa
        self.run_as("anna", "imposta", "nota_ia", "sì")
        self.run_as("anna", "rendiconto", "Ponte Rossi")
        page = next((self.home / "anna" / "dati" / "documenti").glob("rendiconto*.html")).read_text(encoding="utf-8")
        self.assertIn("Claude Code, Codex", page)  # ma con quali strumenti sì
        self.run_as("anna", "rendiconto", "Ponte Rossi", "--interno")
        page = next((self.home / "anna" / "dati" / "documenti").glob("scheda*.html")).read_text(encoding="utf-8")
        self.assertIn("Luca", page)
        self.run_as("anna", "commessa", "Ponte Rossi", "--persona", "Luca", code=1)

    def test_revisions_of_the_job_apply_to_everyone(self):
        self.share()
        self.run_as("anna", "commessa", "Ponte Rossi", "--revisioni-incluse", "0")
        self.run_as("anna", "revisione", "Ponte Rossi", "--data", "10/11/2026")
        self.run_as("anna", "revisione", "Ponte Rossi", "--chiudi", "--data", "10/11/2026")
        result = json.loads(self.run_as("anna", "riepilogo", "--json"))["progetti"][0]
        kinds = {(item["data"], item.get("persona", ""), item["tipo"]) for item in result["giornate"]}
        self.assertIn(("2026-11-10", "Luca", "revisione"), kinds)
        self.assertIn(("2026-11-11", "", "lavoro"), kinds)

    def test_colleague_without_the_program(self):
        self.run_as("anna", "aggiorna")
        self.run_as("anna", "registra", "Ponte Rossi", "2", "--persona", "Marta", "--attivita", "Computo", "--data", "10/11/2026")
        found = self.people()
        self.assertEqual((found["Marta"]["ore"], found["Marta"]["strumenti"]), (2.0, []))
        self.assertIn("Marta", self.run_as("anna", "voci"))
        self.assertNotIn("Marta", self.run_as("anna", "pc"))

    def test_own_costs_stay_out_of_the_work_of_others(self):
        self.share()
        self.run_as("anna", "imposta", "pc_prezzo", "1800")
        self.run_as("anna", "imposta", "abbonamenti_mensili", "100")
        anna = self.people()["Anna"]
        computer = json.loads(self.run_as("anna", "pc", "--json"))["progetti"]
        self.assertAlmostEqual(computer[0]["ore_pc"], anna["ore"], places=2)
        self.assertEqual([item["progetto"] for item in json.loads(self.run_as("anna", "token", "--json"))["progetti"]], ["Ponte Rossi"])
        self.assertEqual(json.loads(self.run_as("anna", "riepilogo", "--json"))["progetti"][0]["quota_ia"], 100.0)

    def test_delivery_by_a_colleague_waits_for_confirmation(self):
        self.share()
        self.run_as("luca", "consegna", "ponte-rossi", "Tavole", "--stato", "consegnata", "--data", "11/11/2026")
        self.run_as("anna", "aggiorna")
        self.run_as("anna", "aggiorna")
        waiting = json.loads(self.run_as("anna", "proposte", "--json"))
        self.assertEqual(len(waiting), 1)
        self.assertIn("Segnalata da Luca", self.run_as("anna", "proposte"))
        self.run_as("anna", "conferma", "tutte")
        self.run_as("luca", "aggiorna")
        self.assertIn("Niente da confermare", self.run_as("luca", "proposte"))

    def test_shared_folder_out_of_reach(self):
        self.share()
        before = self.people()
        self.common.rename(self.home / "Spenta")
        self.assertEqual(self.people(), before)
        self.assertIn("non si raggiunge", self.run_as("anna", "gruppo"))
        self.assertFalse(self.common.exists())  # mai ricreata: non sarebbe in comune con nessuno
        (self.home / "Spenta").rename(self.common)
        self.assertNotIn("non si raggiunge", self.run_as("anna", "gruppo"))

    def test_half_copied_file_keeps_the_previous_one(self):
        self.share()
        before = self.people()
        path = next(self.common.rglob("Luca-*.json"))
        complete = path.read_text(encoding="utf-8")
        path.write_text(complete[:200], encoding="utf-8")
        self.assertEqual(self.people(), before)
        path.unlink()
        self.assertEqual(list(self.people()), ["Anna"])

    def test_stop_sharing(self):
        self.share()
        self.run_as("luca", "commessa", "ponte-rossi", "--condivisa", "no")
        self.assertEqual([path.name.split("-")[0] for path in self.common.rglob("*.json")], ["Anna"])
        self.assertEqual(list(self.people()), ["Anna"])

    def test_by_file_instead_of_the_folder(self):
        self.run_as("anna", "aggiorna")
        self.run_as("luca", "aggiorna")
        self.assertIn("chi sei", self.run_as("luca", "gruppo", "ponte", "--esporta", str(self.home), code=1))
        self.run_as("luca", "imposta", "persona", "Luca")
        self.run_as("luca", "gruppo", "ponte", "--esporta", str(self.home))
        file = str(next(self.home.glob("*.gestionale.json")))
        self.assertIn("Luca su Ponte Rossi", self.run_as("anna", "importa", file))
        self.run_as("anna", "importa", file)
        self.assertAlmostEqual(self.people()["Luca"]["ore"], self.people("luca")["Luca"]["ore"], places=3)
        self.assertIn("le tue ore ci sono già", self.run_as("luca", "importa", file, code=1))
        self.run_as("anna", "gruppo", "ponte", "--togli", "luca")
        self.assertNotIn("Luca", self.people())
        self.run_as("anna", "gruppo", "ponte", "--togli", "luca", code=1)

    def test_sharing_needs_a_name_and_a_folder(self):
        self.run_as("luca", "aggiorna")
        text = self.run_as("luca", "commessa", "ponte-rossi", "--condivisa", "sì", code=1)
        self.assertIn("imposta persona", text)
        self.assertIn("imposta cartella_comune", text)
        self.run_as("luca", "imposta", "cartella_comune", str(self.home / "manca"), code=1)
        self.assertIn("imposta persona", self.run_as("luca", "gruppo"))

    def test_different_names_are_linked(self):
        self.share()
        self.run_as("luca", "commessa", "ponte-rossi", "--condivisa", "Viadotto A1")
        names = [item["commessa"] for item in json.loads(self.run_as("anna", "gruppo", "--json"))["commesse"]]
        self.assertEqual(names, ["Ponte Rossi"])
        self.assertNotIn("Luca", self.people())
        self.run_as("anna", "commessa", "Ponte Rossi", "--condivisa", "viadotto a1")
        self.assertIn("Luca", self.people())

    def test_files_from_others_are_not_trusted(self):
        good = {"programma": "gestionale", "formato": 1, "persona": "Luca", "computer": "abc", "commessa": "CAP", "aggiornato": "2026-11-10"}
        day = {"data": "2026-11-10", "tipo": "lavoro", "ore": 3, "attivita": [{"nome": "x" * 500, "ore": 3, "token": {"Codex": [1, 2, 3], "y": "no"}}]}
        rows = [day, {**day, "ore": 1e9}, {**day, "data": "ieri"}, {**day, "tipo": "altro"}, "testo", {**day, "ore": "tre", "attivita": 5}]
        found = team.clean({**good, "giornate": rows, "consegnate": "no", "regole": 3})
        self.assertEqual([row["ore"] for row in found["giornate"]], [3.0, 0.0, 0.0])
        self.assertEqual(len(found["giornate"][0]["attivita"][0]["nome"]), 60)
        self.assertEqual(found["giornate"][0]["attivita"][0]["token"], {"Codex": [1, 2, 3]})
        for wrong in (None, [], {}, {**good, "formato": 9}, {**good, "persona": ""}, {**good, "aggiornato": "x"}):
            self.assertIsNone(team.clean(wrong))

    def test_warns_when_breaks_are_counted_differently(self):
        self.share()
        self.run_as("luca", "imposta", "pausa_max_min", "40")
        self.assertIn("Luca conta le pause in un altro modo", self.run_as("anna", "gruppo"))

    def test_people_in_the_dashboard(self):
        self.share()
        self.run_as("anna", "cruscotto")
        page = (self.home / "anna" / "dati" / "cruscotto.html").read_text(encoding="utf-8")
        data = json.loads(re.search(r'<script[^>]*id="data"[^>]*>(.*?)</script>', page, re.S).group(1)) if 'id="data"' in page else None
        self.assertIn("Luca", page)
        if data:
            job = data["commesse"][0]
            self.assertEqual(len(job["persone"]), 2)
            self.assertLess(job["mie_settimana"], job["ore_totali"])


class Languages(unittest.TestCase):
    """Testi completi in ogni lingua, numeri e date nello stile giusto, parole accettate ovunque."""

    SCRIPTS = ROOT / "skills" / "gestionale" / "scripts"

    def tearDown(self):
        i18n.use("it")

    def used(self, path):
        """I testi passati a t(), plural() e is_word()."""
        found = set()
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            name = getattr(node.func, "id", getattr(node.func, "attr", "")) if isinstance(node, ast.Call) else ""
            if name not in ("t", "plural", "is_word"):
                continue
            for argument in node.args[: 2 if name == "plural" else 1]:
                parts = [argument.body, argument.orelse] if isinstance(argument, ast.IfExp) else [argument]
                found |= {part.value for part in parts if isinstance(part, ast.Constant)}
        return found

    def test_every_text_is_translated(self):
        everything = set(names.VALUES.values()) | set(dashboard.texts(dashboard.TEMPLATE.read_text(encoding="utf-8")))
        shown = set(everything)
        for path in self.SCRIPTS.rglob("*.py"):
            everything |= self.used(path)
            if path.name in ("report.py", "dashboard.py", "pricing.py"):
                shown |= self.used(path)
        reference = set(i18n.catalog("en")) - {i18n.FORMAT}
        self.assertEqual(shown - reference, set(), "mancano in en.json")
        self.assertEqual(reference - everything, set(), "non servono più")
        self.assertEqual(everything - set(i18n.catalog("it")), set(), "mancano in it.json")
        for code in i18n.codes():
            texts = i18n.catalog(code)
            self.assertEqual(reference - set(texts), set(), code)
            for key, value in texts.items():
                if key != i18n.FORMAT:
                    self.assertEqual(i18n.placeholders(key), i18n.placeholders(value), (code, key))

    def test_formats(self):
        day = date(2026, 12, 8)
        expected = {
            "it": ("1.234,50 €", "08/12/2026"),
            "en": ("€1,234.50", "08 Dec 2026"),
            "fr": ("1\u202f234,50 €", "08/12/2026"),
            "de": ("1.234,50 €", "08.12.2026"),
        }
        for code, (amount, shown) in expected.items():
            i18n.use(code)
            self.assertEqual((i18n.money(1234.5, "€"), i18n.show_date(day)), (amount, shown))
        i18n.use("en")
        self.assertEqual((i18n.money(-5, "$"), i18n.money(5, "CHF"), i18n.money(5, "R$")), ("-$5.00", "CHF 5.00", "R$ 5.00"))

    def test_numbers_are_understood_either_way(self):
        for code in ("it", "en"):
            i18n.use(code)
            for text in ("1.234,56", "1,234.56", "1234.56", "1234,56", "€ 1.234,56", "1 234,56 €"):
                self.assertEqual(i18n.parse_number(text), 1234.56, (code, text))
            self.assertEqual((i18n.parse_number("1,5"), i18n.parse_number("1.5")), (1.5, 1.5))
            self.assertIsNone(i18n.parse_number("mille"))
        self.assertEqual((i18n.parse_number("1,250"), i18n.parse_number("1.250")), (1250, 1.25))
        i18n.use("it")
        self.assertEqual((i18n.parse_number("1.250"), i18n.parse_number("1,250")), (1250, 1.25))

    def test_dates_are_understood_either_way(self):
        today = date.today()
        for text in ("oggi", "today", "heute", "Aujourd'hui", "hoy"):
            self.assertEqual(i18n.parse_date(text), today, text)
        self.assertEqual(i18n.parse_date("3/4/2026"), date(2026, 4, 3))
        i18n.use("en")
        self.assertIsNone(i18n.parse_date("3/4/2026"))  # aprile o marzo? meglio chiedere
        self.assertEqual(i18n.parse_date("12/18/2026"), date(2026, 12, 18))
        self.assertEqual(i18n.parse_date("18 Dec 2026"), date(2026, 12, 18))
        self.assertIsNone(i18n.parse_date("31/02/2026"))

    def test_language_of_the_computer(self):
        clean = {name: "" for name in ("LC_ALL", "LC_MESSAGES", "LANG")}
        with mock.patch.object(i18n, "_windows_language", lambda: ""), mock.patch.object(i18n, "_mac_language", lambda: ""):
            for value, expected in (("de_AT.UTF-8", "de"), ("pt_BR.UTF-8", "pt"), ("ja_JP.UTF-8", "en"), ("C.UTF-8", ""), ("", "")):
                with mock.patch.dict(os.environ, {**clean, "LANG": value}):
                    self.assertEqual(i18n.detect(), expected, value)

    def test_every_command_and_option_has_an_english_name(self):
        for code in ("it", "en"):
            i18n.use(code)
            parser = gestionale.build_parser()
            commands = parser._subparsers._group_actions[0].choices
            for italian, english in names.COMMANDS.items():
                self.assertIs(commands[italian], commands[english])
            for command in set(commands.values()):
                for action in command._actions:
                    for flag in action.option_strings:
                        known = {*names.OPTIONS, *names.OPTIONS.values(), "-h", "--help", "--json", "--logo"}
                        self.assertIn(flag, known)
        for key in {**storage.DEFAULT_CONFIG, **storage.DEFAULT_PROJECT}:
            if key != "progetti":
                self.assertIn(key, names.SETTINGS)


class Branding(unittest.TestCase):
    def test_any_brand_color_stays_readable(self):
        for color in ("#ffff00", "#0f5c6e", "#ffffff", "#000000", "#e30613"):
            for surface in ("#ffffff", "#1a1f24"):
                adjusted = branding.readable(color, surface)
                ratio = branding.contrast(branding._channels(adjusted), branding._channels(surface))
                self.assertGreaterEqual(ratio, 4.5, (color, surface))

    def test_wrong_files_are_refused(self):
        with self.assertRaises(storage.GestionaleError):
            branding._kind(b"%PDF-1.7")
        self.assertEqual(branding._kind(b'<?xml version="1.0"?><svg/>'), "svg")


class Package(unittest.TestCase):
    def test_listing_icon_is_a_square_png(self):
        manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        content = (ROOT / manifest["icon"]).read_bytes()
        self.assertEqual(content[:8], b"\x89PNG\r\n\x1a\n")
        width, height = int.from_bytes(content[16:20], "big"), int.from_bytes(content[20:24], "big")
        self.assertEqual(width, height)
        self.assertGreaterEqual(width, 512)

    def test_versions_match(self):
        versions = {gestionale.__version__}
        for name in (".claude-plugin/plugin.json", ".codex-plugin/plugin.json", "gemini-extension.json"):
            versions.add(json.loads((ROOT / name).read_text(encoding="utf-8"))["version"])
        skill = (ROOT / "skills" / "gestionale" / "SKILL.md").read_text(encoding="utf-8")
        versions.add(skill.split('version: "', 1)[1].split('"', 1)[0])
        self.assertEqual(len(versions), 1, versions)

    def test_running_leaves_no_trace_in_the_package(self):
        # Gemini CLI disattiva un'estensione se trova nella sua cartella file nuovi.
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder) / "scripts"
            shutil.copytree(ROOT / "skills" / "gestionale" / "scripts", copy, ignore=shutil.ignore_patterns("__pycache__"))
            environment = {**os.environ, "GESTIONALE_HOME": str(Path(folder) / "dati")}
            environment.pop("PYTHONDONTWRITEBYTECODE", None)
            command = [sys.executable, str(copy / "gestionale.py"), "proposte"]
            subprocess.run(command, check=True, capture_output=True, env=environment)
            self.assertEqual(list(copy.rglob("__pycache__")), [])

    def test_hooks_point_to_the_program(self):
        program = "skills/gestionale/scripts/gestionale.py"
        self.assertTrue((ROOT / program).exists())
        for name, events in (("hooks", {"SessionStart", "SessionEnd"}), ("claude", {"Stop"}), ("codex", {"SessionStart", "Stop", "SessionEnd"})):
            content = json.loads((ROOT / "hooks" / f"{name}.json").read_text(encoding="utf-8"))["hooks"]
            self.assertEqual(set(content), events)
            for groups in content.values():
                handler = groups[0]["hooks"][0]
                self.assertEqual(handler["command"].count(f'/{program}" automatico;'), 2)
                self.assertTrue(handler["command"].endswith("exit 0"))
                self.assertNotIn("timeout", handler)  # secondi per Claude Code, millisecondi per Gemini

    def test_every_command_is_documented(self):
        italian = (ROOT / "docs" / "it" / "comandi.md").read_text(encoding="utf-8")
        english = (ROOT / "skills" / "gestionale" / "references" / "commands.md").read_text(encoding="utf-8")
        for command, translated in names.COMMANDS.items():
            self.assertIn(f"`{command}", italian)
            self.assertIn(f"`{translated}", english)
        for key in storage.DEFAULT_CONFIG:
            if key != "progetti":
                self.assertIn(f"`{key}`", italian)
                self.assertIn(f"`{names.SETTINGS[key]}`", english)

    def test_links_between_documents_work(self):
        for page in (*ROOT.glob("*.md"), *ROOT.glob("docs/**/*.md"), *ROOT.glob("skills/**/*.md")):
            for target in re.findall(r"\]\(([^)#:]+)(?:#[^)]*)?\)", page.read_text(encoding="utf-8")):
                self.assertTrue((page.parent / target).exists(), f"{page.name}: {target}")


if __name__ == "__main__":
    unittest.main()
