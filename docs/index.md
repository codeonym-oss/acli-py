# acli-py

`acli-py` is one command line for **every Atlassian product**: Jira, Confluence, Jira Service
Management, Bitbucket, Trello, Statuspage and more. Short commands for everyday work, every
published REST operation for the rest, and a **dry-run mode for every change**.

```sh
acli-py auth login
acli-py jira issue create -p DEMO -t Bug -s "Login fails on Safari" -a @me -L web
acli-py confluence page create -s DOCS -t "Release 1.2" --body-file notes.md
acli-py bitbucket pr merge 12 --strategy squash
acli-py find "restore page version"
acli-py tui
```

Start with [Getting started](guide/getting-started.md), then try the
[TUI and the shell](guide/interactive.md). [Dry runs and bulk changes](guide/dry-run.md)
explains how changes are previewed and applied to many issues, and [Pipes](guide/pipes.md)
how to chain commands. [Any operation](guide/any-operation.md) covers `acli-py PRODUCT api …`,
and [AI agents and scripts](guide/agents.md) what Claude Code and its like need to know. Every command is listed under
[Commands](commands/index.md), generated from the CLI's own help.

```{toctree}
:hidden:
:caption: Guide

guide/getting-started
guide/interactive
guide/agents
guide/any-operation
guide/dry-run
guide/pipes
guide/undo-import
guide/helpers
guide/fields
guide/from-acli
```

```{toctree}
:hidden:
:caption: Reference

commands/index
```

```{toctree}
:hidden:
:caption: Design

adr/0001-layers
adr/0002-every-product
```
