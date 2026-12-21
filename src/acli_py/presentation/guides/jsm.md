# Jira Service Management

    acli-py jsm desk list
    acli-py config set service-desk 1            # its id, or its project's key
    acli-py jsm desk types                       # what it takes, with their ids
    acli-py jsm request create -t 10 -s "New laptop" -d "Mine is broken"
    acli-py jsm request list --everyone
    acli-py jsm request view HELP-12             # with its SLAs
    acli-py jsm request comment HELP-12 --body "On its way"
    acli-py jsm request comment HELP-12 --internal --body "Ask finance"

A comment is seen by the customer unless `--internal`.

## Working a queue

    acli-py jsm queue list
    acli-py jsm queue issues 7 --output keys | acli-py jira issue assign - @me --yes

Requests are Jira issues: `acli-py jira issue` works on them. Alerts and on-call are
`acli-py ops`, forms `acli-py forms`, and assets `acli-py assets`.
