"""Cruscotto: una pagina sola, aggiornata a ogni raccolta, con ogni commessa giorno per giorno."""

from __future__ import annotations

import json
import os
import re
from collections import defaultdict
from datetime import date, datetime, timedelta
from html import escape
from pathlib import Path

from . import analysis, branding, limits, pricing, product, report, team, tokens
from . import hours as hr
from .attribution import UNASSIGNED
from .i18n import locale_tag, plural, quantity, show_moment, t
from .names import show
from .storage import data_dir, project_settings

TEMPLATE = Path(__file__).with_name("cruscotto.html")
CHART_DAYS = 30
JOURNAL_DAYS = 60
STILL_AFTER = 10
DEADLINE_SOON = 7


def output_path() -> Path:
    return data_dir() / "cruscotto.html"


def _journal(project: str, days: list, store: dict, entries: dict, settings: dict) -> list:
    """Il giornale della commessa: cosa si è fatto, un giorno per riga, dal più recente."""
    grouped = defaultdict(list)
    for item in days:
        grouped[item.day].append(item)
    delivered = defaultdict(list)
    for item in product.load(entries, project)["consegne"]:
        if item["data_consegna"]:
            delivered[date.fromisoformat(item["data_consegna"])].append(item["nome"])
    rows = []
    for day in sorted(set(grouped) | set(delivered), reverse=True)[:JOURNAL_DAYS]:
        items = grouped.get(day, [])
        kinds = [report.kind_label(item, settings) for item in items if item.kind != hr.WORK]
        rows.append(
            {
                "data": day.isoformat(),
                "ore": round(sum(item.total_ms for item in items) / hr.HOUR, 2),
                "attivita": report.day_description(project, day, items, store, entries, True) if items else "",
                "tipi": sorted(set(kinds)),
                "consegne": delivered.get(day, []),
            }
        )
    return rows


def _activities(project: str, owned: list, card: dict, rate: float, today: date) -> list:
    """Una riga per attività: ore da un lato, consegna dall'altro, unite dal nome."""
    monday = today - timedelta(days=today.weekday())
    week = {item["nome"].lower(): item["ore"] for item in hr.activity_totals(owned, project, monday, today)}
    rows = {}
    for item in hr.activity_totals(owned, project):
        rows[item["nome"].lower()] = {
            "nome": show(item["nome"]),
            "dettaglio": "",
            "ore": round(item["ore"], 2),
            "ore_settimana": round(week.get(item["nome"].lower(), 0.0), 2),
            "richieste": item["richieste"],
            "ultima": item["al"].isoformat(),
            "stato": "",
            "data": "",
            "importo": None,
        }
    for item in card["consegne"]:
        row = rows.setdefault(
            item["nome"].lower(),
            {"nome": item["nome"], "ore": 0.0, "ore_settimana": 0.0, "richieste": 0, "ultima": ""},
        )
        row.update(
            {
                "nome": item["nome"],
                "dettaglio": item["dettaglio"],
                "stato": item["stato"],
                "data": item["data_consegna"],
                "importo": product.item_amount(item, rate),
            }
        )
    return sorted(rows.values(), key=lambda row: (-row["ore"], row["nome"].lower()))


def _due(left: int) -> str:
    if left == 0:
        return t("Due today")
    return plural("Due tomorrow", "Due in {n} days", left)


def _alerts(summary: dict, settings: dict, today: date) -> list:
    """Cosa richiede attenzione: (gravità, testo)."""
    if summary["stato"] != "in corso" or summary["interno"]:
        if summary["stato"] == "conclusa" and (summary["da_fatturare"] or 0) > 0.5:
            return [["attenzione", t("Closed, but with amounts still to invoice")]]
        return []
    alerts = []
    complete = summary["consegne_totali"] and summary["consegne_fatte"] == summary["consegne_totali"]
    if settings["scadenza"] and not complete:
        left = (date.fromisoformat(settings["scadenza"]) - today).days
        if left < 0:
            alerts.append(["critico", plural("Overdue by 1 day", "Overdue by {n} days", -left)])
        elif left <= DEADLINE_SOON:
            alerts.append(["attenzione", _due(left)])
    budget = summary["consuntivo"]
    alerts += [["critico", text] for text in budget["frasi"]]
    if budget["ore_limite"] and not budget["ore_oltre"] and not complete:
        used = budget["ore_usate"] / budget["ore_limite"]
        if used >= 0.8:
            percent = quantity(round(used * 100))
            if budget["ore_previste"]:
                alerts.append(["attenzione", t("{percent}% of the planned hours used", percent=percent)])
            else:
                alerts.append(["attenzione", t("{percent}% of the hours the price covers used", percent=percent)])
    if summary["criterio"] != pricing.BY_HOURS:
        if summary["prezzo"] is None:
            # Può essere normale: a volte l'importo si conosce solo alla fine.
            alerts.append(["nota", t("The deliverables have no price")])
        elif summary["resa"] is not None and summary["resa"] < summary["tariffa_media"] * 0.98 and not budget["esiti"]:
            alerts.append(["critico", t("The price yields less than your rate")])
        if summary["criterio"] == pricing.BY_PRODUCT and summary["ore_extra"] > 0:
            alerts.append(["attenzione", t("{n} extra hours outside the price", n=report.number(summary["ore_extra"]))])
    if summary["revisioni_fatte"] > (settings["revisioni_incluse"] or 0) and settings["revisioni_incluse"] is not None:
        alerts.append(["attenzione", t("More revisions than those included")])
    if complete and (summary["da_fatturare"] or 0) > 0.5:
        alerts.append(["attenzione", t("Work complete: you can invoice")])
    if not complete and summary["ultima_attivita"]:
        idle = (today - date.fromisoformat(summary["ultima_attivita"])).days
        if idle >= STILL_AFTER:
            alerts.append(["nota", t("No activity for {n} days", n=idle)])
    return alerts


