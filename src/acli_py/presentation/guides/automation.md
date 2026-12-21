# Automation

Rules, manual rules and templates. Its commands are its REST operations:

    acli-py automation api rule-management list-rule-summaries --all
    acli-py automation api rule-management get-rule-by-uuid UUID --json > rule.json
    acli-py automation api rule-management update-rule-state UUID --value DISABLED
    acli-py automation api templates search-templates-with-get

Rules live in Jira by default. For another product's: `--product confluence`, or
`acli-py config set automation-product confluence`.

A rule's JSON can be edited and sent back with `update-rule UUID --data @rule.json`. Preview it
with `--dry-run`.
