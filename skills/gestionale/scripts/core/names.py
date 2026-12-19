"""Nomi in inglese di comandi, opzioni, impostazioni, campi e valori.

Nei dati salvati i codici restano quelli italiani: cambiare lingua non cambia il registro.
Da riga di comando e nei file JSON si accettano entrambi.
"""

from __future__ import annotations

from . import i18n

COMMANDS = {
    "aggiorna": "update", "automatico": "auto", "lavora": "run", "attiva": "enable", "stato": "status",
    "imposta": "set", "lingua": "language", "commessa": "job", "lavoro": "work", "prodotto": "product",
    "consegna": "deliverable", "attivita": "activities", "analisi": "analysis", "proposte": "proposals",
    "conferma": "confirm", "scarta": "discard", "listino": "prices", "cruscotto": "dashboard",
    "riepilogo": "summary", "giornate": "days", "sessioni": "sessions", "assegna": "assign", "registra": "log",
    "spesa": "expense", "voci": "entries", "elimina": "delete", "revisione": "revision", "descrivi": "describe",
    "prezzo": "price", "consuntivo": "review", "offerta": "quote", "rendiconto": "statement", "fattura": "invoice",
    "fatturato": "invoiced", "incasso": "received", "pc": "computer", "token": "tokens", "gruppo": "team", "importa": "import", "evento": "event",
}  # fmt: skip

OPTIONS = {
    "--silenzioso": "--quiet", "--ogni": "--every", "--togli": "--remove", "--cliente": "--client",
    "--stato": "--status", "--scadenza": "--deadline", "--criterio": "--basis", "--prezzo": "--price",
    "--senza-prezzo": "--no-price", "--tariffa": "--rate", "--ore-previste": "--planned-hours",
    "--revisioni-incluse": "--included-revisions", "--interna": "--internal", "--ritenuta": "--withholding",
    "--cartella": "--folder", "--parola": "--word", "--studio": "--business", "--recapiti": "--contacts",
    "--elimina": "--delete", "--richieste": "--requests", "--dal": "--from", "--al": "--to", "--mese": "--month",
    "--settimana": "--week", "--oggi": "--today", "--fermo": "--offline", "--da": "--file", "--dettaglio": "--detail",
    "--quantita": "--quantity", "--um": "--unit", "--ore-riferimento": "--reference-hours", "--motivo": "--reason",
    "--data": "--date", "--rinomina": "--rename", "--sposta": "--move", "--domanda": "--question",
    "--risposta": "--answer", "--cerca": "--search", "--apri": "--open", "--uscita": "--output",
    "--commessa": "--job", "--senza-commessa": "--no-job", "--attivita": "--activity", "--tipo": "--type",
    "--nota": "--note", "--non-addebitare": "--not-charged", "--chiudi": "--close", "--con-prezzi": "--with-prices",
    "--validita": "--valid-days", "--interno": "--internal", "--con-ore": "--with-hours", "--tutto": "--all",
    "--importo": "--amount", "--spese": "--expenses", "--numero": "--number", "--fino-a": "--until",
    "--strumento": "--tool", "--sessione": "--session", "--lingua": "--language", "--modello": "--template",
    "--carica": "--load", "--saldo": "--final", "--pc": "--computer", "--ore": "--hours",
    "--usato": "--used", "--riparte": "--resets", "--condivisa": "--shared", "--persona": "--person",
    "--cartella-comune": "--shared-folder", "--capofila": "--lead", "--esporta": "--export",
}  # fmt: skip

SETTINGS = {
    "lingua": "language", "studio": "business", "recapiti": "contacts", "logo": "logo", "colore": "color",
    "persona": "person", "cartella_comune": "shared_folder",
    "criterio": "basis", "tariffa": "rate", "valuta": "currency", "pausa_max_min": "max_break_min",
    "presidio_max_min": "max_watch_min", "margine_min": "margin_min", "arrotonda_min": "round_min",
    "abbonamenti_mensili": "monthly_subscriptions", "addebita_ia": "charge_ai", "pc_prezzo": "pc_price", "pc_ore_vita": "pc_life_hours",
    "pc_watt": "pc_watts", "prezzo_energia": "energy_price", "regime": "tax_scheme",
    "nome_imposta": "tax_name", "cassa": "pension_fund", "aliquota_cassa": "fund_rate", "aliquota_iva": "tax_rate",
    "aliquota_ritenuta": "withholding_rate", "ritenuta": "withholding", "nota_ia": "ai_note", "analisi": "analysis",
    "analisi_con": "analysis_with", "modello_analisi": "analysis_model", "token_al_mese": "monthly_tokens", "limiti": "limits", "saluto": "greeting",
    # Solo della commessa.
    "cliente": "client", "stato": "status", "scadenza": "deadline", "prezzo": "price",
    "ore_previste": "planned_hours", "revisioni_incluse": "included_revisions", "interno": "internal",
    "cartelle": "folders", "parole": "words", "condivisa": "shared", "tariffe": "person_rates", "capofila": "lead",
}  # fmt: skip

