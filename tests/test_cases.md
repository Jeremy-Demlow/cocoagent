# Test cases — cocoagent

Every acceptance criterion from `requirements/` MUST appear here, mapped to
a concrete test artefact.

## Format

```
### TC-NNNN: <short title>
- **Requirement:** REQ-NNNN
- **AC:** AC-N
- **Type:** unit | integration | acceptance | smoke
- **Location:** notebook cell `NN_module.ipynb#cell-id` OR pytest path
- **Steps:**
  1. ...
  2. ...
- **Expected:** ...
- **Status:** [ ] not started | [~] in progress | [x] passing | [!] failing
```

---

## Open

### TC-0001: Project scaffold renders nbdev docs site

- **Requirement:** REQ-0001
- **AC:** AC-1
- **Type:** smoke
- **Location:** verification gauntlet (skill `nbdev-project`)
- **Steps:**
  1. Run `nbdev-export`
  2. Run `nbdev-test`
  3. Run `nbdev-preview` and confirm http://localhost:3000 returns 200
- **Expected:** All three commands succeed; preview shows index page.
- **Status:** [ ] not started

---

## Passing

(empty)

---

## Failing

(empty)
