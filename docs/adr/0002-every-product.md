# ADR 0002: Every product, from a catalog of operations

- **Status:** accepted
- **Date:** 2026-12-21

## Context

`acli-py` was a Jira command line. It is to cover every Atlassian product, with everything their
REST APIs offer: fifteen products, about 2,400 operations, five ways of signing in and as many
ways of paging. Writing a use case for each, as [ADR 0001](0001-layers.md) has it for Jira, would
take years and never be complete.

## Decision

### Operations are data

Atlassian publishes an OpenAPI description of each product. `scripts/build_catalog.py` compiles
them into one JSON Lines file per product in `infrastructure/atlassian/catalog/`: the name, the
method, the URL, the parameters and the shape of the body of each operation. The files are part
of the package, so `find`, `--help` and `--schema` work offline.

- **Domain** (`domain/rest/`): products, operations, building a checked `Call`, reading an
  `Answer` and finding its next page, and searching the catalog.
- **Application**: four use cases serve every operation: `RunOperation` (a command, so it is
  confirmed, audited and dry-run like any other), `ReadOperation`, `CompleteCall` and
  `FindOperations`, over the `RestApi` and `Operations` ports.
- **Infrastructure**: `Atlassian` sends calls. Each server gets its own connection, signed its own
  way, so no product's key can reach another's server.
- **Presentation**: `cli/products/operations.py` makes a command from an operation the moment it is
  asked for, and `tui/console.py` a form.

### Two levels of commands

`acli-py PRODUCT COMMAND` are everyday commands: hand-written, in `cli/products/`, on top of
catalog operations. `acli-py PRODUCT api GROUP OPERATION` is everything. An everyday command earns
its place by doing more than its operation: Markdown, names instead of ids, a version number
taken care of. It reads the API's own JSON: a view for each of the operations would be the work
that the catalog saves, so ADR 0001's rule that front ends never see raw JSON holds for Jira's
use cases only.

Jira's commands moved under `acli-py jira` with the others. The old paths are gone rather than
kept as aliases: two spellings of every command would stay for good.

### What counts as a change

A dry run and the confirmation hinge on whether an operation writes. `GET` reads and everything
else writes, except those named in `scripts/build_catalog.py`: searches that are `POST`s, and
`GET`s that act. An operation nobody has classified is therefore held back rather than sent.

Creating one thing goes ahead without asking. The script marks each `create-…` operation so,
except those it names as able to replace what is there, or to create many things at once.

## Consequences

- An operation Atlassian adds appears by running the script again. One it removes disappears.
- The catalog is only as good as the descriptions. Where they leave out a body, `--data` still
  sends one, and `acli-py api` reaches what they don't mention.
- Opsgenie is left out: Atlassian is retiring it, and its operations live on in JSM Operations.
- Goals, Projects and Compass components have no REST API; `acli-py graphql` reaches them.