# Valori salvati nei dati, con il testo inglese da tradurre quando si mostrano.
VALUES = {
    "da fare": "to do", "in corso": "in progress", "pronta": "ready", "consegnata": "delivered",
    "in attesa": "on hold", "conclusa": "closed",
    "ore": "hours", "prodotto": "product", "entrambi": "both",
    "lavoro": "work", "revisione": "revision", "extra": "extra", "correzione": "fix", "non fatturabile": "not billable",
    "nessuno": "none", "ordinario": "ordinary", "forfettario": "flat-rate", "semplice": "simple",
    "a corpo": "lump sum", "utente": "user", "ia": "ai", "interna": "internal",
    "cliente": "client", "scadenza": "deadline", "spesa": "expense",
    "prezzo basso": "low price", "stima bassa": "low estimate", "lavoro aggiunto": "added work",
    "incasso basso": "low income", "resa bassa": "low yield", "incasso": "payment",
    "Senza commessa": "No job", "Varie": "Miscellaneous", "Documentazione": "Documentation", "Configurazione": "Configuration",
    "Codice": "Code", "Documenti": "Documents", "Fogli di calcolo": "Spreadsheets", "Presentazioni": "Presentations",
    "Disegni e modelli": "Drawings and models", "Grafica e immagini": "Graphics and images",
    "Audio e video": "Audio and video", "Dati e configurazione": "Data and configuration", "Altro": "Other",
}  # fmt: skip

# Campi dei file JSON: scheda del prodotto, analisi, uscite con --json.
FIELDS = {
    "problema": "problem", "descrizione": "description", "consegne": "deliverables", "adeguamenti": "adjustments",
    "escluso": "excluded", "condizioni": "terms", "beneficio_annuo": "yearly_benefit", "beneficio_motivo": "benefit_reason",
    "nome": "name", "dettaglio": "detail", "quantita": "quantity", "um": "unit", "prezzo": "price",
    "ore_riferimento": "reference_hours", "stato": "status", "data_consegna": "delivered_on", "motivo": "reason",
    "origine": "origin", "percentuale": "percent",
    "richieste": "requests", "attivita": "activity", "giornate": "days", "proposte": "proposals", "commessa": "job",
    "per_cliente": "for_client", "data": "date", "testo": "text", "tipo": "type", "valore": "value", "perche": "why",
    "cliente": "client", "cartelle": "folders", "cartella": "folder", "consegne_registrate": "saved_deliverables",
    "elenco_parziale": "partial_list", "righe_di_codice": "lines_of_code",
    "file_di_collaudo": "test_files", "presentazione": "introduction", "moduli": "modules", "righe": "lines",
    "cosa_fa": "what_it_does", "documenti": "documents", "modificato": "changed", "versioni": "versions",
    "file_recenti": "recent_files", "ore": "hours", "dal": "from", "al": "to", "progetti": "jobs", "progetto": "job",
    "ore_non_assegnate": "unassigned_hours", "criterio": "basis", "tariffa": "rate", "compenso": "fee", "totale": "total",
    "spese": "expenses", "totale_spese": "total_expenses", "spese_non_addebitate": "uncharged_expenses",
    "ore_misurate": "measured_hours", "ore_fatturabili": "billable_hours", "ore_escluse": "excluded_hours",
    "ore_extra": "extra_hours", "ore_revisioni_extra": "extra_revision_hours", "ore_ia_autonoma": "unattended_ai_hours",
    "extra_revisioni": "extra_revisions_fee", "extra_ore": "extra_hours_fee", "quota_ia": "ai_share",
    "quota_ia_addebitata": "charged_ai_share", "prezzo_prodotto": "product_price", "da_fatturare": "to_invoice",
    "gia_fatturato": "already_invoiced", "spese_da_fatturare": "expenses_to_invoice", "sessioni": "sessions",
    "secondo_le_ore": "by_hours", "secondo_il_prodotto": "by_product", "entrambi": "both", "proposto": "suggested",
    "prezzo_concordato": "agreed_price", "da_chiedere": "to_ask", "spese_da_addebitare": "expenses_to_charge",
    "valutazione": "valuation", "senza_prezzo": "without_price", "subtotale": "subtotal", "importo": "amount",
    "mesi_di_rientro": "payback_months", "soglia_interna": "internal_threshold", "resa_oraria": "hourly_yield",
    "ore_lavorate": "worked_hours", "ore_previste": "planned_hours", "revisione": "revision", "addebita": "charged",
    "ore_coperte": "covered_hours", "ore_limite": "budget_hours", "ore_usate": "used_hours", "ore_lavoro_previsto": "planned_work_hours", "ore_a_parte": "paid_apart_hours",
    "ore_oltre": "over_hours", "ore_aggiunte": "added_work_hours", "ore_sottostimate": "underestimated_hours", "esiti": "outcome",
    "dovuto": "amount_due", "incassato": "received", "definitivo": "final", "finita": "finished", "frasi": "sentences",
    "ore_pc": "computer_hours", "ore_pc_ia_sola": "computer_hours_ai_alone", "usura_pc": "computer_wear", "energia_kwh": "energy_kwh",
    "costo_energia": "electricity_cost", "costo_pc": "computer_cost", "ore_totali": "total_hours", "ore_vita": "life_hours",
    "token": "tokens", "token_scritti": "tokens_written", "token_per_ora": "tokens_per_hour", "token_minimo": "tokens_low",
    "token_massimo": "tokens_high", "ore_con_token": "hours_with_tokens", "ore_senza_token": "hours_without_tokens", "quota": "share",
    "quota_mese": "share_of_a_month", "mesi": "months", "mese": "month", "limiti": "limits", "piani": "plans", "previsione": "forecast",
    "strumento": "tool", "giorni": "window_days", "usato": "used_percent", "riparte": "resets", "letto": "read_on", "commesse": "job_count",
    "persone": "people", "persona": "person", "io": "me", "strumenti": "tools", "ore_settimana": "week_hours", "ultimo_giorno": "last_day",
    "aggiornato": "updated", "condivisa": "shared", "nome_comune": "common_name", "cartella_comune": "shared_folder", "raggiungibile": "reachable",
    "tariffa_media": "average_rate", "per_tariffa": "by_rate", "valore_ore": "hours_value", "valore_extra": "extra_value",
    "valore_revisioni": "revisions_value", "regole_diverse": "different_rules", "preventivo_di": "quote_held_by",
}  # fmt: skip

