# R1.2 worker increment

Single in-process QThread; no concurrent user writes, no forced termination. Result/error handled in GUI thread after finished. Import and export cancel before commit/replace. Explicit non-cancellable augmentation, Mock and backup. Regressions include previous-file preservation and worker failure/retry. Existing Qt E2E now waits for actual worker completion.

R1.2A/B implemented; R1.2C/D partial: indeterminate progress, cooperative cancellation at publication boundary, recoverable Python exceptions only. No persistent job journal, process isolation, crash reconciliation or load qualification. R1.3A–C remain open apart from existing SQLite backup. CI required on new HEAD.
