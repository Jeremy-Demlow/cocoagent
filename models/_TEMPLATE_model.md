# <ModelName>

> **Status:** Draft | Stable | Deprecated
> **Owner:** name
> **Last updated:** YYYY-MM-DD

## Purpose

What this model represents. One paragraph.

## Schema

| Field | Type | Required | Description | Constraints |
|-------|------|----------|-------------|-------------|
|       |      |          |             |             |

## Relationships

```mermaid
erDiagram
    THIS_MODEL ||--o{ OTHER_MODEL : "has many"
    THIS_MODEL }o--|| PARENT_MODEL : "belongs to"
```

## Backing physical objects

- `database.schema.table` — link to `docs/data_dictionary.md` entry.

## Validation rules

- Rule 1
- Rule 2

## Example

```json
{
  "field_a": "value",
  "field_b": 42
}
```

## Change history

- YYYY-MM-DD: initial.
