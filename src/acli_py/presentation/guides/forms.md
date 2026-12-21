# Forms

Forms on work items, customer requests and projects. Its commands are its REST operations:

    acli-py forms api                                    # the groups
    acli-py forms api forms-on-issue get-form-index DEMO-12
    acli-py forms api forms-on-issue get-form DEMO-12 FORM_ID --json
    acli-py forms api forms-on-issue get-form-simplified-answers DEMO-12 FORM_ID
    acli-py forms api forms-on-issue get-form-pdf DEMO-12 FORM_ID --out-file form.pdf

The cloud id is found for you. `acli-py guide api` explains parameters and bodies.
