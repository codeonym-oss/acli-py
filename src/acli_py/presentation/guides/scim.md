# User provisioning (SCIM)

Users and groups pushed from an identity provider into a directory:

    acli-py auth login --product scim            # the directory's SCIM key
    acli-py config set scim-directory-id DIRECTORY_ID
    acli-py scim api                             # the groups of operations

The key can't be checked at login, so try a read first. Changes here can deactivate accounts:
preview them with `--dry-run`.