def limit_name(minutes: int, tool: str) -> str:
    """Quanto del piano è usato finora, da tutto il lavoro. Il limite è quasi sempre settimanale."""
    length = round(minutes / 1440)
    if length == 7:
        return t("Weekly limit used, {tool}", tool=tool)
    if 28 <= length <= 31:
        return t("Monthly limit used, {tool}", tool=tool)
    return t("{n}-day limit used, {tool}", n=length, tool=tool)


def limit_share(minutes: int, tool: str) -> str:
    """Quanto di un limite intero vale una commessa, anche se il lavoro è durato più settimane."""
    length = round(minutes / 1440)
    if length == 7:
        return t("Of one weekly limit, {tool}", tool=tool)
    if 28 <= length <= 31:
        return t("Of one monthly limit, {tool}", tool=tool)
    return t("Of one {n}-day limit, {tool}", n=length, tool=tool)


def _consumption(project: str, owned: list, days: list, config: dict, plans: dict, today: date) -> dict:
    """Token della commessa e parte dell'abbonamento che si è presa."""
    current = tokens.shares(days, project).get((today.year, today.month), 0.0)
    return {
        "token": tokens.totals(owned)["token"],
        "quota_mese": round(current * 100),
        "quota_ia": pricing.ai_share(days, config, project, None, None),
        "limiti": [
            [limit_share(plans[tool]["minuti"], tool), round(share * 100)]
            for tool, share in tokens.limits_taken(owned, plans).items()
        ],
    }


def _people(days: list, entries: dict, config: dict, project: str) -> list:
    """Chi ha lavorato alla commessa, se non sei solo tu."""
    found = team.people(days, entries, config, project)
    if len(found) < 2:
        return []
    return [
        {
            "nome": row["persona"] or t("You"),
            "strumenti": ", ".join(row["strumenti"]),
            "ore": round(row["ore"], 2),
            "ore_settimana": round(row["ore_settimana"], 2),
            "quota": round(row["quota"] * 100),
            "importo": row["importo"],
        }
        for row in found
    ]


def _summary(project: str, days: list, store: dict, entries: dict, config: dict, today: date) -> dict:
    settings = project_settings(config, project)
    owned = [item for item in days if item.project == project]
    card = product.load(entries, project)
    advice = pricing.advice(days, entries, config, project)
    pending = pricing.to_invoice(days, entries, config, project)
    per_day = defaultdict(float)
    mine = defaultdict(float)
    for item in owned:
        per_day[item.day] += item.total_ms / hr.HOUR
        mine[item.day] += 0.0 if item.person else item.total_ms / hr.HOUR
    monday = today - timedelta(days=today.weekday())
    done, total = product.progress(card)
    revisions = [item for item in entries["revisioni"] if item["progetto"] == project]
    price = None
    if not settings["interno"]:
        base = pricing.statement(days, entries, config, project, None, None)
        if settings["criterio"] == pricing.BY_HOURS or base["prezzo_prodotto"]:
            price = base["compenso"]
    budget = pricing.review(days, entries, config, project)
    budget["frasi"] = pricing.review_texts(budget)
    costs = pricing.computer_costs(owned, config)
    active_days = [day for day, amount in per_day.items() if amount > 0]
    summary = {
        "nome": project,
        "cliente": settings["cliente"],
        "stato": settings["stato"],
        "interno": settings["interno"],
        "criterio": settings["criterio"],
        "scadenza": settings["scadenza"],
        "descrizione": card["descrizione"],
        "ore_oggi": round(per_day.get(today, 0.0), 2),
        "ore_settimana": round(sum(amount for day, amount in per_day.items() if monday <= day <= today), 2),
        "ore_totali": round(sum(per_day.values()), 2),
        "mie_oggi": round(mine.get(today, 0.0), 2),
        "mie_settimana": round(sum(amount for day, amount in mine.items() if monday <= day <= today), 2),
        "persone": _people(days, entries, config, project),
        "ore_extra": round(advice["ore_extra"], 2),
        "ore_previste": settings["ore_previste"],
        "consuntivo": budget,
        "ultima_attivita": max(active_days).isoformat() if active_days else "",
        "attivita": _activities(project, owned, card, settings["tariffa"], today),
        "consegne_fatte": done,
        "consegne_totali": total,
        "prezzo": price,
        "fatturato": pricing.billed_total(entries, project),
        "da_fatturare": pending["da_fatturare"],
        "spese": pricing.money(sum(entry["importo"] for entry in entries["spese"] if entry["progetto"] == project)),
        "resa": advice["resa_oraria"],
        "ore_pc": round(costs["ore_pc"], 2),
        "costo_pc": costs["costo_pc"],
        "ia": {},
        "tariffa": settings["tariffa"],
        "tariffa_media": advice["tariffa_media"],
        "revisioni_fatte": len(revisions),
        "revisioni_incluse": settings["revisioni_incluse"],
        "revisione_aperta": next((item["nota"] or t("Revision {n}", n=item["numero"]) for item in revisions if item.get("al") is None), ""),
        "serie": [
            round(per_day.get(today - timedelta(days=offset), 0.0), 2) for offset in range(CHART_DAYS - 1, -1, -1)
        ],
        "giornale": _journal(project, owned, store, entries, settings),
    }
    summary["avvisi"] = _alerts(summary, settings, today)
    return summary


