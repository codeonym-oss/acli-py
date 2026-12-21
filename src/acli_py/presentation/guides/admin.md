# Atlassian Administration

    acli-py auth login --product admin           # an organization API key
    acli-py admin org list
    acli-py config set org-id ORG_ID             # set for you when there is only one

    acli-py admin user list bob
    acli-py admin user suspend ACCOUNT_ID --directory DIRECTORY_ID
    acli-py admin user restore ACCOUNT_ID --directory DIRECTORY_ID
    acli-py admin group list
    acli-py admin group members GROUP_ID
    acli-py admin group add GROUP_ID ACCOUNT_ID --directory DIRECTORY_ID
    acli-py admin group remove GROUP_ID ACCOUNT_ID --directory DIRECTORY_ID
    acli-py admin events "api token"             # the audit log

Lists cover every directory. A change needs the directory's id:

    acli-py admin api directory get-directories-for-org

`acli-py admin api` has the rest: policies, domains, API tokens, data security, workspaces.
Users and groups synced from an identity provider are `acli-py scim`.
