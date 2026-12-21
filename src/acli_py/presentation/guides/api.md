# Calling any operation

    acli-py PRODUCT api GROUP OPERATION [ARGUMENTS] [OPTIONS]

Every operation in Atlassian's published REST API descriptions is a command, with its own
`--help`.

## Find it

    acli-py find "merge pull request"
    acli-py confluence api                 # the groups
    acli-py confluence api page            # a group's operations
    acli-py confluence api page create-page --schema

## Give it what it takes

- What is in the path comes as arguments: `acli-py confluence api page get-page-by-id 123`.
- Query parameters are options: `--body-format storage`. A list repeats its option.
- Body fields are options too, or `--field NAME=TEXT` and `--field NAME:=JSON`, with dots for
  what is inside: `--field body.value='<p>Hi</p>'`. `--field NAME:=null` clears a field.
- A whole body: `--data '{…}'`, `--data @body.json`, or `--data -`. Fields are set into it.
- Files: `--file PATH`, or `--file FIELD=PATH`; repeat it where several can go.

What acli-py knows, it fills in: the cloud id, the Assets workspace, and your defaults
(`acli-py config set workspace|repo|org-id|statuspage-id|scim-directory-id VALUE`).

## Read the answer

- A table by default; `--columns id,title,version.number` picks the fields.
- `--json` is the API's answer, untouched.
- `--limit N` or `--all` follow the pages and return just the items.
- `--out-file PATH` saves a file.

## Change things

Changes ask first, unless `--yes`; creating one thing doesn't ask, unless it may replace what is
there. `--dry-run` shows the request.
Every change is in `acli-py log`.

## What the catalog doesn't have

    acli-py api GET /rest/api/3/myself
    acli-py api GET /repositories/acme -P bitbucket
    acli-py graphql '{ me { user { name } } }'

`acli-py api` sends any request with your credentials; `graphql` reaches products without a REST
API, such as Goals and Projects.
