# Compass

Its REST API takes metrics, events, packages and attachments in:

    acli-py compass api metrics insert-metric-value --data @metric.json
    acli-py compass api events create-compass-event --schema

Components, scorecards and the catalog itself are in GraphQL, with the same login:

    acli-py graphql @query.graphql --var cloudId=CLOUD_ID
