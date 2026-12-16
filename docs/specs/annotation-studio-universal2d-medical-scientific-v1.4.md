# MLF-AS-GAZ-UNIVERSAL2D-MEDICAL-SCIENTIFIC — Техническое задание v1.4
Дата: 2026-12-16. Репозиторий: alimbetov/ml-factory-annotation-studio. Ветка: main. Reviewed baseline: 3b31d549a88ee35b466d6dcd594633044efa0c03.

**Статус: TECHNICAL SPECIFICATION CANDIDATE / OWNER & INDEPENDENT REVIEW REQUIRED / IMPLEMENTATION HOLD.**
Назначение: профессионально расширить существующее ядро IMAGE_2D по четырём направлениям — Native Pixels, Spatial Geometry, Medical Privacy, Scientific Quality. Research Use Only / Assisted Only. Не является допуском к диагностике, production, LIVE или обучению на медицинских данных.

## 1. Нормативная связь и границы

Документ конкретизирует [Product Direction v1.3](annotation-studio-universal2d-product-direction-v1.3.md) и [Medical v1.2](annotation-studio-universal2d-medical-v1.2.md), сохраняет применимые требования [Medical v1.1](annotation-studio-universal2d-medical-v1.1.md) AT.01–50 и ML.R01–15, использует [Storage R1.3](universal2d-storage-architecture-r1-r12.md) как единственный нормативный источник по миграции хранения. [IA R0.4](../qualification/universal2d-medical-implementation-admission-r0.4.md) и [IA R0.5](../qualification/universal2d-medical-readiness-audit-r0.5.md) — supporting design/evidence, не альтернативные архитектуры. После согласования v1.4 станет единым детальным ТЗ четырёх направлений; не отменяет прежние gates, существующий Universal2D release scope, mlH915, SARA и исторические wire contracts. При конфликте scope применяется v1.2/v1.3 до явного решения владельца.

### 1.1 Цель продукта
Единая настольная рабочая станция для промышленного, медицинского и научного CV: получение разрешённого 2D материала → техническая/приватностная проверка → нативная плоскость → ручная/assisted разметка → QC → неизменяемая отправка → независимое ревью → утверждённый snapshot → group split → допустимая SARA только TRAIN → task-specific projection → независимый ML consumer. Не создавать второй редактор, вторую БД, отдельный geometry engine, параллельный taxonomy/work registry, медицинский микросервис или новую ML task family. KISS/YAGNI/DRY/SOLID; модульный монолит. Python 3.12/PySide6/SQLite/существующие ONNX и NumPy; Data Factory Java/Vaadin/PostgreSQL/RustFS — отдельный согласованный контур. Без новых runtime dependencies до отдельного dependency admission.

### 1.2 Scope и форматы
| Формат/возможность | Приоритет/граница | Gate |
|---|---|---|
| JPEG/PNG и действующий Photo/Video | RETAIN, точное историческое воспроизведение | TR.R1/PQ.01 |
| Restricted NPY 1.0 scalar HWC | Внутренний кандидат native plane, не самостоятельный пользовательский формат | TR.R2 |
| TIFF 8/16-bit | P0: ограниченные 2D plane/page; allowlist codec/dtype/photometric отдельно | MED.R3 |
| DICOM Single Frame | P0: только явно квалифицированные SOP/Transfer Syntax/pixel layout | MED.R4 |
| Window/Level, calibration | P0: применительно к конкретной модальности | MED.R5 |
| DICOM SEG | P0: binary 2D, точная grid/source/frame/segment identity | MED.R6 |
| Bounded OME-TIFF и DICOM multiframe | P1: явная plane/channel/page/frame selection, без 3D | MED.R10 |
| BigTIFF/SVS/NIfTI/NRRD и большие контейнеры | DEFERRED: только отдельно допущенные prepared 2D derivatives | MED.R11/R11A/R11B |
| 3D, PACS/EHR, диагноз, clinical decision support, ECG/EEG | EXCLUDED / независимое исследование HOLD | Не MED.R12 |

Действующие шесть профилей: CLASSIFICATION, OBJECT_DETECTION, INSTANCE_SEGMENTATION, SEMANTIC_SEGMENTATION, ANOMALY_DETECTION, ORIENTED_BOUNDING_BOX. Не все профили применимы к каждой модальности. Отсутствие задачи не означает отрицательный пример. Никакой автодиагностики, автоматического принятия AI-предложения или clinical claim.

