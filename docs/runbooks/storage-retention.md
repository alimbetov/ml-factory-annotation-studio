# Local storage management — R1A
Close the Desktop application first for CLI operations. Use the exact existing
Studio workspace (the directory containing studio.sqlite3, not the shared
MOCK authority root). Backup important work before maintenance.
 
    python -m scripts.workspace_retention /path/to/workspace report
    python -m scripts.workspace_retention /path/to/workspace policy --material-days 180 --temporary-days 1 --quarantine-days 7

Report includes disk files, logical BLOB counts in bytes, reusable SQLite pages,
old-by-import materials (not eligible), exact disposable CAS scratch candidates
and quarantine journal. Never sum logical BLOB bytes and physical DB size.
A scan initializes the additive retention tables if absent; it never deletes
files. For a listed verified scratch candidate only:

    python -m scripts.workspace_retention /path/to/workspace quarantine objects/ab/.pending-abcdefgh
    python -m scripts.workspace_retention /path/to/workspace restore RECORD_ID
    python -m scripts.workspace_retention /path/to/workspace recover RECORD_ID

After at least seven days, reverify and explicitly purge an individual record:

    python -m scripts.workspace_retention /path/to/workspace purge RECORD_ID --confirm

No automatic purge; current material eligibility is always zero. Never manually
delete unknown paths or SQLite BLOBs based on age. Quarantine preserves bytes
until purge; moving a file does not free its space. Recovery requires both
journal and file state; ambiguous paths are blocked for manual review.
 
    python -m scripts.workspace_retention /path/to/workspace maintenance
    python -m scripts.workspace_retention /path/to/workspace maintenance --vacuum

Checkpoint truncates WAL if idle. VACUUM may reclaim unused DB pages, needs
free space, and is not guaranteed to free significant space when live data
occupy the DB. No secure erasure guarantee. User exports/backups outside
workspace, shared MOCK authority files, model packs and system temp files
are excluded; separate ownership and retention policies required.