def alerts_of(names: list, days: list, store: dict, entries: dict, config: dict) -> list:
    """Avvisi importanti di tutte le commesse, per il saluto del mattino."""
    found = []
    today = date.today()
    for name in names:
        for level, text in _summary(name, days, store, entries, config, today)["avvisi"]:
            if level != "nota":
                found.append((0 if level == "critico" else 1, f"{name} ({text})"))
    return [text for _level, text in sorted(found)]


def build_data(names: list, days: list, store: dict, entries: dict, config: dict) -> dict:
    today = date.today()
    projects = [_summary(name, days, store, entries, config, today) for name in names]
    known = limits.readings(store)
    plans = tokens.capacity(store, known)
    for item in projects:
        mine = [day for day in days if not day.person]
        item["ia"] = _consumption(item["nome"], [day for day in mine if day.project == item["nome"]], mine, config, plans, today)
    weight = {"critico": 0, "attenzione": 1, "nota": 2}

    def order(item: dict) -> tuple:
        open_first = 0 if item["stato"] == "in corso" else 1
        worst = min((weight[alert[0]] for alert in item["avvisi"]), default=3)
        recent = item["ultima_attivita"] or "0000"
        return open_first, item["interno"], worst, [-ord(character) for character in recent]

    projects.sort(key=order)
    unassigned = sum(item.total_ms for item in days if item.project == UNASSIGNED) / hr.HOUR
    used = sum(item.pc_ms for item in days) / hr.HOUR
    return {
        "aggiornato": show_moment(datetime.now()),
        "oggi": today.isoformat(),
        "studio": config["studio"],
        "valuta": config["valuta"],
        "formato_valuta": report.euro(8, config).replace(report.number(8), "{n}"),
        "senza_commessa": round(unassigned, 2),
        "pc": {"ore": round(used, 1), "vita": config["pc_ore_vita"]} if config["pc_prezzo"] and config["pc_ore_vita"] else None,
        "piani": [
            [limit_name(reading[-1][0], tool), round(reading[-1][1]), datetime.fromtimestamp(reading[-1][2] / 1000).date().isoformat()]
            for tool, reading in sorted(known.items())
            if reading[-1][2] > datetime.now().timestamp() * 1000
        ],
        "proposte": [
            {"id": item["id"], "commessa": item["commessa"], "testo": analysis.describe_proposal(item, config["valuta"]), "perche": item["perche"]}
            for item in analysis.open_proposals(entries, config)
        ],
        "commesse": projects,
    }


def texts(page: str) -> list:
    """I testi usati nella pagina: t("...") nel programma, {{...}} nell'HTML."""
    return sorted(set(re.findall(r'\bt\("([^"]+)"', page)) | set(re.findall(r"\{\{([A-Z][^{}]*)\}\}", page)))


def write(names: list, days: list, store: dict, entries: dict, config: dict, target: Path | None = None) -> Path:
    data = build_data(names, days, store, entries, config)
    # Un nome che contiene </script> non deve chiudere il blocco dei dati.
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    logo = branding.logo_uri(config["logo"])
    page = TEMPLATE.read_text(encoding="utf-8")
    words = {key: t(key) for key in texts(page)}
    page = re.sub(r"\{\{([A-Z][^{}]*)\}\}", lambda match: escape(t(match.group(1))), page)
    page = page.replace("%LINGUA%", locale_tag())
    page = page.replace("%TESTI%", json.dumps(words, ensure_ascii=False).replace("<", "\\u003c"))
    page = page.replace("%COLORE_CHIARO%", branding.readable(config["colore"], "#ffffff"))
    page = page.replace("%COLORE_SCURO%", branding.readable(config["colore"], "#1a1f24"))
    page = page.replace("%LOGO%", f'<img src="{logo}" alt="">' if logo else "")
    page = page.replace("%DATI%", payload)
    target = target or output_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    temporary.write_text(page, encoding="utf-8")
    os.replace(temporary, target)
    return target
