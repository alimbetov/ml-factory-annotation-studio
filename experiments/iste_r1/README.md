# ISTE R1 kernel laboratory — behavior review

Baseline: MLF-AS-ISTE-TZ-R1 v1.3, 4fb4e8f59e0eaa9112dcdace648d7f6d5ad70ec4. Experimental branch only; not an admission to current Geometry ENG.RQ or an approved policy/schema extension.

## Actual local checks

Run from repository root: python -m pytest -q experiments/iste_r1/test_iste_geometry.py

Standalone files executed locally with Python 3.13 and pytest: 15 passed, including all 262144 ordered 3×3 binary mask pairs (786432 union/intersection/difference comparisons with integer bitset oracle), codec examples and random roundtrip, malformed inputs, multi-donor, locks, nested transfer, same-class overlap, no-op, budget and cancellation. Native COCO interoperability and large image RSS/latency are NOT qualified. Repository CI has not executed this lab. Experimental work/character quotas are not measured RSS or approved production limits. Pairwise validation is quadratic in object count; optimize only after equivalent independent verification.

## Proposed operator behavior

| Situation | Default Protect | Explicit Transfer | Other options / disposition |
|---|---|---|---|
| New region crosses foreign class | Clip only candidate; old objects unchanged | Subtract from all unlocked foreign donors and add to target | Strict reject as an optional policy, not implemented |
| Existing target edited | Replace its support with clipped proposal; empty clip is no-op | Union old support and allowed candidate; never silently replace | Brush addition must explicitly construct old union stroke; preview before commit |
| Fully contained candidate | No new object | Inner region and exact hole in outer donor | Specialized Nested eligibility/topology still open; test covers set difference only |
| Protected donor | No cross-class overlap | Exclude locked pixels, preserve donor | Explicit strict reject for any protected intersection could be policy option; no forced unlock |
| Complete donor consumption | New object clipped | Deny entire plan pending deletion/identity/reference contract | Future explicit deletion confirmation, not implemented |
| Same-class overlap | Allowed; preserve separate IDs | No implicit merge; protected pixels excluded | Merge only as separate admitted action |
| Multiple foreign objects or same-class duplicate donors | Clip all foreign support | Subtract from every affected donor, not just first | Exact final global overlap validation |
| Old cross-class conflict | Deny ordinary mutation | Deny ordinary mutation | Explicit legacy repair route remains separate, not implemented |
| Shared boundary | Not a Protect/Transfer switch | Local partition of fixed union | R2, anchor/third-class checks, not implemented |
| Ambiguous boundary or gap | No automatic fill | No automatic winner | R3/R5 proposals or IGNORE per coverage authority |
| AI positive point removed by clip | Reject final candidate | New explicit proposal and confirmation if eligible | Post-constraint prompt gate not implemented in lab |
| Stale/invalid/budget/canceled | No mutation | No mutation | Caller must supply context/authority, confirmation, history and durable transaction |

Recommendation: default Protect, explicit Transfer, no automatic priority by class code or inference score. Show affected pixels and object IDs; exact preview before confirmation, no automatic deletion. Keep diagnostic Semantic Map read-only. All choices remain subordinate to DEC.01–06 and the existing 16 function/12 AI requirement scope.

The lab Region is a minimal immutable computational fixture, not a persisted object or new product entity. The plan function does not validate actual taxonomy, Geometry Intent, session, revisions, locks from trusted authority, user confirmation, attributes, provenance or consumer contracts. No GUI, writer or AI integration. No release or development flags changed. Do not merge into main or Geometry feature branch before approved admission.
