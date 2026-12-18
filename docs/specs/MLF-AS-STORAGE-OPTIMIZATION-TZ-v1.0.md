# MLF-AS-STORAGE-OPTIMIZATION — SQLite + CAS Performance Optimization

**Техническое задание, v1.0 — DRAFT / OWNER REVIEW**  
**Дата:** 17.12.2026  
**Проект:** ML Factory Annotation Studio Universal2D  
**Репозиторий:** `alimbetov/ml-factory-annotation-studio`  
**Исследованный baseline:** `feature/geometry-portfolio-r1-r7`, `d7792519ce84f12f860db48b4dd5cbae8101a272`; main `450a2a14c6652be97528a99d82155ea946bf05a7`.  
**Нормативность:** проект дополнения к `docs/specs/universal2d-storage-architecture-r1-r12.md` и FC.05–FC.06 Foundation v2.0. Не самостоятельный этап, не разрешение миграции, не замена R2-RQ.1–8 и ST.R1–R12. Выполнять после текущей квалификации ISTE, за исключением уже согласованных Large Image Resource Qualification проверок временной истории. Все новые требования OPEN до фактического evidence.

## 1. Цель и границы

Снизить latency, peak RSS, I/O и рост временного дискового пространства, сохраняя точные данные и все существующие бизнес-сценарии. SQLite остаётся единственной локальной транзакционной СУБД для своего домена; использовать существующие отдельные workspace и MOCK authority DB без введения нового шардинга. CAS — scoped immutable storage тяжёлых объектов, после существующих gates. KISS/YAGNI/DRY/SOLID, Feature Freeze, Architecture Freeze. Запрещены новые сервисы, DTO, инструменты аннотации, форматы, автоматический GC authoritative objects, автоматическое удаление ревизий, ослабление durability, новая schema version без согласования. No new phase. Не обещать улучшение без измерения.

## 2. Проверенный baseline и гипотезы

| ID | Факт по коду | Следствие / проверка |
|---|---|---|
| B01 | `backend/studio/db.py:178–225`: read-only fence, повторная проверка, FK ON, busy_timeout 10000, synchronous FULL; BEGIN IMMEDIATE для writer, соединение закрывается | Сохранить гарантии; измерить connect/fence overhead, длительность блокировок |
| B02 | `db.py:267–290`: WAL при инициализации, assets(project_id,created_at,id), (project_id,source_sha,created_at,id), (project_id,parent_id,parent_revision,kind); PK annotation_revisions(asset_id,revision) | Не дублировать индексы; анализ фактических SQL |
| B03 | `service.py:109–186`: `_asset` SELECT *, `list_assets()` выбирает latest objects_json, возвращает весь список и вызывает `_current` с JSON decode и image_disposition | P0: лёгкая проекция списка; разделить list/detail, оценить N+1 и stale/hidden semantics |
| B04 | `db.py:273–290`: canonical_blob NOT NULL, revision status DRAFT/APPROVED находится в annotation_revisions, не в assets | CAS Primary не завершён; нельзя создавать индекс assets.status, нельзя фильтровать все historical DRAFT вместо latest |
| B05 | `content_store.py`: put_stream/copy_verified, max object 256 MiB; `workspace_content.py:47–80`: mirror fetchall metadata, затем читает каждый BLOB целиком | Проверить streaming consumer coverage, bounded batches; 256 vs 512 MiB archive compatibility — existing open gate |
| B06 | `service.py:1087–1117`: SQLite backup API, integrity/FK and v8/v9 verify; backup не включает полную CAS object set | Переиспользовать, не выдавать SQLite-only backup за CAS backup |
| B07 | `desktop/app.py:198–229`: install clears Undo/Redo, pending, AI, guard, paint cache; `4529–4564`: reload after commit; при ошибке — reset/reopen recovery | Не переписывать работающий cleanup, доказать успешный/неуспешный/commit-known-reload-fail lifecycle |
| B08 | History 50 / 256 MiB, Overlay 512 MiB; `iste_geometry.Budget` расчётные квоты не measured RSS | Единый preflight совокупных расходов, не удваивать кэш/буферные бюджеты |