### 1.3 Текущий baseline (не финальный seal)
- Exact-SHA [Medical CI 49829621853](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49829621853/job/153539872527): Linux/Darwin/Windows, Python 3.12, NumPy 1.26.4, 36/36 native CAS cases, 9/9 storage negatives, 12/12 cross-platform byte parity; 72 malformed NPY rejections. Scope SYNTHETIC_NATIVE_CAS_MATRIX_ONLY. Ни TIFF/DICOM decode, ни clinical data, ни physical GUI этим не квалифицированы.
- [Desktop 49829621951](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49829621951): Linux/Windows success; macOS cancelled; workflow not green. Classical macOS rerun queued at observation. Active ONNX workflow success не означает autonomous quality acceptance; прежний quality FAIL и human OPEN сохраняются до новой фактической оценки.
- [macOS smoke](../reviews/storage-final-smoke-rq-macos.md): e6dfca3, APFS 91.93%, guard preserved, native GUI/импорт/ревью/backup HOLD. Storage R3 isolated proof не CAS Primary; semantic consumer closure, architecture approval, migration, human pilot, physical UAT, LIVE OPEN.
- MR.R2–R4 PASS только для указанного SHA и synthetic scope. MR.R1/R5–R10 OPEN. TR.R1 LOCKED. Новый документ не переносит PASS на новый SHA.

## 2. Архитектурные инварианты и переиспользование
Один immutable source identity; одна authoritative native plane identity на конкретную selection; существующая annotation revision и task policy. Пять представлений не являются пятью авторитетными копиями:
1. Stored native pixels (точные декодированные значения).
2. Quantitative values + validity + units (явное проверенное преобразование).
3. Display projection (временный буфер, Window/Level/LUT).
4. AI projection (версионированный preprocessing, обратное отображение prompt/mask).
5. Training projection (отдельно квалифицированный loader/target mapping).
Raw source bytes остаются отдельным immutable evidence, не заменяются производным изображением; для prepared plane удалённый parent не дублируется и не считается локально верифицированным.

| Existing component (backend/studio/) | Переиспользовать | Обязательное изменение после допуска |
|---|---|---|
| images.py, source_preparation.py, source_local.py | raster import/identity/registration | явная encoding dispatch, legacy adapter, native admission boundary |
| geometry.py, cv2d_geometry.py, cv2d_revision_draft.py | pixel-edge geometry, masks, revision | связать plane/grid identity; не переписывать 2D engine |
| standardization.py, sara.py, sara_exchange.py, sara_review.py | ROI, source-backed replay, review gate | dtype/geometry-preserving native ROI и inherited group |
| cv2d_source_provenance.py, source_groups.py | source/group lineage | typed selection, authority-verified prepared source, grouping gaps |
| content_store.py, workspace_content.py, db.py, storage_budget.py, storage_inventory.py, retention.py | existing storage + recovery | только общий Storage R1.3 transition, version fence, per-role budgets |
| cv2d_task_policy.py, cv2d_policy_authority.py, project taxonomy | существующая task/taxonomy authority | scoped modality guideline and coverage, category_code/title preserved |
| cv2d_submission.py, cv2d_submission_schema.py, mock_review.py, review_workflow.py | immutable receipt, claim, review | versioned native dispatch, verify exact plane/manifest, no self-review |
| cv2d_dataset_contract.py, cv2d_dataset_recipe.py, mock_dataset.py, dataset_summary.py | recipe, immutable snapshot/locks | patient/specimen grouping, qualified six-profile projection, card |
| export.py, semantic_export.py, mock_dataset_export.py, mock_dataset_delivery.py | historical export and two-file delivery | approved new version only; no PNG masquerade |
| data_quality.py, current Qt/AI/model manager | QC, editor, worker, existing portfolio | native display/inspector, modality-aware advisory QC, derived AI input |

Таблица — начальный design map, не исчерпывающий semantic inventory. MR.R6/RQ.F2 обязаны закрыть все реальные call sites, SQL, UI, jobs, tests, migration/backup/export/retention; у каждого disposition RETAIN/ADAPT/BLOCK/DEFER, input/output roles, tests, owner и exact-SHA evidence. Новые сущности/поля допустимы только после доказанной необходимости, отсутствия дубля и отдельного утверждения schema/contract. Никакой реализации по этому документу до согласования TR.R0/MED.R2.

## 3. Направление A — Native Pixels (NP)

