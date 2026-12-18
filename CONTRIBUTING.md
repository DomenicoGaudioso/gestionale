# Contributing

*In italiano: scrivi pure segnalazioni e proposte in italiano. La guida per aggiungere uno strumento è in [docs/it](docs/it/aggiungere-uno-strumento.md).*

Issues and pull requests are welcome in English or Italian.

## Reporting a problem

Open an [issue](https://github.com/DomenicoGaudioso/gestionale/issues/new/choose) with the output of `status`, your operating system and the tool you use. Remove names of clients, amounts and the text of your requests first: issues are public.

## Adding a language

1. Copy `skills/gestionale/scripts/core/languages/en.json` to `xx.json`, where `xx` is the language code.
2. Translate the values. Leave the keys and the words in curly brackets as they are.
3. Fill in `"@"`: name of the language, browser locale, decimal and thousands separators, date formats, and whether the currency goes `before` or `after` the amount.
4. Run the tests.

A missing text falls back to English, so nothing breaks while you work. Command names stay in English and Italian.

## Adding a tool

See [docs/adding-a-tool.md](docs/adding-a-tool.md).

## Changing the code

- Standard library only, Python 3.9 or later, no network connections.
- Every text shown to a person goes through `t("...")` in English, with its translation in `it.json`. If it appears in the dashboard, in documents or in the greeting, it is needed in every language.
- The codes saved in the data stay in Italian (`in corso`, `consegnata`): their names in other languages are in `core/names.py`.
- Hours in a document are always the real ones. Changes that inflate them, or hide from the client that AI was used, will not be accepted.

Run the tests before opening a pull request:

```
python -m unittest discover tests
```

By contributing you agree that your work is released under the [MIT license](LICENSE).