B01–B08 — inspection, не измеренная производительность и не полный semantic inventory. Проверить актуальный exact SHA перед работой. Ссылки: [db.py](https://github.com/alimbetov/ml-factory-annotation-studio/blob/d7792519ce84f12f860db48b4dd5cbae8101a272/backend/studio/db.py), [service.py](https://github.com/alimbetov/ml-factory-annotation-studio/blob/d7792519ce84f12f860db48b4dd5cbae8101a272/backend/studio/service.py), [desktop/app.py](https://github.com/alimbetov/ml-factory-annotation-studio/blob/d7792519ce84f12f860db48b4dd5cbae8101a272/desktop/app.py).

## 3. Архитектурный контракт

```
Desktop GUI / existing worker
  ├─ Metadata list / lazy details ── SQLite indexes + short transactions
  ├─ Editor draft ── bounded Undo/Redo, pending evidence, scratch
  ├─ Atomic Save ── existing revision + intent + task + evidence owner
  └─ Media read/write ── existing ContentStore / WorkspaceContent
                          └─ scoped CAS, verified SHA-256 + size
```

SQLite хранит authority metadata, taxonomy/policy, business references, revision/intent/provenance, receipts, jobs и допустимые небольшие structured payloads. CAS хранит exact immutable bytes по разрешённым ролям. Legacy BLOB остаётся authoritative до G3/G5 по существующему ТЗ. Никаких sentinel BLOB, абсолютных persisted paths, global cross-scope dedup или разрешений по hash. Не переносить immutable evidence в CAS только ради уменьшения DB без отдельной квалификации и owner decision.

## 4. Функциональные требования оптимизации

| ID | Требование | Приоритет / трассировка |
|---|---|---|
| OPT.01 | SQL Inventory & Baseline: карта всех queries, scope, frequency, transaction, rows, bytes, SQL plan, caller, hot/cold, read/write; schema/index/trigger inventory; actual fixture | P0, ST.R1–R2/RQ.3 |
| OPT.02 | Metadata Projection & Lazy Detail: list возвращает только требуемые поля; не читать media/objects_json/evidence целиком для строки GUI; detail по exact asset/revision, только по запросу. Для disposition, counts и фильтров доказать семантический эквивалент; если требуется derived summary — сначала доказать необходимость, отдельно согласовать schema/authority/rebuild | P0, ST.R7/FC.06 |
| OPT.03 | Keyset Pagination: индексируемый курсор (created_at,id) + project scope, stable ordering; bounded LIMIT, исходный UI page navigation; exact latest revision, hidden/discard exclusions, user/role filters; корректность при concurrent changes, refresh anchor; не держать транзакцию на время просмотра UI | P0, ST.R7 |
| OPT.04 | Index Qualification: EXPLAIN QUERY PLAN + benchmark. Composite/partial/covering/expression только по measured query patterns, preserve FK and UNIQUE; измерить write amplification и DB bytes; не индексировать огромный JSON/BLOB. Возможный assets(parent_id) для проверок зависимостей без project predicate — только после proof. PK revision уже покрывает поиск по asset_id/revision; не дублировать. Partial index status — только для существующих запросов по historical status, не подменять current state | P0, ST.R2 |
| OPT.05 | Transaction & WAL: short read/write scopes, heavy decode/hash/AI outside writer lock, pre-commit recheck authority/revision/protection; bounded batch import only preserving existing atomic business boundary; monitor BUSY, wait, WAL pages, checkpoint progress. No retry of ambiguous commit blindly. | P0, ST.R5–R6 |
| OPT.06 | Process-aware resource preflight: общий расчёт outstanding SQLite connection caches + Python/native arrays + Qt/ONNX + History/Overlay + CAS chunks + overhead. Reserve headroom; allocation estimates not RSS promises; deny/cancel before mutation; reduce future cache/chunk/tile/concurrency only, no semantic changes. | P0, ST.R3/RQ, ISTE Large Image |
| OPT.07 | CAS streaming: existing APIs, exact verified byte/size per role, bounded chunks; avoid accumulating whole workspace via fetchall/payloads; use stable snapshot or serialized writer boundary for mirror/backup; separate unique object counts/business refs; enforce per-role limits, no silent 256/512 MiB change | P0, ST.R3–R6 |
| OPT.08 | History lifecycle: clean volatile history only after confirmed committed revision and validated new editor context; failed save preserves draft; committed-but-reload-failed recovery blocks stale edits, no false rollback; measure repeated save memory. | P0, FC.05/ISTE Large Image |
| OPT.09 | Storage maintenance: existing Storage / Retention screen and worker. DB/WAL/page/freelist, logical vs physical CAS, temp/staging/backup bytes; version-aware PRAGMA optimize; controlled checkpoint, no automatic VACUUM/GC or history purge | P0 diagnostics, P1 measured tuning; ST.R11–R12 |
| OPT.10 | Backup/Restore & Recovery: consistent DB snapshot + protected verified CAS set and journals; scope/identity/history, hashes, role inventory; process-crash, cancel, disk full, tamper and stale state; no loss of committed revision within tested scope | P0, ST.R5/ST.R11 |
| OPT.11 | Qualification: compare exact baseline and candidate on identical fixtures/hardware; three OS; read/write plans, native GUI responsiveness, RSS, backup/restore; no PASS from synthetic only | P0, existing ST.R12/R2-RQ |

## 5. SQL design and index rules

Example list query shape only (not production patch):

```sql
SELECT a.id, a.name, a.kind, a.width, a.height, a.created_at,
       COALESCE(r.revision, 0) AS revision,
       COALESCE(r.status, 'DRAFT') AS status
FROM assets a
LEFT JOIN annotation_revisions r ON r.asset_id = a.id
 AND r.revision = (SELECT MAX(q.revision) FROM annotation_revisions q
                   WHERE q.asset_id = a.id)
WHERE a.project_id = :project_id
  AND NOT EXISTS (SELECT 1 FROM discarded_assets x WHERE x.asset_id = a.id)
  AND NOT EXISTS (SELECT 1 FROM discarded_derivatives d WHERE d.asset_id = a.id)
  AND (a.created_at, a.id) > (:last_created_at, :last_id)
ORDER BY a.created_at, a.id
LIMIT :page_size;
```

Первую страницу выполнять без cursor predicate. Поля status/disposition, parent/group, фильтры, visibility, review/receipt и taxonomy сверить с каждым потребителем; пример не является полным эквивалентом `list_assets()`. Не применять API list projection к export/backup/history, которым нужна полная геометрия. Keyset vs OFFSET: проверить одинаковые упорядоченные результаты, same-timestamp IDs, empty/last page, удаление/добавление между страницами, latest revision transition. При необходимости неизменяемой выдачи использовать согласованный snapshot/manifest, не обещать snapshot между независимыми транзакциями. Данные scope брать из existing authority, не доверять произвольному cursor.

Индекс-кандидат при подтверждённом query hotspot: `CREATE INDEX ... ON assets(parent_id)`; existing `(project_id,parent_id,parent_revision,kind)` не обязательно эффективен для parent-only query. `annotation_revisions(asset_id,revision)` уже PK. Частичный индекс по APPROVED возможен лишь для запроса существования historical approved (не current approved). DDL, ANALYZE и PRAGMA optimize тестировать на disposable copy; проверять sqlite_version(), compile options, actual schema and plans. Не применять механически `WITHOUT ROWID`, R*Tree, FTS5, mmap, page_size или auto_vacuum; требуют отдельного measured use case. Шардинг/ATTACH не использовать для атомарных workflow.

## 6. Resource contract and WAL

Сохранить existing `journal_mode=WAL`, `synchronous=FULL`, `foreign_keys=ON`, `busy_timeout=10000` и version fence. Проверять их фактическое значение на каждом подходящем connection. Не менять на NORMAL/OFF ради benchmark. Read-only probe не заменяет migration lease. Один writer; никакого ожидания длительного BUSY в UI thread. Checkpoint PASSIVE в idle worker — кандидат; логировать busy/log/checkpointed, long readers; RESTART/TRUNCATE только при доказанном safe boundary и capacity, не после каждого Save. Не копировать active DB/WAL/SHM по отдельности. WAL autocheckpoint и journal_size_limit не hard cap WAL при активном читателе.

Предварительный cache experiment (не норматив): baseline default, 8/16/32 MiB на connection; суммарный envelope с реальным количеством connections и DB schemas. `PRAGMA cache_size` negative KiB — suggested page cache, не RSS cap; budget includes native memory. Не вызывать тяжёлую диагностику при каждом кадре/SQL. `PRAGMA optimize` после утверждённого index change и на обоснованной maintenance boundary с поддерживаемой версией SQLite; не на каждом short-lived transaction. Cache changes must not alter canonical geometry/evidence. Сохранять 80/90% disk warning/critical и 512 MiB + estimate reserve; оценка включает DB/WAL, staging, temporary sort files, CAS, backup and migration highwater, без двойного счёта. No disk reservation claim.

## 7. Volatile history and durable revision lifecycle

| Событие | Оперативная история | Durable evidence |
|---|---|---|
| Edit/Undo/Redo | Bounded 50 entries / 256 MiB, exact geometry + intent + pending evidence; preview/scratch released when stale | Не публиковать отменённые/промежуточные состояния как принятые |
| Save started | Freeze coherent snapshot, no stale mutation | Existing revision/policy validation |
| Save failed before commit | Preserve draft, stacks, pending chain, dirty state; retry after clear diagnosis | No partial revision/evidence |
| Commit succeeded + reload verified | Clear undo/redo/pending redo, pending AI/evidence, mask scratch, seed requests, obsolete preview/cache; new revision base | Immutable revision and all accepted evidence preserved |
| Commit known, reload failed | Block old edit context; existing recover_published_asset/reset/reopen; report committed revision, not rollback; no duplicate save | Committed revision preserved |
| Commit outcome unknown | Reconcile trusted operation/revision identity before cleanup/retry; preserve recoverable draft as permitted | No guessed outcome |

RAM cleanup releases references, not guarantee RSS immediately falls; measure retained buffers, RSS plateau, allocators and QImage/ONNX independently. Do not clear user history before commit. No automatic deletion of historical revisions, approved/sent/training-bound, taxonomy, policy, lineage, restore references. `VACUUM` does not delete logical rows or solve unbounded authoritative history. Delta/structural sharing deferred until measured history bottleneck and exact Undo/Redo/Evidence parity; no new format now. Check current install and postcommit recovery before modifying.

## 8. CAS, retention, maintenance and recovery

Reuse existing content_store, workspace_content, storage_inventory, retention, workspace_restore, jobs, authority boundaries. Hash/verify exact scoped object first; short metadata transaction second; idempotent publication/reconcile existing journal. Never equate CAS digest or COMMITTED mirror record to business publication. Crash before reference commit may leave orphan; do not delete automatically. Reference graph includes all revisions, hidden/discard, source/parent, AI/model context as required, taxonomy/policy, SARA, outbox/receipt, package and backup pins. Uncertain objects preserved. Scratch/quarantine per existing policy and authorized audit; no changes to retention clocks or legal purge. SQL free pages are reusable; report physical and logical bytes separately. Controlled VACUUM only owner-approved, offline maintenance, verified backup, disk capacity (including transient copies), version/row identity/reference/byte parity afterwards. No automated compaction after save. CAS Primary backup must include exact reference object set plus SQLite snapshot, manifest, checksums and protected journals; restore into fresh scope root and validate before publication. Preserve existing G0–G5 gates and legacy BLOB copy until approved retirement.

## 9. Qualification matrix and proposed acceptance

| ID | Scenario | Required result |
|---|---|---|
| Q01 | List first/next/deep page, all filters, 10k materials; 100k and 1M synthetic metadata stress (optional extended, distinct from media workload) | Exact ordered IDs/status/disposition; no missing/duplicates in stable dataset; bounded result rows; no full media/geometry list decode, unless proven existing required summary with approved equivalent |
| Q02 | SQL plan and index candidate, before/after identical workload | Indexed access for intended selective hot queries where justified; no unexpected full scan/temp sort hotspot; demonstrate benefit or reject index; measure DB/write cost |
| Q03 | Repeated Save (100 cycles proposed), failed commit, committed reload fail, cancel, stale revision | 0 lost committed revisions, 0 duplicate commits, exact evidence; temporary history empty after confirmed reload; failed save unchanged; RSS plateau measured |
| Q04 | Concurrent read/list and Save/import; long reader WAL stress | No partial writes, no lost revisions, responsive GUI, bounded wait/error; checkpoint progress/recovery, no forced destructive action |
| Q05 | CAS identical 1/10/25 GiB workloads, 10k references; actual bytes vs metadata synthetic; duplicates/unique | 100% mandatory references and exact SHA/size; unique count separate; bounded stream peak memory, no cross-scope dedup, no new heavy authoritative BLOB after G3 |
| Q06 | Disk reserve breach, ENOSPC, cancellation, process exit at staging/hash/publish/metadata commit | Fail closed, exact prior committed state/reconciliation, no unverified object published or auto-orphan deletion |
| Q07 | Backup/restore v7/v8/v9 and applicable CAS candidate; missing/tampered object, wrong scope/schema, invalid archive, historical evidence | Exact restore and deterministic replay; reject corruption; complete CAS backup not SQLite-only; no claim physical disk-loss RPO=0 |
| Q08 | Native desktop Windows/macOS/Linux; representative 1–60 MP; AI/ISTE, import, browse, edit, save/reopen, export | Existing semantic gates preserved; actual measured RSS, Paint p95 ≤33 ms / Input p95 ≤100 ms where existing ISTE SLA applies; no extension of scope |
| Q09 | Maintenance and negative tests: version fence, integrity/FK, read-only diagnostic, checkpoint under load, cleanup protections | `integrity_check=ok`, `foreign_key_check` empty, preserved immutable rows, no automatic authoritative deletion |

Performance numbers are candidate targets only, require baseline and owner approval before gate. Suggested initial experiment: page size 100–200 (existing UI semantics preserved); >=30 timed runs per cold/warm scenario, report p50/p95/p99 and worst case with sample count; for candidate hot queries target ≥20% p95 reduction or documented memory benefit with no material write/latency regression (candidate tolerance 5% after noise calibration). No arbitrary absolute latency SLA for DB; agree after baseline per existing §8.3. Record CPU/RAM/disk/OS/FS, Python/SQLite versions and options, fixture hash, logical/physical sizes, cache settings, exact SHA, worker concurrency, cold/warm method, RSS sampling method, page count/freelist and WAL highwater. Stress 100k/1M synthetic metadata does not establish actual ingestion or storage throughput. Report failure, skipped, queued explicitly. OS-specific evidence, no cross-SHA carryover. Native pilot separate.

## 10. Acceptance and sequence (within existing package)

1. Baseline and semantic inventory, actual query/plan evidence; approve budget and target thresholds.
2. Optimize proven list/detail, keyset, query/index routes without new schema authority; test parity.
3. Qualify volatile history and resource preflight; only change measured defects. Preserve ISTE exact semantics.
4. Integrate CAS streaming/backup/retention fixes via existing ST gates; no premature migration.
5. Run actual same-fixture before/after, three OS, fault/restore, Exact-SHA CI; owner admission of schema/index changes and separate legacy retirement decisions.

Final verdict remains HOLD until all applicable P0 criteria have exact-SHA evidence. No additional stage, no merge authorization in this document. Main and feature branch unchanged by drafting this TZ; no implementation or tests performed. Remaining blockers: CAS primary admission, complete semantic inventory, role-specific bounds, measured RAM/latency, exact-SHA CI, actual native ISTE Large Image qualification. Owner decisions: approve supplement, benchmark profile and thresholds, index/migration changes if proven, compaction/legacy retirement separately. 100k/1M tests and example cache/page values are proposals, not approved business limits.

## References

- Project: [Storage R1–R12](https://github.com/alimbetov/ml-factory-annotation-studio/blob/d7792519ce84f12f860db48b4dd5cbae8101a272/docs/specs/universal2d-storage-architecture-r1-r12.md), [Foundation v2.0](https://github.com/alimbetov/ml-factory-annotation-studio/blob/d7792519ce84f12f860db48b4dd5cbae8101a272/docs/specs/annotation-studio-universal2d-foundation-final-v2.0.md).
- SQLite official: [WAL](https://sqlite.org/wal.html), [PRAGMA](https://sqlite.org/pragma.html), [VACUUM](https://sqlite.org/lang_vacuum.html), [temporary files and multi-DB atomicity](https://sqlite.org/tempfiles.html), [query planner](https://sqlite.org/queryplanner.html), [partial indexes](https://sqlite.org/partialindex.html), [row values](https://sqlite.org/rowvalue.html), [backup](https://sqlite.org/backup.html). Public documentation explains mechanisms; project-level performance must be measured separately.
