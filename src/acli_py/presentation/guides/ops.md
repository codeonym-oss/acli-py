# JSM Operations: alerts and on-call

    acli-py ops alert list                       # the open ones
    acli-py ops alert list 'priority: P1 AND acknowledged: false'
    acli-py ops alert view ID
    acli-py ops alert ack ID
    acli-py ops alert note ID "Restarted the worker"
    acli-py ops alert close ID
    acli-py ops alert create "Disk full on db-1" --priority P2 --alias db-1-disk

`--alias` groups repeats: raising the same alias again counts on the open alert.

    acli-py ops schedule list
    acli-py ops schedule on-call SCHEDULE_ID
    acli-py ops schedule on-call SCHEDULE_ID --next

Changes to alerts are accepted first and done a moment later, so an alert read right away can
still show its old state.

`acli-py ops api` has the rest: escalations, rotations, overrides, integrations, heartbeats.
