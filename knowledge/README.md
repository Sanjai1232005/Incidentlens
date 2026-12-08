# Knowledge base

What the agents can look up with `search_knowledge` (from Day 8). Everything here is **synthetic and curated**. It is labelled `synthetic: true` in each file's front matter.

| Folder | Files | What |
|---|---|---|
| `services/` | 12 | System overview (call graph, telemetry, how problems spread) and one page per service |
| `runbooks/` | 6 | One per fault type: signals measured on train incidents, how to tell it apart, steps, remediation |
| `postmortems/` | 18 | Three per fault type, each about one **train** incident |

## How it was built

1. `uv run python -m eval.kb_facts --summary` runs the deterministic tools on the 45 train incidents and joins them with the train answers. It writes `knowledge/_facts/train_facts.json` (git-ignored) and prints statistics per fault type.
2. Service pages and runbooks were written from those statistics, the observed call graph and the public Online Boutique architecture.
3. `uv run python -m eval.kb_postmortems` writes the postmortems. Evidence sections (alert, timeline, tables) are generated from tool output, so no number is typed by hand. The analysis (summary, what misled, how to recognise it) is hand-written in that script.

## Integrity rules

- Built from the **train split only.** `tests/unit/test_knowledge.py` fails if any dev or test incident ID, or any raw case name, appears in these files.
- The knowledge base does not say which services the benchmark injects faults into. Service pages treat all services alike.
- Numbers in runbooks are medians over train incidents. They describe this benchmark's recordings, not production systems in general.

## Front matter

```
---
doc_type: architecture | service | runbook | postmortem
service: <service name> | all
fault_type: cpu | memory | disk | delay | loss | socket   (runbooks, postmortems)
source_incident: inc-xxxxxxxx                           (postmortems, train only)
title: ...
source: ...
synthetic: true
---
```

## Review checklist

- Service pages: roles, callers and callees match your understanding of Online Boutique.
- Runbooks: the "telling it apart" tables make sense and match the postmortems.
- Postmortems: each "what misled" and "how to recognise it" reads as a real lesson.