| ID | Нормативное требование | Приёмка |
|---|---|---|
| NP.01 | Хранить exact raw source SHA/size и immutable native encoded SHA/size раздельно; не путать raw endian/codec и normalized decoded values | independent digest и pixel oracle; replay historical PNG без изменения bytes |
| NP.02 | Явный encoding/version dispatch до чтения/декода; неизвестный формат блокировать, NPY не передавать legacy PNG parser | positive/negative route matrix; unknown/renamed/truncated отказ |
| NP.03 | Кандидат restricted NPY 1.0: scalar HWC, C-order, descriptors `\\|u1`, `<u2`, `<i2`; normalize endian только value-preserving | target matrix 3 OS; dtype/shape/value/byte oracle |
| NP.04 | Проверить encoded bytes, header, dimensions, checked multiplication, payload length и decoded budget до allocation; запрет pickle/object/structured/float в initial proof, NPZ, trailing bytes, unsupported layout, extra/duplicate header keys | malformed/bomb/overflow, unsupported source combinations, no partial publication |
| NP.05 | Native samples не меняются из-за display, AI, save, review или export; validity/padding отдельно, не заменять неизвестные значения нулями | before/after native SHA + маска/geometry equality; reopen/replay |
| NP.06 | Native source selection explicit: page/frame/plane/channel, zero-based internal index, source index mapping documented; не угадывать оси | asymmetric fixture, first/last/out-of-range/ambiguous selection |
| NP.07 | Derived display/projection cache keyed by exact plane + projection version/params; invalidate stale AI/prompt result on identity change | cross-plane/cache mismatch, cancel/restart, stale completion rejected |
| NP.08 | Native ROI/SARA — exact source-backed slice with fixed H/W, inherited lineage/group, no padding/resampling/hidden intensity change; rotation/flip disabled by medical default | source bounds, exact sample/mask oracle, inaccessible parent blocked, independent review, TRAIN-only |
| NP.09 | Training projection explicitly declares dtype/channel/order/range/units/validity/resize/target mapping; never infer from display; fit stats TRAIN only | independent actual bytes→tensor/target consumer with oracle |
| NP.10 | Preserve legacy JPEG/PNG/video and v2/v3.0/v3.1, two-file delivery; no mass conversion or fake empty BLOB | exact historical replay/export, upgrade rollback/reopen, 3 OS |

Примечание к NP.03: чтобы избежать неоднозначности таблицы, точные строковые дескрипторы: `|u1`, `<u2`, `<i2`. Proof bounds: H/W 1..4096, channel=1, header<=1024 B, payload<=64 MiB; максимально достижимый payload для текущего allowlist 32 MiB (4096² x 2). Это не production decoder budget; не расширяет существующие storage limits. RGB и другие TIFF/DICOM combinations допускаются отдельной матрицей, не автоматически. Не добавлять второй бинарный codec.

### 3.1 Native Plane Manifest — MR.R5 / IA.04 (logical candidate)
Нужен один неизменяемый canonical manifest, привязанный к native plane, не новый registry. Ниже logical field groups; точные JSON keys/limits/optional rules, public wire version, physical columns — утверждение MR.R5/IA.06/07 после independent Java/Python oracle. Идентификатор кандидата NATIVE_PLANE_1 внутренний, не public DTO version.

| Группа | Required semantics |
|---|---|
| encoding | явный manifest encoding ID/version |
| source | project-scoped sourceId/version, source SHA-256/size, admitted format/origin, verified authority reference for prepared derivative |
| selection | explicit page/frame/plane/channel selector, source index mapping, parent grid/ROI relation |
| samples | exact NPY SHA/size, H/W/C, dtype descriptor, C layout, channel semantics |
| decoding | decoder ID/version, approved decoding/value-preserving normalization policy |
| geometry | grid identity, coordinate convention, calibration state/space, origin, vectors/units when verified, source→plane transform |
| quantitative | units or UNKNOWN, validity/padding rules, exact transform ID/parameters or explicit not evaluated |

Canonical encoding candidate: UTF-8 strict, deterministic sorted keys and compact separators, explicit Unicode code-point policy (no implicit normalization; reject unpaired surrogates), no duplicate/unknown fields, nonfinite, implicit coercion or bool-as-int. Bounded exact integer counts/indices; fractional metadata as canonical decimal strings (no exponent, plus sign, signed zero, redundant leading/trailing zeros); lengths/ranges/rounding and vector tolerance require owner-approved schema and independent fixtures. Do not use arbitrary JSON serialization as accepted wire standard. SHA-256 covers exact manifest bytes, no self-hash, no subsequent approval/receipt inside identity. New source/selection/grid/calibration/transform/decoder-policy/pixel change creates new identity and review; display parameters do not. Authorization binds project/material/revision/policy/taxonomy/group/authority at existing submission/review boundary; a matching hash alone cannot authorize. Verify canonical serialization and actual referenced bytes separately. Reject stale/mismatched source/frame/dtype/shape/digest, swapped project, rehashed tamper, missing authority, altered calibration; prove display changes leave identity unchanged. Candidate approval requires full schema + golden UTF-8 vectors + independent Java/Python read/hash + semantic negatives; this document alone not MR.R5 PASS.

