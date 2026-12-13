# RETENTION-R1B operational controls
Use a closed existing Studio workspace. Retention settings in Desktop via
Хранилище · Retention. Shared MOCK authority is aggregate read-only, excludes
other scope trees. Disk warning >=80%, critical >=90% displayed on report.
No automatic import blocking. Backup and export labels are diagnostic only;
protect all backups, exports, user originals, published CAS objects and unknown
files. The graph lists declared local source/canonical/video/frame hashes,
not proof of global reference completeness or content integrity.

    python -m scripts.workspace_retention /path/to/workspace reference-graph

Scheduled scratch cleanup is disabled by default. Opt in explicitly:
    python -m scripts.workspace_retention /path/to/workspace schedule quarantine --confirm
    python -m scripts.workspace_retention /path/to/workspace tick

The operator can invoke tick once per day from their OS scheduler, only while
Desktop is closed; no OS schedule is installed by this project. Workspace lock
and no running jobs required. At most 25 actions, minimum 7-day quarantine,
revalidation before each action. Enable automatic removal of eligible scratch
duplicates only if deliberately desired:
    python -m scripts.workspace_retention /path/to/workspace schedule purge --confirm
Disable:
    python -m scripts.workspace_retention /path/to/workspace schedule off --confirm

A tick never deletes business materials or published CAS objects. Interrupted
intents require explicit recovery. A failed run records its attempt and does not
retry automatically within 24 hours. No automatic deletion of user exports or
backup copies. External directories not scanned. Back up important work.
