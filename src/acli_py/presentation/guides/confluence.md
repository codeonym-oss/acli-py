# Confluence

    acli-py confluence search "release plan" --space DOCS
    acli-py confluence search 'label = runbook AND lastmodified > now("-7d")'
    acli-py confluence space list
    acli-py confluence space view DOCS
    acli-py confluence page list --space DOCS
    acli-py confluence page view 12345 --markdown > page.md
    acli-py confluence page create -s DOCS -t "Release 1.2" --body-file notes.md
    acli-py confluence page edit 12345 --append --body "- one more thing"
    acli-py confluence page children 12345       # what is right under it
    acli-py confluence page delete 12345

A page is its id, its URL, or its exact title with `--space`. Save a default space with
`acli-py config set space DOCS`.

## Text

Text is Markdown both ways. `page edit --append` leaves what is there untouched. Replacing the
text of a page that holds macros or layouts loses them, as Markdown can't say them. To keep them,
change the page's own format:

    acli-py confluence api page get-page-by-id 12345 --body-format storage --json
    acli-py confluence page edit 12345 --storage --body-file page.xml
    acli-py confluence page edit 12345 --storage --editor     # both in one go

The version number is taken care of: if someone saves in between, Confluence refuses the change.

## Around a page

    acli-py confluence comment list 12345
    acli-py confluence comment add 12345 --body "Looks good"
    acli-py confluence label list 12345
    acli-py confluence label add 12345 runbook ops
    acli-py confluence label remove 12345 ops
    acli-py confluence attachment list 12345
    acli-py confluence attachment upload 12345 diagram.png
    acli-py confluence attachment download 12345 diagram.png
    acli-py confluence blog list --space DOCS
    acli-py confluence blog view 678
    acli-py confluence blog create -s DOCS -t "News" --body-file news.md

`acli-py confluence api` has the rest: versions, restrictions, whiteboards, databases, tasks.
