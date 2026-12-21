# Jira

    acli-py jira issue search 'is:open @me'
    acli-py jira issue view DEMO-12
    acli-py jira issue create -p DEMO -t Bug -s "Login fails" -d "Steps…"
    acli-py jira issue edit DEMO-12 --priority High --add-label web
    acli-py jira issue transition DEMO-12 --to Done
    acli-py jira issue assign DEMO-12 @me
    acli-py jira issue comment add DEMO-12 --body "On it"

## Searching

JQL works as it is. Smart queries are shorter: `is:open`, `@me`, `#label`, `p:DEMO`, `t:bug`,
`s:"In Progress"`, `updated:7d`, `sort:-priority`. `acli-py jira issue search --syntax` has them all.

## Many at once

`edit`, `assign`, `transition`, `watch` and others take several keys, `-` for keys on stdin, or a
query:

    acli-py jira issue transition --jql 'p:DEMO #stale' --to "Won't do" --dry-run

## The rest

- `board`, `sprint`, `project`, `filter`, `dashboard`, `field`, `user`, `meta`
- `standup`: what you did and what is next
- `git branch DEMO-12`: a branch named after an issue
- `acli-py jira tui`: the issue browser
- `acli-py jira api`: every operation of Jira and Jira Software
- `acli-py undo`: put back what a command changed
