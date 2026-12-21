# Statuspage

    acli-py auth login --product statuspage
    acli-py statuspage page list
    acli-py config set statuspage-id PAGE_ID

    acli-py statuspage component list
    acli-py statuspage component set COMPONENT_ID degraded_performance

    acli-py statuspage incident create "API errors" --body "We are looking into it." \
      --component COMPONENT_ID=major_outage
    acli-py statuspage incident update INCIDENT_ID --status monitoring --body "A fix is out."
    acli-py statuspage incident update INCIDENT_ID --status resolved --body "All good."
    acli-py statuspage incident list --unresolved

Incidents are public and subscribers are told, so preview them with `--dry-run`.

`acli-py statuspage api` has the rest: subscribers, metrics, templates, maintenances.
