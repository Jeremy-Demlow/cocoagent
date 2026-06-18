# Models

Logical data models — one file per model.

These are NOT machine-learning models (those go in their own folder if you have
them). These describe **data structures**: schemas, entities, relationships,
DBT model contracts, dataclass specs, Pydantic schemas, etc.

## Format

- One file per model: `<model_name>.md`.
- Copy `_TEMPLATE_model.md` for new entries.

## Why this folder exists

When AI agents generate SQL, Snowpark, or Python that touches data, they should
consult the model definitions here BEFORE consulting `docs/data_dictionary.md`
(dictionary lists physical objects; models describe the logical contracts).
