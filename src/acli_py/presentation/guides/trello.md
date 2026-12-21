# Trello

    acli-py auth login --product trello          # an API key and a token
    acli-py trello board list
    acli-py config set trello-board BOARD_ID

    acli-py trello board view                    # the lists and their cards
    acli-py trello list list
    acli-py trello list create Blocked
    acli-py trello card list --list Doing
    acli-py trello card view CARD
    acli-py trello card create "Fix login" --list Doing --due 2027-01-15
    acli-py trello card move CARD --to Done
    acli-py trello card comment CARD "Shipped"
    acli-py trello card edit CARD --due none
    acli-py trello card archive CARD
    acli-py trello search '@me due:week is:open'

A list goes by its name on the board, or its id. A card is its id, its short link, or its URL.

`acli-py trello api` has the rest: checklists, labels, custom fields, webhooks, members.
