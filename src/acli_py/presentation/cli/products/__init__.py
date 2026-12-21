"""One command group per Atlassian product: `acli-py confluence …`, `acli-py trello …`.

- `session.py`: `connect_api`, a session for any product, and showing its answers
- `operations.py`: `acli-py PRODUCT api GROUP OPERATION`, built from the catalog
- `raw.py`: `acli-py api METHOD PATH` and `acli-py find`
- `group.py`: a product's group: its everyday commands, `api` and `--guide`
- a module per product with everyday commands (`confluence.py`, `jsm.py`…), written by hand
  over the same operations
"""