## 4. Направление B — Spatial Geometry (SG)

| ID | Нормативное требование | Приёмка |
|---|---|---|
| SG.01 | Canonical annotations on native grid, x=column, y=row; pixel-edge [0,W]×[0,H], centers (x+0.5,y+0.5) for integer indices | asymmetric non-square fixtures, exact boundary/mask oracle |
| SG.02 | Separate source/native/ROI/output/viewport and physical coordinate space; explicit transform chain and inverse for allowed operations; no viewport coordinates persisted | zoom/pan/HiDPI invariance, forward/inverse landmarks, crop origin |
| SG.03 | Calibration explicit VERIFIED/UNKNOWN/UNSUPPORTED logical state, coordinate-space and units; validated finite origin and independent direction vectors, spacing/region | known anisotropy/orientation, missing/invalid/conflicting calibration → pixel-only or fail |
| SG.04 | Physical length/area computed only for verified applicable region/space; no unsupported projection magnification or ultrasound/global scale | independent metric oracle; missing units/region/oblique tests |
| SG.05 | Image/mask grid, frame/plane, instance identity and overlap preserved; RLE authoritative where applicable, polygon derived/edited explicitly | bit-exact mask, same-class distinct instances, disconnected/overlap fixtures |
| SG.06 | Quantitative transform and validity separate from display; only qualified affine/LUT/units; do not infer HU from MR or arbitrary grayscale | signed samples, fractional slope/intercept, padding, clipping and unknown units |
| SG.07 | Window/Level/LUT/display never mutate native pixels/masks; explicit supported photometric/presentation semantics; no silent inversion of stored values | repeated display change + save/reopen exact SHA; modality-specific display oracle |
| SG.08 | DICOM SEG binary 2D exchange only exact source/frame/grid correspondence, segment number, stable instance/track mapping where supported; no implicit resample/union | independent decoder equality, wrong source/frame/orientation rejected, overlap preservation |
| SG.09 | Reuse magnifier, mask opacity and editor; pixel inspector distinguishes stored/quantitative/display values, units, validity; measurements only where verified | native GUI and offscreen Qt separate; labels/scale correct across HiDPI |

### 4.1 Coordinate and quantitative oracle candidate
Use P0 as physical center of first pixel, U as physical vector per increasing column, V per increasing row, expressed in the same verified space/units. For canonical edge coordinates (x,y):
```text
P(x,y) = P0 + (x - 0.5) U + (y - 0.5) V
length(delta x,delta y) = norm(delta x * U + delta y * V)
pixel area = norm(U cross V)  [or absolute determinant in 2D]
ROI first-center origin = P0 + x0 U + y0 V
```
For candidate synthetic P0=(10,20,30) mm, U=(0.5,0,0) mm, V=(0,2,0) mm: displacement (4,3) → sqrt(40) mm ≈ 6.324555 mm; pixel area=1 mm²; ROI at (x0=4,y0=3) first center=(12,26,30) mm. Physical polygon/mask area rules and tolerances require explicit independent oracle for geometry representation; no unsupported patient depth/volume. For DICOM source coordinate convention explicitly map source row/column spacing and direction cosines to U/V, do not swap axes or invent origin; index base conversion to external frame references qualified separately. Verify known landmarks and missing/degenerate axes. No general resampling in first native SARA.

Quantitative candidate affine oracle: stored int16 values [-1024, -1, 0, 1000], slope=0.5, intercept=-10; result [-522,-10.5,-10,490] in synthetic declared units, **unless padding/validity excludes a sample**; e.g. if -1024 is padding mark invalid, not valid -522. No claim of HU for this fixture. Actual DICOM transform, LUT, window function, calibration and numerical precision require allowed modality-specific contracts before activation. Unsupported transform blocks quantitative use; display fallback must be explicitly qualified, never silently interprets invalid physical units.

## 5. Направление C — Medical Privacy & Authority (MP)

