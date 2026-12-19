# Aggiungere uno strumento

English: [adding-a-tool.md](../adding-a-tool.md)

Ci sono due strade. La prima non richiede di toccare il codice.

## 1. Con un hook

Se lo strumento permette di lanciare un comando a ogni richiesta e a ogni risposta, collega questi due:

```
python gestionale.py evento utente --strumento Cursor
python gestionale.py evento ia --strumento Cursor
```

Se l'hook passa un JSON in ingresso, sessione e cartella vengono lette da lì (`session_id` o `conversation_id`, `cwd` o `workspace_roots`). Altrimenti si indicano con `--sessione` e `--cartella`. Senza indicazioni valgono la data di oggi e la cartella corrente.

Gli eventi vengono contati solo da quando l'hook è attivo.

## 2. Con un adattatore

Se lo strumento salva le conversazioni sul disco, un adattatore recupera anche il passato. È un file in `skills/gestionale/scripts/core/adapters/`, e viene trovato da solo.

```python
"""Nome dello strumento."""

from __future__ import annotations

from pathlib import Path

from .base import ACTIVITY, AUTOMATIC, HUMAN, build_session, read_jsonl, to_ms

NAME = "Nome dello strumento"


def find_files() -> list[Path]:
    return list((Path.home() / ".strumento" / "sessions").glob("*.jsonl"))


def read_file(path: Path) -> list:
    events = []
    cwd = ""
    for record in read_jsonl(path):
        moment = to_ms(record.get("timestamp"))
        if moment is None:
            continue
        cwd = cwd or record.get("cwd") or ""
        kind = HUMAN if record.get("role") == "user" else ACTIVITY
        hints = {"scritti": record.get("file_modificati"), "ramo": record.get("branch")}
        events.append((moment, kind, record.get("text") or "", 0, hints))
    session = build_session(path.stem, NAME, cwd, "", events)
    return [session] if session else []
```

Il quarto sono i token di quella risposta, se lo strumento li scrive: `count(nuovi, riletti, scritti)`, importato da `.base`. Lascia 0 per le richieste e dove non si conoscono. Controlla se i token letti comprendono quelli riletti dalla cache, e se la stessa risposta viene scritta più volte. I token degli agenti secondari vanno in eventi di tipo `SPENDING`, che non aggiungono tempo.

Il quinto elemento è facoltativo e serve a riconoscere l'attività: file scritti (`scritti`), file letti (`letti`), ramo di lavoro (`ramo`).

Se i registri stanno in un archivio che scrive su più file, aggiungi `watch_files(path)` e restituisci tutti quelli da controllare: c'è un esempio in `opencode.py`.

Cose da controllare, perché cambiano il totale delle ore:

- **Le richieste devono venire da una persona.** Risultati degli strumenti, promemoria di sistema e messaggi degli agenti spesso hanno lo stesso ruolo `user`: vanno segnati `ACTIVITY`. Le sessioni avviate da script vanno segnate `AUTOMATIC`.
- **Gli orari devono essere quelli dei messaggi**, non quelli del file.
- **Il codice della sessione deve restare lo stesso** a ogni lettura, altrimenti le ore raddoppiano.

Parti sempre da un registro vero: i formati cambiano spesso e le descrizioni in rete sono vecchie. Aggiungi poi un caso in `tests/test_gestionale.py` con la stessa struttura e dati inventati, e indica nei due README la versione provata.

## Struttura della repo

```
skills/gestionale/        la skill, uguale per tutti gli strumenti
  SKILL.md                  istruzioni per l'IA
  references/               comandi e metodo di calcolo
  scripts/gestionale.py   riga di comando
  scripts/core/             motore: raccolta, attività, analisi, ore, prezzi, documenti, cruscotto
  scripts/core/adapters/    un file per ogni strumento
  scripts/core/languages/   un file per ogni lingua
hooks/hooks.json            apertura e chiusura, letto da Claude Code e Gemini CLI
hooks/claude.json           dopo ogni risposta, in Claude Code
hooks/codex.json            apertura, risposta e chiusura, in Codex
.claude-plugin/             pacchetto per Claude Code
.codex-plugin/ .agents/     pacchetto per Codex
gemini-extension.json       pacchetto per Gemini CLI
```

Negli hook non mettere `timeout`: Claude Code lo legge in secondi e Gemini CLI in millisecondi. Il comando prova sia `python` sia `python3`, perché ogni sistema ha il suo, e il programma ignora la seconda chiamata.

Quando cambia la versione va aggiornata in `core/__init__.py`, `SKILL.md`, i due `plugin.json` e `gemini-extension.json`: il collaudo controlla che coincidano.