CODED = ("stato", "um", "criterio", "tipo", "origine", "esiti")

_INWARD = {english: italian for italian, english in FIELDS.items()}
_INWARD.update({"activities": "attivita", "jobs": "progetti", "job": "commessa", "hours": "ore"})


def italian() -> bool:
    return i18n.current() == "it"


def show(code: str) -> str:
    """Un valore salvato, scritto nella lingua in uso."""
    return i18n.t(VALUES[code]) if code in VALUES else code


def canonical(text: str, choices) -> str:
    """Il codice salvato che corrisponde a un testo, in qualunque lingua. Vuoto se non c'è."""
    for code in choices:
        if text.strip().lower() == code.lower() or (code in VALUES and i18n.is_word(VALUES[code], text)):
            return code
    return ""


def setting(text: str) -> str:
    """Nome interno di un'impostazione, scritta in italiano o in inglese."""
    key = text.strip().lower().replace("-", "_")
    return next((italian for italian, english in SETTINGS.items() if key in (italian, english)), key)


def show_setting(key: str) -> str:
    return key if italian() else SETTINGS.get(key, key)


def show_field(key: str) -> str:
    return key if italian() else FIELDS.get(key, key)


def command(text: str) -> str:
    """Un comando da suggerire all'utente, con i nomi della lingua in uso: command("commessa NOME --prezzo N")."""
    if italian():
        return f"`{text}`"
    words = text.split(" ")
    words[0] = COMMANDS.get(words[0], words[0])
    if words[0] == "set" and len(words) > 1:
        words[1] = SETTINGS.get(words[1], words[1])
    return "`" + " ".join(OPTIONS.get(word, PLACEHOLDERS.get(word, word)) for word in words) + "`"


PLACEHOLDERS = {"NOME": "NAME", "PERCORSO": "PATH", "PAROLA": "WORD", "SESSIONE": "SESSION", "COMMESSA": "JOB"}


def inward(content):
    """Dal JSON scritto in inglese ai nomi interni. Quelli già italiani restano come sono."""
    if isinstance(content, list):
        return [inward(item) for item in content]
    if not isinstance(content, dict):
        return content
    return {_INWARD.get(key, key): inward(value) for key, value in content.items()}


def outward(content):
    """L'inverso, per le uscite con --json quando la lingua non è l'italiano."""
    if italian():
        return content
    if isinstance(content, (list, tuple)):
        return [outward(item) for item in content]
    if not isinstance(content, dict):
        return content
    return {
        FIELDS.get(key, key): VALUES.get(value, value) if key in CODED and isinstance(value, str) else outward(value)
        for key, value in content.items()
    }
