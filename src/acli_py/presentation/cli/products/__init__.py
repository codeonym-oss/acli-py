"""One command group per Atlassian product: `acli-py confluence …`, `acli-py trello …`.

- `session.py`: `connect_api`, a session for any product, and showing its answers
- `operations.py`: `acli-py PRODUCT api GROUP OPERATION`, built from the catalog
- `raw.py`: `acli-py api METHOD PATH` and `acli-py find`
- `group.py`: what every product's group has: `api`, `tui`, `shell`, `--guide`
- `confluence.py`, `bitbucket.py`, `trello.py`, `service.py`, `statuspage.py`, `admin.py`:
  the everyday commands of each product, written by hand over the same operations
"""
