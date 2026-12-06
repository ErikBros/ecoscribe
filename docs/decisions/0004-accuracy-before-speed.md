---
status: accepted
date: 2026-12-06
door: two-way
decided-by: Erik
governs: [ecoscribe/routing.py, ecoscribe/config.py]
---

# 0004 Accuracy before speed in the speech engine

## Context
Faster speech models keep coming out, and each one is tempting because dictation feels quicker. A wrong word
costs the user more than a short wait: they have to spot it and fix it by hand. Erik set the rule that accuracy
comes first; the default routes in `config.py` already follow it (large-v3 for Swedish and for any language
without its own route).

## Options looked at
- **A** (chosen): the most accurate model that fits the hardware, per language, even when it is slower.
- **B**: the fastest model everywhere. Rejected: more wrong words, especially outside English.

## Decision
- A model or engine change that is faster but less accurate needs Erik's OK first (ship profile, Ask first).
- The big model may be slower than turbo; the tight latency limit applies to the turbo route only.
- Model processes run at full speed (`winutil.full_speed()`), so accuracy doesn't also cost needless time.

## Cost and undo
- Costs now: some languages wait longer for their text, and need more GPU memory.
- Cost to undo later: one routes change in `config.py`; no data moves.

## Confirmation
`tests/test_routing.py` pins the default routes; a model swap is compared with `tools/model_check_bench.py`
before it ships.
