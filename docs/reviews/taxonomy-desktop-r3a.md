# TAX-R3A — Project classifier desktop presentation

Base c5f2907a1d8416ad0db9dc9b95dec12a21cbb67a. Implementation candidate; actual Qt acceptance pending.

Asset editor uses the exact verified bound snapshot, not the current project selector. Display code/title in class combo and object inventory; keep the underlying stable categoryId and geometry unchanged. New searchable tree picker retains ancestors, prevents selection of inactive/group/material-only entries and requires explicit selection. Material dialog search retains checked hidden items; migration displays old pinned and new candidate code/title; attribute and reviewer list display code/title. Legacy unbound classes retain existing names.

No server v2 negotiation, LIVE submission, historical migration, cache availability or full visual acceptance claim. Remaining TAX-R2 / R4–R8 open. Tests included in existing Desktop Mock matrix.
