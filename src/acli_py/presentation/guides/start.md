# acli-py

One command line for every Atlassian product:

    acli-py PRODUCT COMMAND

- **Everyday commands** are short and hand-written: `acli-py confluence page create`,
  `acli-py bitbucket pr merge 12`, `acli-py jira issue search`.
- **Every other REST operation** is under `api`: `acli-py PRODUCT api GROUP OPERATION`.
- **`find`** says which command does something: `acli-py find "restore page version"`.

## Log in

One login covers your site (Jira, Confluence, JSM, Operations, Assets, Forms, Automation,
Compass, Focus, Teams):

    acli-py auth login --site your-team.atlassian.net --email you@example.com

These have keys of their own:

    acli-py auth login --product bitbucket --email you@example.com
    acli-py auth login --product trello          # an API key and a token
    acli-py auth login --product statuspage
    acli-py auth login --product admin           # an organization API key
    acli-py auth login --product scim

`acli-py auth status --check` tries them all (SCIM's can't be tried: it has nothing to ask for).

## Defaults

Save what you would otherwise repeat:

    acli-py config set project DEMO
    acli-py config set space DOCS
    acli-py config set workspace acme
    acli-py config set repo api

`acli-py config --help` has the rest.

## Try things safely

`--dry-run` shows the exact request of any change and sends nothing. Put it first to cover a
whole session: `acli-py -n shell`.

## Three ways in

- Commands, for scripts and agents.
- `acli-py shell` (or `acli-py PRODUCT shell`): a prompt with completion.
- `acli-py tui` (or `acli-py PRODUCT tui`): full screen. `acli-py jira tui` is an issue browser.

## More guides

`acli-py guide --list` names them all. `acli-py PRODUCT --guide` prints one product's.
