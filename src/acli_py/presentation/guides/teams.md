# Teams

Atlassian teams and who is in them. They belong to an organization:

    acli-py config set org-id ORG_ID
    acli-py teams api teams query-teams --all
    acli-py teams api teams-members fetch-members TEAM_ID --json
    acli-py teams api teams create-team --schema

`acli-py admin org list` shows organization ids, with an admin key; an organization admin also
sees the id in the address of admin.atlassian.com.
