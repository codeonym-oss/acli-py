# acli-py

[![CI](https://github.com/codeonym-oss/acli-py/actions/workflows/ci.yml/badge.svg)](https://github.com/codeonym-oss/acli-py/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/codeonym-oss/acli-py/blob/main/LICENSE)

`acli-py` is one command line for **every Atlassian product**: Jira, Confluence, Jira Service
Management, Operations, Assets, Forms, Automation, Bitbucket, Trello, Compass, Focus, Teams,
Statuspage, Administration and SCIM. Short commands for everyday work, every published REST
operation for the rest, and a **dry-run mode for every change**.

```sh
acli-py jira issue create -p DEMO -t Bug -s "Login fails on Safari" -a @me -L web
acli-py confluence page create -s DOCS -t "Release 1.2" --body-file notes.md
acli-py bitbucket pr merge 12 --strategy squash
acli-py trello card move CARD --to Done
acli-py find "restore page version"        # which command does that?
```

It began as a Python port of Atlassian's
[`acli`](https://developer.atlassian.com/cloud/acli/), and is not an Atlassian product.

![acli-py jira tui: views, the issue list and the detail pane](https://raw.githubusercontent.com/codeonym-oss/acli-py/main/docs/_static/tui.svg)

- **Every product, every operation.** `acli-py PRODUCT COMMAND` for everyday work, and
  `acli-py PRODUCT api GROUP OPERATION` for each of the 2,400 operations in Atlassian's published
  API descriptions, with typed options, `--help` and `--schema`. `acli-py graphql` reaches what
  has no REST API.
- **Made for AI agents too.** `acli-py guide agents` is the manual for Claude Code and others:
  JSON everywhere, exit codes, offline search with `find`, and changes that refuse to run
  unasked. `acli-py guide skill` prints a ready-made skill file, and every product has `--guide`.
- **A TUI and a shell for each product.** `acli-py tui` browses, fills in and runs any operation
  full screen, and `acli-py confluence shell` is a prompt inside one product. `acli-py jira tui` is an
  issue browser: type a query with completion from your site, read issues beside the list, then
  transition, assign, comment, relabel or create, one issue or many at a time. `acli-py shell`
  runs every command at a prompt that completes commands, options, issue keys, statuses, people
  and JQL.
- **Smart queries.** `@me #web s:progress is:open updated:7d sort:-priority` compiles to the
  JQL you meant, with names spelled the way your site spells them. Plain JQL still works.
- **Every Jira object you work with daily:** issues (create, view, search, edit, assign,
  transition, clone, archive, delete), comments, links, attachments, watchers, worklogs,
  projects, boards, sprints, filters, custom fields, dashboards and users.
- **Dry run everywhere.** Add `--dry-run` (`-n`) to any command, or put it in front
  (`acli-py -n …`), or set `ACLI_PY_DRY_RUN=1`. Reads still happen, so targets are resolved for
  real, but each write is printed instead of sent. The HTTP client enforces this, so no
  command can skip it.
- **Bulk by default.** Commands that change issues take keys (`DEMO-1 DEMO-2`), `--jql`,
  `--filter` or `--from-file`. They ask before touching more than one issue, report ✔/✘ per
  issue, and stop at the first failure unless you pass `--ignore-errors`.
- **Human input.** Say `@me`, an email or part of a name instead of account ids.
  Descriptions and comments are Markdown, converted to Jira's rich-text format. Any field is
  settable by name: `-F "Story point estimate=5"`, `-F "Team=Blue"`, or raw JSON with
  `-F 'Team:={"id": "10042"}'`.
- **Script-friendly.** Lists print a table, `--json` or `--csv`. Results go to stdout and
  messages to stderr. Prompts refuse to guess without a terminal (pass `--yes`).
- **Several accounts.** Log in to as many sites as you like and switch between them. API
  tokens live in the system keyring, or in an owner-only file when there is no keyring.

## Install

It needs Python 3.11 or newer, on Linux, macOS or Windows. Until the first PyPI release,
install it from the repository with [uv](https://docs.astral.sh/uv/) or
[pipx](https://pipx.pypa.io/):

```sh
uv tool install git+https://github.com/codeonym-oss/acli-py   # or: pipx install git+…
acli-py --version
```

That installs the `acli-py` command.

## Getting started

```sh
acli-py auth login                  # site, email and an API token (typed hidden)
acli-py config set project DEMO     # optional: the project used when -p is left out
acli-py jira issue search -a @me --open  # my unfinished issues
```

One login covers every product on your site. Bitbucket, Trello, Statuspage, Administration and
SCIM have keys of their own:

```sh
acli-py auth login --product bitbucket --email you@example.com
acli-py auth login --product trello
acli-py auth status --check
```

Create an API token at <https://id.atlassian.com/manage-profile/security/api-tokens>. For
scripts, `echo "$TOKEN" | acli-py auth login -s team.atlassian.net -e me@example.com --token-stdin`.
In CI, skip the login and set `ACLI_PY_SITE`, `ACLI_PY_EMAIL` and `ACLI_PY_API_TOKEN`.

## Commands

Every command has `--help` with examples, and every product prints its guide with `--guide`.

| Product | Everyday commands |
|---|---|
| `acli-py jira` | `issue`, `project`, `board`, `sprint`, `filter`, `dashboard`, `field`, `user`, `meta`, `standup`, `git` |
| `acli-py confluence` | `page`, `blog`, `space`, `comment`, `label`, `attachment`, `search` |
| `acli-py jsm` | `desk`, `request`, `queue` |
| `acli-py ops` | `alert`, `schedule` |
| `acli-py assets` | `object`, `schema` |
| `acli-py bitbucket` | `repo`, `pr`, `pipeline`, `branch` |
| `acli-py trello` | `board`, `list`, `card`, `search` |
| `acli-py statuspage` | `page`, `incident`, `component` |
| `acli-py admin` | `org`, `user`, `group`, `events` |
| `acli-py forms`, `automation`, `compass`, `focus`, `teams`, `scim` | their whole API, under `api` |

Each of them also has `api` (every REST operation), `tui` and `shell`. For any product:

| Command | What it does |
|---|---|
| `acli-py find WORDS` | The command for something, in every product. Works offline. |
| `acli-py guide [TOPIC]` | How to work with it: `start`, `agents`, `api`, `skill`, or a product. |
| `acli-py tui [PRODUCT]` | The console: browse, fill in and run any operation. |
| `acli-py shell` | Every command at a prompt, with completion from your site. |
| `acli-py api METHOD PATH` | Any endpoint with your credentials: `acli-py api GET myself`, `-P bitbucket`, `-d @body.json`, `-q key=value`. |
| `acli-py graphql DOCUMENT` | Atlassian's GraphQL gateway: Goals, Projects, Compass components. |
| `acli-py log` / `acli-py undo [ID]` | The changes you made in any product, and putting back what a Jira one replaced. |
| `acli-py auth login \| logout \| status \| switch` | Accounts and product keys. `status --check` tries them. |
| `acli-py config show \| set \| unset \| path` | Defaults: `project`, `space`, `workspace`, `repo`, `trello-board`, `service-desk`, `org-id`… |
| `acli-py alias set \| list \| delete` | Save a query or command line; run it as `@name`. |

### Jira

| Command | What it does |
|---|---|
| `acli-py jira issue view KEY` | Details, description (rendered Markdown), subtasks, links, attachments, latest comments. `--web`, `--json`. |
| `acli-py jira tui [QUERY]` | The full-screen issue browser. `--view NAME` starts from a saved view. |
| `acli-py jira issue search [QUERY]` | Search with a smart query or JQL, and/or `-p -a -s -t -L --text --open --filter --order`. `--all`, `--fields key,status,due`, `--format '{key} {summary}'`, `--csv`, `--web`, `--syntax`. Alias `list`. |
| `acli-py jira issue count [QUERY]` | How many issues a search finds, with the same options. |
| `acli-py jira issue history KEY` | Who changed which field, when, from what to what. `--field status`, `--newest-first`. |
| `acli-py jira issue create` | One issue from options, `--editor` or `--from-file`, or many from `--from-json` / `--from-csv` (`--template` prints an example). |
| `acli-py jira issue edit KEYS…` | Summary, description, type, priority, labels (`--add-label`, `--remove-label`), components, versions, parent, due date, any `-F` field. |
| `acli-py jira issue assign KEYS… --to USER` | Assign to `@me`, a person, `default`, or `--unassign`. |
| `acli-py jira issue watch \| unwatch KEYS…` | Start or stop watching issues, yourself or `--user` someone else. |
| `acli-py jira issue transition KEYS… --to STATUS` | Move by status or transition name, with `-m` comment, `--resolution` and fields. Alias `move`. `transitions KEY` lists options. |
| `acli-py jira issue clone KEYS…` | Copy issues, in place, `--to-project`, or `--to-site` another account's site, linked to the original. |
| `acli-py jira issue archive \| unarchive \| delete KEYS…` | Archive, restore, or permanently delete (`--with-subtasks`). |
| `acli-py jira issue open KEY` | Open in the browser. |
| `acli-py jira issue comment list \| add \| edit \| delete \| visibility` | Markdown comments, on one issue or many (keys, `--jql`, stdin). Role/group visibility, `--edit-last`, `--editor`. |
| `acli-py jira issue link add A blocks B \| list \| delete \| types` | Links read as a sentence, with inward phrases too (`"is blocked by"`). Bulk from JSON/CSV, or `--jql Q blocks B` for every issue found. |
| `acli-py jira issue attachment list \| upload \| download \| delete` | Files on an issue. |
| `acli-py jira issue watcher list \| add \| remove` | Watchers (yourself by default). |
| `acli-py jira issue worklog list \| add \| delete` | Log time: `acli-py jira issue worklog add DEMO-1 "1h 30m" -m "Pairing"`, or on many issues with `--time`. |
| `acli-py jira project list \| view \| create \| update \| archive \| restore \| delete` | Projects. `create -T scrum\|kanban\|basic\|tasks\|process\|service`, or `--from-project KEY` to share one's configuration. `components`, `versions`. |
| `acli-py jira board list \| view \| create \| delete \| projects \| sprints \| backlog` | Boards. |
| `acli-py jira sprint list \| view \| issues \| create \| update \| start \| close \| delete \| add \| remove` | Sprints, and moving issues in and out of them. |
| `acli-py jira filter list \| search \| view \| create \| update \| delete \| star \| owner \| columns` | Saved filters, sharing, favourites, navigator columns. |
| `acli-py jira field list \| create \| update \| delete \| restore` | Fields and their ids. `create --type text\|number\|select\|date\|user…`. |
| `acli-py jira dashboard list \| view` | Dashboards. |
| `acli-py jira issue export [QUERY]` | Every issue a search finds, streamed as CSV, JSON, JSON lines or a Markdown table (`--as`, or from `-o file.md`). |
| `acli-py jira issue import FILE` | Update issues by key and create the rest, from CSV or JSON: the column mapping and each row's change shown first, asked once. |
| `acli-py jira standup` | What you changed since the last working day, and what is next. |
| `acli-py jira sprint report [SPRINT]` | A sprint's issues by status and assignee, and how much is done. |
| `acli-py jira git branch \| commit-msg KEY` | A branch name or commit message from an issue. |
| `acli-py jira user search \| view` | Look people up (`acli-py jira user view` is you). |
| `acli-py jira meta statuses \| priorities \| resolutions \| issue-types` | Site-wide lists. |

Global options go before the command: `--dry-run`, `--account EMAIL@SITE` (use another saved
account once), and `--debug` (trace every HTTP request).

## Dry run

```console
$ acli-py jira issue link add DEMO-2 "is blocked by" DEMO-3 --dry-run
╭─ DRY RUN POST /rest/api/3/issueLink ─╮
│ {                                    │
│   "type": {                          │
│     "name": "Blocks"                 │
│   },                                 │
│   "outwardIssue": {                  │
│     "key": "DEMO-3"                  │
│   },                                 │
│   "inwardIssue": {                   │
│     "key": "DEMO-2"                  │
│   }                                  │
│ }                                    │
╰──────────────────────────────────────╯
✔ DEMO-2 is blocked by DEMO-3 would be linked
DRY RUN 1 change planned, nothing was sent.
```

Rich text in a plan is shown as the Markdown you typed (`"ADF: …"`), not as raw ADF JSON.
Confirmation prompts are skipped during a dry run, because nothing will change.

## Pipes

Commands chain with shell pipes. Every list command can print `--output keys` or
`--output jsonl`, and every command that takes issues reads them from stdin when given `-`:

```sh
acli-py jira issue search '@me is:open #web' --output keys | acli-py jira issue transition - --to Done
acli-py jira issue search 'is:overdue' --output jsonl | acli-py jira issue edit - --priority High
```

Mid-pipe, the confirmation is asked on the terminal (`/dev/tty`). With no terminal at all, the
command refuses without `--yes`. A reader that stops early (`| head`) ends the command quietly.
See [the pipes guide](docs/guide/pipes.md) for more recipes.

## Asking first, and the audit log

`issue transition`, `edit`, `assign`, `watch`, `unwatch`, `archive`, `unarchive` and `delete`,
and the edits and deletes of comments, links, attachments and worklogs, say what they are about
to do and ask first (`Move 2 issues (DEMO-1, DEMO-2) to Done? [y/N]`,
`Edit DEMO-4: priority → High, labels +urgent? [y/N]`), once for the whole batch, after a
preview of each issue's value now and after. `delete` over several issues asks you to type how
many (`… This can't be undone. Type 3 to agree`). `create`, `clone`, and adding a comment, link,
attachment or worklog go ahead for one, since nothing already there changes, and ask once for
several. `--yes` skips the question;
mid-pipe, they ask on the terminal (`/dev/tty`), and without any terminal to ask on (in a
script) they refuse unless given `--yes`. The TUI asks in a dialog.

Issues to create can come as JSON lines on stdin, created in order:

```sh
cat new.jsonl | acli-py jira issue create --from-json - -p DEMO --yes
```

Over many issues it runs a few at a time (`--concurrency`), stops at the first failure unless
`--continue-on-error`, and refuses more than 200 issues without `--force`. It exits 0 when all
worked, 1 when some failed and 2 when nothing ran:

```sh
acli-py jira issue move --jql 's:review sprint:open' --to Done --continue-on-error
```

Each run is appended to `audit.jsonl` in the config directory: one JSON object per line with
the time, the command, the issues, each issue's fields before and after, and the issues it
failed on.

## Coming from `acli`

| acli | acli-py |
|---|---|
| `acli jira auth login --site S --email E --token < t` | `acli-py auth login -s S -e E --token-stdin < t` |
| `acli jira workitem view KEY-1` | `acli-py jira issue view KEY-1` |
| `acli jira workitem search --jql "…" --paginate` | `acli-py jira issue search "…" --all` |
| `acli jira workitem create --summary S --project P --type T` | `acli-py jira issue create -s S -p P -t T` |
| `acli jira workitem create-bulk --from-csv f.csv` | `acli-py jira issue create --from-csv f.csv` |
| `acli jira workitem edit --key K --summary S` | `acli-py jira issue edit K -s S` |
| `acli jira workitem transition --key K --status Done` | `acli-py jira issue transition K --to Done` |
| `acli jira workitem assign --key K --assignee @me` | `acli-py jira issue assign K --to @me` |
| `acli jira workitem comment create --key K --body B` | `acli-py jira issue comment add K -b B` |
| `acli jira workitem link create --out A --in B --type Blocks` | `acli-py jira issue link add A blocks B` |
| `acli jira workitem list-watchers --key K` | `acli-py jira issue watcher list K` |
| `acli jira project create --key K --name N` | `acli-py jira project create -k K --name N` |
| `acli jira board list-sprints --id 1` | `acli-py jira board sprints 1` or `acli-py jira sprint list 1` |
| `acli jira sprint list-workitems --sprint 7 --board 1` | `acli-py jira sprint issues 7` |
| `acli jira filter add-favourite --filter-id 1` | `acli-py jira filter star 1` |
| `acli jira field delete --id customfield_1` | `acli-py jira field delete customfield_1` |
| `acli jira dashboard search` | `acli-py jira dashboard list` |

Every `acli jira` command of acli 1.3.39 has an `acli-py` equivalent: the
[full table](docs/guide/from-acli.md) goes flag by flag. `acli-py jira workitem …` is a hidden alias of
`acli-py jira issue …`. Not ported: OAuth browser login (`--web`), which needs an Atlassian OAuth app,
and acli's Rovo Dev commands.

## Configuration

| | |
|---|---|
| Config file | `acli-py config path`. `ACLI_PY_CONFIG_DIR` moves it. Never holds tokens. |
| Tokens | System keyring, or `credentials.json` (0600) next to the config. Force one with `ACLI_PY_CREDENTIAL_BACKEND=keyring\|file`. |
| `ACLI_PY_API_TOKEN` | Used instead of the stored token, never saved. |
| `ACLI_PY_SITE`, `ACLI_PY_EMAIL` | With `ACLI_PY_API_TOKEN`: run without logging in (CI). |
| `ACLI_PY_BITBUCKET_TOKEN`, `ACLI_PY_TRELLO_TOKEN`… | A product's own key, never saved. Bitbucket also needs `ACLI_PY_BITBUCKET_USER` (your email), and Trello `ACLI_PY_TRELLO_USER` (the API key). |
| `ACLI_PY_DRY_RUN=1` | Every command is a dry run. |
| `views.json`, `query-history.json`, `shell-history` | Saved views and history for the TUI and shell, next to the config. The shell never records a line holding a token. |
| `VISUAL` / `EDITOR` | Used by `--editor` (or `acli-py config set editor "code --wait"`). |

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md). In short: `uv sync`, then `uv run pytest`. The
tests run the real CLI, the TUI (through Textual's pilot) and the shell over real HTTP against
`tests/fake_jira.py`, a stateful in-memory Jira, and `tests/fake_atlassian.py`, which stands in
for the other products. A parametrised test checks that every write
command sends nothing under `--dry-run`.

The TUI and shell send their reads and writes through a CQRS layer built on
[mediary](https://pypi.org/project/mediary/). Queries are cached briefly, and each command
announces the issue it changed so that the screens refresh. See
[Interactive](docs/guide/interactive.md#how-it-works).

## License

MIT
