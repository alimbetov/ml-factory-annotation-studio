# SOURCE-R1A — prepared SERVER_IMAGE submission

Baseline 325ec94c522734dfb7dc4e37ffc661796e738a4e. Implementation only until fresh exact-SHA CI.

- Original direct-image metadata formats 1/2 and wire schemas are retained. Prepared images use explicit MOCK metadata format 3 (typed attributes still mandatory where applicable).
- Maximum eight PREPARE edges; local parent/source/group/hash/recipe checks; authority independently replays exact source fixture through the declared recipes and compares metadata, final bytes and SHA-256. No raw reupload. The original task and lease are retained. New freeze/send checks compare local lineage against the immutable package.
- Authored domain tests cover one/two PREPARE edges, review preview, rehashed tampering and changed local recipe. No new physical UAT or LIVE claim.
- Engine replay depends on compatible Pillow/runtime; cross-version historical replay and authoritative source grouping remain open. No augmentation submission, local registration, video submission, split or DatasetVersion admission. No branch/PR deletion in this increment.
