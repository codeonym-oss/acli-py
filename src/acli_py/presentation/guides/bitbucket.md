# Bitbucket

    acli-py auth login --product bitbucket --email you@example.com
    acli-py config set workspace acme
    acli-py config set repo api

The API token needs Bitbucket scopes. `--repo WORKSPACE/REPO` works on another repository.

    acli-py bitbucket repo list
    acli-py bitbucket repo view
    acli-py bitbucket repo create new-service
    acli-py bitbucket branch list
    acli-py bitbucket pr list
    acli-py bitbucket pr view 12
    acli-py bitbucket pr diff 12
    acli-py bitbucket pr create -t "Fix login" -s fix/login --close-branch
    acli-py bitbucket pr comment 12 --body "Nice"
    acli-py bitbucket pr approve 12
    acli-py bitbucket pr merge 12 --strategy squash
    acli-py bitbucket pr decline 12

## Pipelines

    acli-py bitbucket pipeline list
    acli-py bitbucket pipeline view 345          # with its steps
    acli-py bitbucket pipeline run --branch main --custom deploy --var ENV=staging
    acli-py bitbucket pipeline stop 345

## Files

    acli-py bitbucket api downloads upload-download-artifact --file app.zip
    acli-py bitbucket api source create-commit-by-uploading-file --message "Add notes" \
      --file docs/notes.md=notes.md              # the path in the repository=the file here

`acli-py bitbucket api` has the rest: commits, tags, issues, webhooks, permissions, deployments.