| ID | Нормативное требование | Приёмка |
|---|---|---|
| MP.01 | Privacy admission before normal import/cache/thumbnail/outbox/log/AI; only synthetic or independently verified deidentified source until MED.R7 | denied input creates no normal material, temp/log/artifact inspection |
| MP.02 | Deidentification policy version + trusted attestation; pseudonymization not proof of anonymity; inspect metadata/private tags/EXIF and burned-in identifiers; unknown/unverified blocks | synthetic identifiers in metadata, pixels, filenames and archive entries; fail closed |
| MP.03 | No PHI or reversible identity mapping in normal workspace, receipts, routine logs, CI artifacts, exports; opaque approved references only; no raw PHI sent to external AI | log/export/crash/backup scan and egress test; restricted authorized source flow only |
| MP.04 | Prepared external plane: trusted authority binds admitted parent source/hash/version, exact selection/geometry/plane hash, deid state, allowed project/group; no fake parent replay | altered parent/selection, stale/wrong project, absent authority rejected |
| MP.05 | Reuse project membership, task lease, immutable receipt/review; no self-review, stale/foreign/revoked permission, no automatic approval | independent reviewer, concurrency/revocation/rework, immutable previous archive |
| MP.06 | Authority-owned opaque patient/specimen/experiment group; link all dependent studies/series/frames/ROIs/derived samples and verified aliases, namespaced by approved identity authority | grouping oracle, same group across different sources, alias conflicts, missing group blocked |
| MP.07 | Split connected components of verified group, source, exact content and approved duplicate relations; freeze cohort/seed, no group across TRAIN/VAL/TEST, no leakage via derived or normalization | adversarial shared patient, multi-source, transitive duplicate and conflicting existing split |
| MP.08 | Only reviewed eligible revisions enter recipe; superseded/unknown/invalid/unauthorized excluded; SARA only approved TRAIN, derived inherits group | leakage/negative/partial/rework fixtures, no trainingEligible from MOCK |
| MP.09 | Source retention, controlled backup/access, revocation and recovery governed by authority and applicable policy; no automatic deletion of original or unknown scratch; report limitations | restore/revocation/access proof, no stale permission, no PHI in evidence |

Privacy is a hard boundary, not a quality warning. For verified deidentified inputs, original preserved means exact admitted source bytes, not a mandate to copy identifiable pre-deidentification original into Desktop. Parent identifier mapping stays under separately authorized authority; no new PHI registry or raw patient fields introduced by this TZ. DICOM header anonymization alone insufficient (pixel overlays/private tags/burned-in text); no promise of fully automated detection. Any processing of unverified input outside normal storage requires separately approved bounded privacy workflow; otherwise reject. Unknown groups block patient-level scientific qualification; do not guess from filenames, raw UID strings or digest alone. Group identifiers are not proof of identity or anonymization. Cross-dataset/institution generalization not claimed without coverage and alias agreement. LOCAL/MOCK never LIVE authority, trainingEligible=false.

## 6. Направление D — Scientific Quality (SQ)

| ID | Нормативное требование | Приёмка |
|---|---|---|
| SQ.01 | Explicit task coverage and guideline version: complete/partial/verified negative/unknown/ignore semantics per existing policy, no new workflow statuses by default | absent labels not negative, incomplete detection blocked, ignore-aware consumer |
| SQ.02 | Separate technical validity, human-assisted proposal, independent reviewer approval and scientific reference; no confidence-score acceptance | raw proposal/rework/approved revision traced; unauthorized auto-approval rejected |
| SQ.03 | Independent reference protocol: qualified annotators, frozen guideline/cohort, repeated reading by two experts on prespecified subset, agreement and adjudication, uncertainty | blinded/reference provenance, reproducible inclusion/exclusion, missing expertise → OPEN |
| SQ.04 | Metrics and thresholds preregistered by task/modality, sample size rationale, unit of analysis, matching/empty/ignore rules, clustered CI when applicable | independent metric oracle including empty/absent/partial cases; no post-test threshold tuning |
| SQ.05 | Human-assisted evaluation vs manual and raw proposal: same rubric, paired/counterbalanced cases, include all failures/refusals; report final quality and actual correction/interaction/time | representative frozen cohort and independent assessment; no productivity claims from synthetic tests |
| SQ.06 | Modality-specific IQA advisory blur/contrast/noise/clipping/artifacts/resolution; technical corruption/privacy/authority hard fail; no auto enhancement/deletion or disease-associated bias | hard/soft separation, missing metrics NOT_EVALUATED; expert rationale only for advisory |
| SQ.07 | Deterministic dataset snapshot, group split before augmentation and fitting normalization; exact taxonomy/policy/recipe/manifest/receipt identity | rerun same plan, stale/concurrent lock rejection, zero leakage in verified cohort |
| SQ.08 | Per-profile training projection from native representation, valid units, channel/order, dtype, normalization, interpolation/ignore/label mapping | independent actual tensor/mask/SEG consumer; preserve target geometry, nearest-neighbor categorical masks |
| SQ.09 | Dataset Card within existing two-file versioned contract; provenance/license/usage, group counts, distributions, exclusions, reference and preprocessing/metric versions, known limits | independent consumer, manifest/summary parity, no PHI, reproducible exact bytes |
| SQ.10 | External-test/domain shift and subgroup reporting where evidence supports; no unsupported external generalization | acquisition/site/scanner/protocol strata, sample count, external holdout or explicit limitation |

