# Tasks

Work units, written before code. One file per task, numbered.

## Lifecycle

```
plan  →  build  →  review  →  done
```

| Status | Meaning |
| --- | --- |
| `planned` | Written, not approved. No code touched. |
| `approved` | User said go. Build may start. |
| `in-progress` | Code changing. |
| `review` | Build finished, verification run, waiting for review. |
| `done` | Merged. File kept as a record. |
| `dropped` | Abandoned. Say why in one line. |

Update the status line at the top of the task file as it moves.

## Rules

- A task must be reviewable in one sitting. If it needs more than ~10 steps,
  split it.
- Every task lists **acceptance criteria** and **exact verification commands**.
  "Looks right" is not a criterion.
- Out-of-scope items go in the task file, not silently into the diff.
- One commit per logical step. Conventional Commits (commitlint enforces it).
- Deferred work goes to [`docs/roadmap.md`](../roadmap.md), not into dead code.

## Template

```markdown
# NNN — Title

**Status:** planned
**Depends on:** none

## Objective

One paragraph. What changes and why.

## Acceptance criteria

- [ ] Observable outcome, checkable.

## In scope

- `path/to/file` — what changes.

## Out of scope

- Thing explicitly not done here. (Roadmap link if deferred.)

## Steps

1. Step, with the file it touches.

## Verification

```sh
command  # expected output
```
```
