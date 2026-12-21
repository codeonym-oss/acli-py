# Assets

    acli-py assets schema list
    acli-py assets schema types SCHEMA_ID
    acli-py assets object search 'objectType = Laptop AND Owner = "Bob"'
    acli-py assets object view OBJECT_ID

Searches are AQL. The cloud id and the Assets workspace are found for you.

To create an object, its attributes go by their ids:

    acli-py assets api objecttype object-type-find-all-attributes TYPE_ID --json
    acli-py assets api object object-create --data '{"objectTypeId": "23", "attributes": [
      {"objectTypeAttributeId": "135", "objectAttributeValues": [{"value": "LT-1"}]}]}'

`acli-py assets api` has the rest: attributes, statuses, icons, imports.
