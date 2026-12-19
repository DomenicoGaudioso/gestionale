# Adding a tool

In Italian: [docs/it/aggiungere-uno-strumento.md](it/aggiungere-uno-strumento.md).

There are two ways. The first one needs no code.

## 1. With a hook

If the tool can run a command at each request and at each answer, connect these two:

```
python gestionale.py event user --tool Cursor
python gestionale.py event ai --tool Cursor
```

If the hook passes JSON on standard input, session and folder are read from there (`session_id` or `conversation_id`, `cwd` or `workspace_roots`). Otherwise give them with `--session` and `--folder`. With neither, today's date and the current folder are used.

Events are counted only from when the hook is active.

## 2. With an adapter

If the tool saves its conversations on disk, an adapter also recovers the past. It is one file in `skills/gestionale/scripts/core/adapters/`, found automatically.

```python
"""Name of the tool."""

from __future__ import annotations

from pathlib import Path

from .base import ACTIVITY, AUTOMATIC, HUMAN, build_session, read_jsonl, to_ms

NAME = "Name of the tool"


def find_files() -> list[Path]:
    return list((Path.home() / ".tool" / "sessions").glob("*.jsonl"))


def read_file(path: Path) -> list:
    events = []
    cwd = ""
    for record in read_jsonl(path):
        moment = to_ms(record.get("timestamp"))
        if moment is None:
            continue
        cwd = cwd or record.get("cwd") or ""
        kind = HUMAN if record.get("role") == "user" else ACTIVITY
        hints = {"scritti": record.get("changed_files"), "ramo": record.get("branch")}
        events.append((moment, kind, record.get("text") or "", 0, hints))
    session = build_session(path.stem, NAME, cwd, "", events)
    return [session] if session else []
```

The fourth is the tokens of that answer, if the tool writes them: `count(new, read again, written)`, imported from `.base`. Leave 0 for requests and where they are not known. Check whether the tokens read include those read again from the cache, and whether the same answer is written more than once. Tokens of secondary agents go in events of kind `SPENDING`, which add no time.

The fifth element is optional and helps to recognise the activity: files written (`scritti`), files read (`letti`), branch (`ramo`).

If the logs are in a database that writes to several files, add `watch_files(path)` and return all those to watch: there is an example in `opencode.py`.

Things to check, because they change the total hours:

- **Requests must come from a person.** Tool results, system reminders and agent messages often have the same `user` role: mark them `ACTIVITY`. Sessions started by scripts must be marked `AUTOMATIC`.
- **Times must be those of the messages**, not of the file.
- **The session code must stay the same** at every reading, otherwise hours double.

Always start from a real log: formats change often and descriptions online are old. Then add a case to `tests/test_gestionale.py` with the same structure and invented data, and state the tested version in both READMEs.

## Structure of the repository

```
skills/gestionale/          the skill, the same for every tool
  SKILL.md                  instructions for the AI
  references/               commands and method
  scripts/gestionale.py     command line
  scripts/core/             engine: collection, activities, analysis, hours, prices, documents, dashboard
  scripts/core/adapters/    one file per tool
  scripts/core/languages/   one file per language
hooks/hooks.json            opening and closing, read by Claude Code and Gemini CLI
hooks/claude.json           after each answer, in Claude Code
hooks/codex.json            opening, answer and closing, in Codex
.claude-plugin/             package for Claude Code
.codex-plugin/ .agents/     package for Codex
gemini-extension.json       package for Gemini CLI
docs/it/                    guides in Italian
```

Do not put `timeout` in the hooks: Claude Code reads it in seconds and Gemini CLI in milliseconds. The command tries both `python` and `python3`, because each system has its own, and the program ignores the second call.

The version goes in `core/__init__.py`, `SKILL.md`, the two `plugin.json` and `gemini-extension.json`: the tests check that they match.