### 6.1 Profile-specific scientific acceptance
| Profile | Candidate metric family (choose before test) | Critical semantic case |
|---|---|---|
| CLASSIFICATION | AUROC/AUPRC, macro F1, sensitivity/specificity where applicable | unknown/multilabel supervision, absent class support |
| OBJECT_DETECTION | mAP, lesion/object recall, FROC if applicable | incomplete coverage blocks normal detection training |
| INSTANCE_SEGMENTATION | mask AP, instance precision/recall, count error | distinct same-class instances and overlap |
| SEMANTIC_SEGMENTATION | Dice/mIoU, surface Dice/HD95 with verified calibration, clDice if appropriate | ignore/unknown, absent class, thin structures |
| ANOMALY_DETECTION | AUROC/AP, FPR/recall at VAL-selected threshold | NORMAL requires verified reviewed evidence, no anomaly in normal TRAIN |
| ORIENTED_BOUNDING_BOX | rotated IoU/mAP | orientation/geometry symmetry and partial coverage |

No universal medical accuracy cutoff; each benchmark protocol defines metric, threshold, CI, sample size, modality, inclusion/exclusion, failure counting and reference before evaluation. Original autonomous COCO thresholds remain unchanged and quality FAIL separate from technical PASS; research only. Existing assisted 100-material pilot remains baseline gate, not scientific medical reference standard. LiteMedSAM ONNX FP32 sole research candidate; independent MAI.R1–R8 license/weights/export/CPU/quality/human gates, box-only initial scope, no activation here. Manual medical path not blocked solely by an unqualified optional AI model.

## 7. Source, storage and exchange (cross-cutting)

Reuse Storage R1.3 rather than create another migration. BLOB authoritative until authorized G3 candidate; G4 retirement separate approval; G5 post-retirement evidence. Existing metadata/revisions/legacy raw/canonical semantics preserved. Candidate explicit encoding discriminator + immutable manifest + role-specific references only after semantic closure and approved minimal schema delta; no DB version number fixed here, no fake empty BLOB. Bound per-role encoded/decoded/temp/cache/worker/package/backup budgets; preserve 50 MiB/60 MP raster, 256 MiB CAS object, separate video and LIVE bounds; native proof cap not production expansion. Respect disk admission guard (>=90% critical and estimated required space), no bypass. Measure actual decoder/Qt/AI/SQLite/CAS RSS separately with same fixture, p50/p95, cancellation latency, RTO; numerical budgets need baseline + owner approval. No automatic memory/disk scaling claim from storage proof.
Complete mandatory object set before metadata transaction; no partial published business material, preserve uncertain/orphan bytes for reconciliation, no distributed transaction. Validate hash/size/scope, exclusive publication, crash recovery, exact backup+restore SQLite and all protected CAS roles, old-client schema fence before mutation, concurrent workspace isolation, no destructive migration. Native prepared derivative must not duplicate inaccessible parent volume. Backup of admitted/deidentified scope only; retention governed existing policies.
Exchange: retain historical v2/v3.0/v3.1 byte behavior, existing two-file ZIP+summary. New native encoding/version/entry names/limits require consumer agreement; unknown version fails closed, no fallback to PNG, no implicit COCO integer ID as category_code; mlH915 code/title and version retained. Future SEG/native exchange independent decoder and source/plane/grid/instance checks. Java Data Factory foundation remains separately gated; no new endpoint/entity/table inferred; exact API/DTO compatibility and real HTTP authorization later. MOCK remains simulated, no LIVE/training admission.

## 8. Business acceptance scenarios (logical; reuse existing Work Registry/BSR, not new statuses)
| BSR reference | End-to-end route | Observable acceptance |
|---|---|---|
| MS.01 | Legacy PNG/JPEG/video import→annotate→review→export/reopen | exact historical bytes/contracts, no regression |
| MS.02 | Synthetic native plane→store→copy→reopen | dtype/shape/value/hash preserved; malformed/corrupt denied |
| MS.03 | Bounded TIFF→native plane→ROI→annotation | exact 8/16-bit values + selection + mask grid |
| MS.04 | DICOM single-frame→display/inspector→calibrated measurement | stored/quantitative/display separate; unknown calibration pixel only |
| MS.05 | Native mask→binary SEG→independent reader | exact source/frame/grid and instance mapping |
| MS.06 | Unverified source/privacy or authority mismatch | no normal publication/cache/outbox; safe reason, no PHI |
| MS.07 | Team Lead assigns→annotator→reviewer returns→correct→approve | independent review, stable workId, new revision/receipt, old frozen bytes |
| MS.08 | Approved patient/specimen cohort→recipe→TRAIN-only SARA→delivery | verified zero group/source leakage; independent tensor/target loader |
| MS.09 | Cancel/crash/storage full→recover→backup→restore | no partial business state, original/annotation intact, no guard bypass |
| MS.10 | Bounded OME/frame selection→native review/export | explicit C/Z/T/page/frame, no heavy/3D path (P1) |
| MS.11 | Frozen domain cohort manual vs assisted | independent quality/time/reference evidence, no autonomous or clinical claim |

