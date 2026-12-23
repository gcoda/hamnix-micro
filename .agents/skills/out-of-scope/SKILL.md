---
name: out-of-scope
description: |
  Park an idea as a design draft in the .out-of-scope/ folder of the repository.
  Use when the user says "put it in out-of-scope" or "park this idea", or wants to find,
  update or pick up a parked idea.
---

# Out of Scope

One idea, one file in `.out-of-scope/`, tracked in git.

## Write a note

Write down what the conversation already has: the idea, the reasons, measurements, sources and
options that were tried. Do not shorten it, because lost details are hard to find again. Do not
expand it: no new research, no invented reasons, no plan that nobody discussed.

1. Search `.out-of-scope/` first. If the idea is there, update that file.
2. If the folder has its own format, use it. Otherwise write `.out-of-scope/<short-slug>.md`:

```markdown
# <The idea as a plain phrase>

Status: draft | delayed | refused (YYYY-MM-DD). <The reason, or "Reason not given".>

## Idea

<The problem, the idea, and what was found or discussed.>

## Reopen if

<A fact that someone can check, such as "a second machine type is ordered".>
```

Add other sections only if the conversation has content for them. Use "draft" if the user gave no
status. If nobody named a trigger, write "Not decided" under `Reopen if`.

3. Do not build the idea. Give the user the path. Commit only when the user asks.

Git tracks the folder, so leave out passwords, customer names and local paths.

## Pick up a note

Check it against the code of today. Then make it a design or an issue, and delete the note in the
same change.
