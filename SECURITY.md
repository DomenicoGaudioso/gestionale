# Security

## Reporting a vulnerability

Please do not open a public issue. Use [Report a vulnerability](https://github.com/DomenicoGaudioso/gestionale/security/advisories/new) in the Security tab: only the maintainer sees it.

Only the latest version receives fixes.

## What the program does on your computer

- It reads the logs of your AI tools and, when you ask about a job, the files in its folders. It writes only in `.gestionale`, in your home folder, or where you tell it to save a document. With `enable` it also registers a periodic job with the operating system.
- It opens no network connections. If the automatic analysis is on, it starts the AI program already installed on your computer, without tools and without access to your files, and passes it names of jobs, activities and files, and the start (160 characters at most) of some of your requests. `set analysis no` turns this off.
- Texts coming from chats and folders enter the dashboard and documents as text, never as HTML, and are never treated as instructions.

## In italiano

Per segnalare una vulnerabilità usa il modulo riservato nella scheda Security, non una segnalazione pubblica.