MS.* are traceability aliases, not new registry entities or replacement for ST BSR28 / AT.01–50 / ML.R01–15.

## 9. Acceptance traceability matrix

All requirements above P0 for the admitted initial medical scope except P1 bounded multiframe/OME, scientific distribution/scale/external test where marked in v1.1, and optional AI research; no gate waived. AT references retain historical numbering. Enumerate actual cases within each declared codec/modality/profile matrix before implementation.

| Existing AT | Acceptance disposition / mapping |
|---|---|
| 01 | RETAIN legacy exact replay NP.10 / MS.01 |
| 02–03 | P0 TIFF exact decoded pixel equality NP.01–04 |
| 04 | P0 only admitted bounded TIFF multipage/explicit selection; unadmitted heavy deferred |
| 05–06 | P0 DICOM single-frame declared SOP/syntax exact decode; unadmitted combinations reject |
| 07 | P1 bounded multiframe isolation/cache invalidation; native 3D deferred |
| 08 | P0 immutable Window/Level SG.07 |
| 09–11 | P0 SEG mask/source/frame/independent consumer SG.05/08 |
| 12 | RETAIN mlH915 exact mapping/version |
| 13 | P1 bounded OME explicit selection NP.06 |
| 14 | DEFERRED native SVS; external prepared derivative separate admission |
| 15–16 | P0 coordinate/measurement oracle and uncalibrated fallback SG.01–04 |
| 17 | P0 privacy adversarial MP.01–04 |
| 18–19 | P0 qualified AI projection + Assisted Only, optional MAI separate |
| 20 | P0 independent review/authority MP.05 |
| 21 | P0 SARA exact ROI/size/approval/TRAIN NP.08 |
| 22–24 | P0 verified group/source leakage and recipe MP.06–08/SQ.07 |
| 25 | P0 independent consumer and legacy byte parity NP.09/10/SQ.08 |
| 26–28 | P0 cancellation/crash/corrupt/bounds and recovery |
| 29 | P0 migration/version fence if changed; otherwise historical replay/backup |
| 30–32 | P0 actual Qt macOS/Windows/Linux |
| 33 | P0 packaged Desktop smoke 3/3 |
| 34 | P0 six-profile and historical regression |
| 35 | P0 fresh exact-SHA required CI; no missing/cancelled/waived as PASS |
| 36 | P0 native physical UAT and retained release/pilot gates |
| 37–40 | DEFERRED native NIfTI/NRRD and detached payload; not PASS |
| 41–42 | native volumetric portions DEFERRED; admitted 2D grid/identity/group/reopen remains mandatory SG.05/MP.06 |
| 43 | P0 admitted scalar 2D quantitative/geometry/training loader NP/SG/SQ; unadmitted dtype deferred |
| 44 | P0 SEG distinct instance/overlap SG.08 |
| 45 | P0 task coverage/authority SQ.01–03 |
| 46 | P0 metric/reference/human-assisted SQ.03–05 |
| 47 | P0 modality QC and TRAIN-only fit SQ.06–08 |
| 48 | P1 distribution/external limits/card; group integrity P0 |
| 49 | P1 bounded OME channel semantics; native SVS scale deferred |
| 50 | admitted bounded cross-format E2E+consumer and reject unsupported heavy inputs; native volumetric/large-slide deferred |

ML.R01–03 → NP.01–07/SG.01–08; ML.R04–05 → SQ.01–03/MP.05; ML.R06 → NP.09/SQ.08; ML.R07 → MP.06–08/SQ.07; ML.R08–09 → SQ.03–05; ML.R10 → SQ.06; ML.R11–15 → SQ.09–10 + explicit OME/scale/limitations where admitted. All scientific obligations preserved; missing domain evidence remains OPEN. PQ.01–08 from Product Direction v1.3 are final gate categories, not eight executed tests.

## 10. Ordered implementation roadmap (existing MED/TR/MR identifiers)

