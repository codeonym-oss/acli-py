# Pipes

`acli-py` commands chain with shell pipes: one command finds issues, and the next acts on
them.

```sh
acli-py jira issue search '@me is:open #web' --output keys | acli-py jira issue transition - --to Done
acli-py jira issue search 'is:overdue' --output jsonl | acli-py jira issue edit - --priority High
```

## Reading issues from stdin

Every command that takes issue keys accepts `-` in their place. It reads the keys from
standard input, in any of these forms:

- **Keys**, one per line or separated by commas or spaces. `#` starts a comment.
- **JSON lines** (`--output jsonl`). Each line's `key` is used, or its `id` if it has no `key`.
- **A JSON array** (`--json`), read the same way.

`-` can be combined with keys typed on the command line, `--jql` and `--filter`.
`--from-file -` reads from stdin the same way.

When the command upstream finds nothing, the pipe is empty and nothing is changed. The command
says so and exits 0.

## Printing for the next command

Every command that lists things takes `--output`:

| `--output` | Prints |
|---|---|
| `table` | The default: a table for people. |
| `json` | One JSON array. Same as `--json`. |
| `csv` | CSV with a header row. Same as `--csv`. |
| `keys` | One key per line. For rows without one: the id, account id or name. |
| `jsonl` | One JSON object per line. |
| `markdown` | A Markdown table, for notes, tickets and chat. |

Results go to stdout. Messages, progress and dry-run plans go to stderr, so they never end up
in the next command's input.

## Shaping issue lists

Issue lists (`issue search`, `sprint issues`, `board backlog`) take `--fields` to pick the
columns, in every output. Each JSON row has one member per column, `key` always first:

```sh
acli-py jira issue search '@me is:open' --fields status,due,customfield_10016 --json
# [{"key": "DEMO-1", "status": {"name": "To Do", "category": "new"}, "due": "2026-10-01", …}]
```

Columns are `key`, `summary`, `type`, `status`, `priority`, `assignee`, `reporter`, `labels`,
`components`, `fixVersions`, `parent`, `due`, `created`, `updated`, `resolution`, `project`
and `description`. Any other name is a field id, printed as Jira sends it.

`--format` prints one line per issue from a template instead. Each `{name}` is a column and
takes a Python format spec. `\t` is a tab and `\n` a newline:

```sh
acli-py jira issue search '@me is:open' --format '{key:<10} {status:<12} {summary}'
acli-py jira sprint issues 7 --format '{key}\t{assignee}' | sort -k2
```

`acli-py jira issue count` takes the same query and options as `issue search`, and prints how many
issues match. `acli-py jira issue history KEY` lists who changed which field, when, from what to
what (`--field status` for one field).

## Asking mid-pipe

A command that reads its issues from stdin can't read your answer from stdin as well.

- **On a terminal:** it asks on the terminal itself (`/dev/tty`, or the console on Windows).
  The preview and the question show as usual, and you answer them there.
- **With no terminal at all** (cron, CI, a detached job): it refuses, and exits 2 without
  changing anything, unless you pass `--yes`.

```console
$ acli-py jira issue search 'p:DEMO s:review' --output keys | acli-py jira issue transition - --to Done
Issue   Summary                Now     After
DEMO-1  Login fails on Safari  Review  →  Done
DEMO-3  Speed up search        Review  →  Done
Move 2 issues (DEMO-1, DEMO-3) to Done? [y/N]: y
```

`--dry-run` also works mid-pipe: it shows the requests without asking.

## Stopping early

A reader that stops early, like `| head -3`, ends the command quietly. It prints no traceback
and no "Broken pipe" error, and exits 141, the way shell tools stopped by `SIGPIPE` do.

## Recipes

Move everything you have in review to Done:

```sh
acli-py jira issue search '@me s:review' --output keys | acli-py jira issue transition - --to Done
```

Raise the priority of overdue issues, checking the plan first:

```sh
acli-py jira issue search 'is:overdue' --output jsonl | acli-py jira issue edit - --priority High --dry-run
```

Hand your open issues in one project to someone else:

```sh
acli-py jira issue search '@me is:open p:DEMO' --output keys | acli-py jira issue assign - --to bob@example.com
```

Put this sprint's leftovers into the next sprint:

```sh
acli-py jira sprint issues 7 --output keys | acli-py jira sprint add 8 -
```

Keep a list of issues, and act on it later:

```sh
acli-py jira issue search 'label = legacy' --output keys > legacy.txt
acli-py jira issue edit --from-file legacy.txt --remove-label legacy
```

Filter the JSON with `jq` before acting on it:

```sh
acli-py jira issue search 'p:DEMO' --fields priority --output jsonl \
  | jq -c 'select(.priority == "Lowest")' \
  | acli-py jira issue transition - --to "Won't Do" --continue-on-error
```

Combine piped issues with keys typed on the command line:

```sh
acli-py jira issue search '#web is:open' --output keys | acli-py jira issue assign - DEMO-42 --to @me
```

Log the same time on every issue a search finds, or link each one to an epic's blocker:

```sh
acli-py jira issue search 'sprint:open assignee:me' --output keys | acli-py jira issue worklog add - -t 15m -y
acli-py jira issue link add --jql 'labels = login' "is blocked by" DEMO-7
```

`issue link list KEY --output keys` prints the linked issues, ready for the next command.

In scripts, where there is no terminal to ask on, pass `--yes`:

```sh
acli-py jira issue search 'status = Resolved AND updated < -30d' --output keys \
  | acli-py jira issue transition - --to Closed --yes
```

`issue comment add` can take its issues from stdin, or its body (`--body -`), but not both.
Standard input can only be read once.