| Gate | Deliverable / dependency | Admission |
|---|---|---|
| MR.R1 / MED.R1 / TR.R0 | current exact-SHA baseline, native packages/physical UAT/human pilot and applicable release rules; recover cancelled/blocked checks | OPEN |
| MR.R2–R4 | native CAS matrix / negatives / byte parity, synthetic scope only | baseline PASS at 3b31d54; refresh when relevant |
| MR.R5 | exact manifest grammar, canonical serialization, golden vectors, semantic negatives, independent Java/Python oracle | candidate; approval OPEN |
| MR.R6 | full ST.R1 semantic consumer/role closure, per-consumer disposition and historical byte contract | OPEN |
| MR.R7 | spatial + quantitative exact logical contract, independent mathematical oracles and tolerances | candidate; approval OPEN |
| MR.R8 | privacy admission + group authority + threat/dataflow, deid and independent scientific protocols | candidate; approval OPEN |
| MR.R9 | shared Storage R1.3 approval/recovery/migration plan and resource thresholds; no cutover | OPEN |
| MR.R10 / MED.R2 / IA.06–07 | independent architecture review, owner accepts detailed minimal design, resolves active/deferred test cases, schema/API/dependency deltas separately | OPEN |
| TR.R1–R4 | legacy adapter then native pixel/manifest/storage candidate, isolated tests | LOCKED until preceding admission |
| TR.R5–R7 | native ROI/SARA, versioned exchange and independent consumer, transition seal | LOCKED |
| MED.R3 | bounded scientific TIFF 8/16-bit | LOCKED until TR.R7 |
| MED.R4–R6 | DICOM single-frame, display/calibration, SEG | LOCKED; privacy boundary before any import |
| MED.R7–R9 | privacy qualification, frozen reference, group dataset/SARA scientific evidence | LOCKED |
| MED.R10 | bounded OME and multiframe P1 separately qualified | LOCKED |
| MED.R11/R11A/R11B | heavy-source research | DEFERRED |
| MED.R12 | final professional medical/scientific 2D admission | LOCKED |

MR.R5–R8 design can proceed while CI/physical baseline is open; implementation cannot bypass TR.R0/MED.R2. MR.R9 design approval is not G3/G4/G5 execution. Storage G0–G5 proceeds only via its gates, with one transition plan; dependent native persistence/production paths remain blocked until applicable storage recovery/schema gates pass. MAI research separately approved; no optional model activation as prerequisite to manual 2D.

## 11. Definition of Done and evidence

For each increment: exact main SHA and clean tree, environment OS/FS/hardware/versions, pinned dependency/model/fixture hashes, command, case IDs and actual PASS/FAIL/SKIP/BLOCKED, raw JUnit/JSON/CI artifacts, measured resource results and approved limits, independent oracle/reference/reviewer/consumer, exclusion register, known defects and owner decision. Record native Qt, frozen package, clean-machine and physical UAT separately; offscreen automation not physical UAT. No PASS based on presence of code or cancelled/skipped/queued runs. No cross-SHA inheritance; doc-only change may explain historical relevance but not produce current evidence. Stop on scope/identity/authority/privacy/compatibility mismatch or unresolved in-scope P0/P1 defects. Keep mandatory release/pilot (including existing seven-day rule) and human-assisted 100-material gate separate.
MED.R12 requires PQ.01–08 actual accepted for declared active scope, independent scientific reference and qualified reviewer/consumer, full negative cases, backup/recovery/resource gates, reproducible dataset card, exact SHA, native UAT and explicit owner acceptance. Clinical/LIVE/training authorization separate; Research Use Only remains. Any unadmitted P1 scope explicitly recorded, not counted PASS.

## 12. Decisions for owner approval before implementation

1. Approve four-pillar scope, P0/P1/DEFERRED and single IMAGE_2D core; no new service/registry/profile.
2. Approve restricted scalar NPY candidate plus explicit native manifest grammar, dtype/codec admission matrix and quantitative/spatial representation; numerical limits/tolerances after independent oracle and measured baseline.
3. Approve minimal legacy-consumer transition, actual storage role map, schema/version fence and shared G0–G5 plan; no unapproved table/column/DTO/public version.
4. Approve deidentified/synthetic-only admission, authority/group semantics and reviewer qualification; privacy threat model, usage/licensing/retention rules before real data.
5. Approve scientific protocol per task/modality, reference cohort, thresholds, sample size, metrics and human-assisted plan before held-out results.
6. Independent reviewer records ACCEPTED/CHANGES_REQUIRED for MR.R5–R10; owner explicitly admits TR.R1 only after MR.R1 and all required architecture gates. This TZ is a candidate, not that decision.

**Final status: FOUR-PILLAR REQUIREMENTS DEFINED — DESIGN REVIEW OPEN — TR.R1 LOCKED — MEDICAL RUNTIME HOLD.**
