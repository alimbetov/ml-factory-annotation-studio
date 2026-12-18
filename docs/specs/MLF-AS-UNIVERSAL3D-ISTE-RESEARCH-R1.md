# ML Factory — Universal3D Geometry Kernel & ISTE 3D — Research Charter v1.0

| Attribute | Value |
|---|---|
| Date | 18.12.2026 |
| Direction | Owner-authorized separate research branch |
| Status | DESIGN CANDIDATE / IMPLEMENTATION HOLD |
| Branch | `research/universal3d-iste` |
| Base | `451db463e15dad760289c473cacd1f63229a4551` (main at branch creation) |
| Runtime admission | NONE |

## 1. Purpose and governance

Investigate a self-contained ML Factory Universal3D geometry and semantic territory engine for medical imaging, microscopy, scientific and industrial datasets. Own the geometry, semantics, storage/revision contracts and annotation lifecycle; reuse qualified low-level numerical/rendering libraries where justified. A replaceable renderer is not the annotation authority.

Owner authorized isolating this direction in a separate branch on 18.12.2026. This is a documentation-only research exception, not an amendment of AGENTS.md, main/release governance, Feature Freeze, Universal2D scope or an authorization to begin implementation. No changes to current code, dependencies, CI, schemas, medical specifications, or active qualification. No merge, force push or release admission. Any executable lab, dependency admission or later product integration requires separate owner approval and reconciliation with accepted main.

Pinned reference inputs (historical, no transferred PASS):

- [Current Universal2D main baseline](https://github.com/alimbetov/ml-factory-annotation-studio/tree/451db463e15dad760289c473cacd1f63229a4551).
- [Geometry/ISTE feature candidate](https://github.com/alimbetov/ml-factory-annotation-studio/tree/135ae6bd7c14110bcaf62d454c5094519f35dad7) — qualification in progress at charter creation; not a production baseline.
- [Medical/Scientific direction v1.4](https://github.com/alimbetov/ml-factory-annotation-studio/blob/50faf86b2ee02569cb85a2308cdb0fbe3a95dd41/docs/specs/MLF-AS-UNIVERSAL2D-MEDICAL-KEYPOINTS-TZ-R1.md) — its external Slicer strategy remains unchanged; any superseding decision requires explicit reconciliation.
- [mlH915](mlH915.md) — retain scoped identity, taxonomy/version, COCO compatibility for existing 2D consumers; no profile activation or reinterpretation.

## 2. Research hypothesis and boundaries

Reuse the *principles* of Universal2D, ISTE interval algebra and shared business foundation; audit actual reusable APIs after current qualification. Do not assume 2D code, performance or acceptance evidence transfers to 3D. Own Universal3D and ISTE 3D semantics independently of renderer implementation. Slicer is a candidate external independent comparator, not a required end-user runtime for this proposed direction. VTK/PyVista/PyVistaQt, Qt/OpenGL, NumPy/SciPy and SimpleITK are candidates, not approved dependencies. No requirement to implement a GPU driver, recreate Slicer or introduce another business application. Acoustic time-frequency-energy surfaces are 2.5D derived scalar fields; audio is a separate future investigation, not medical voxel geometry.

| Layer | Candidate responsibility |
|---|---|
| Native Volume | Immutable source identity, calibrated grid, dtype, validity, origin, spacing, direction, source frame references |
| Universal3D Geometry | Voxel-set algebra, spatial ROI, point, brush/eraser, connectivity, canonical mask |
| ISTE 3D | Protect/Transfer, explicit overlap and nesting policies, atomic multi-object mutations |
| Derived representations | Orthogonal slices, surface meshes, measurements, 3D display; never silently replace voxel truth |
| Revision & Evidence | Exact geometry/intent/semantic evidence, undo/redo, immutable revision and recovery |
| Volume Storage | Bounded chunked storage, exact hashes, copy-on-write and sparse representation candidates |
| Rendering | Replaceable backend, camera/picking, MPR, volume and surface visualization |
| Exchange & ML | Explicit versioned adapters; no new COCO or DICOM SEG claims until independently qualified |

## 3. Mathematical research contract

Start with synthetic regular orthogonal grids (including anisotropic spacing and rotated orthonormal direction). Define array order explicitly (candidate z,y,x), voxel-center and edge conventions, world/index transforms and exact grid identity; a physical point is origin + direction × diag(spacing) × continuous center-index. Verify inverse and boundary policy. Reject unsupported irregular/sheared grids, missing calibration, mismatched sources and silent resampling. Physical volume for this orthogonal regular grid is voxel count × product of spacings; surface area depends on explicitly versioned reconstruction and measurement method.

Canonical candidate is a binary voxel set per instance on an immutable grid; derived mesh is not the canonical segmentation. Compare row/slice RLE, packed bitset and chunk-sparse representations against an independent dense small-grid oracle. Explicit bounds, traversal order, connectivity (6/18/26 as appropriate), overflow, padding and canonical serialization; compare actual byte/RSS/time measurements. No lossy compression of canonical masks.

For proposed edit E on A and B, Protect excludes prohibited voxels; Transfer removes admitted voxels from affected exclusive peers and adds them to target in one transaction. EXCLUSIVE is scoped, not global; OVERLAP_ALLOWED and NESTED_ALLOWED retain independent masks. PROTECTED and IGNORE are separate constraints/coverage. Unknown authority denies destructive operations. Exact unchanged voxels outside mutation support, denied operation leaves all state unchanged, preserve union for pure transfer, no implicit filling or subtraction. Test cavity, disconnected components, touching corners/edges/faces and cross-chunk seams. Shared Surface first means exact adjacency of labeled voxels; interactive surface editing and Magnetic Surface require separate mathematical qualification. No automatic AI segmentation.

## 4. Proposed lab inventory — not an approved implementation roadmap

| ID | Question / candidate evidence |
|---|---|
| LAB.01 | Native Volume Coordinate Contract: synthetic calibrated grids, rotated axes, anisotropy, boundary and inverse oracle |
| LAB.02 | Synthetic Voxel Geometry: cuboid/sphere/ellipsoid and masks with holes, disjoint components and overlap; dense oracle |
| LAB.03 | RLE3D / Bitset Algebra: exact union, intersection, difference, serialization, chunk boundaries and malformed-input rejection |
| LAB.04 | Protect / Transfer Volume: scoped exclusive groups, unchanged outside support, atomic rejection and union conservation |
| LAB.05 | Shared Surface / Nested Volume: discrete adjacency, connectivity, overlapping/nested volumes, protected cavities |
| LAB.06 | 3D Brush / Eraser: physical radius on anisotropic grid, clipping, slice/volume consistency |
| LAB.07 | Atomic Undo / Redo: multi-object deltas, exact hashes, cancellation, reopen/recovery candidate and bounded history |
| LAB.08 | Surface Reconstruction: compare candidate marching cubes/flying edges, topology/measurement limits, preserve canonical voxel mask |
| LAB.09 | Synchronized 2D / 3D Views: deterministic slice crosshair, coordinate picking, view transforms, replaceable rendering proof |
| LAB.10 | Resource Benchmark: 128³, 256³, 512³ synthetic volumes; dense/sparse scenes, object count, edit density, memory, latency, storage and recovery observations |

All LAB entries are OPEN / candidate only. Start with independent mathematical oracles on small grids, then resource probes; no GUI before foundational correctness if not needed. Exact-SHA evidence, reproducible commands, fixtures/seeds, environment, units, raw timings and known limitations. Compare correctness bit-exact for voxel-set operations and separately define tolerances for floating coordinates/derived meshes. No copied 2D PASS, no invented acceptance thresholds, no benchmark solely on tiny happy paths, no waived product gates.

## 5. Resource and portability investigation

A 512³ volume contains 134,217,728 voxels; uint16 source = 256 MiB; one dense uint8 mask = 128 MiB or one ideal packed binary mask = 16 MiB before metadata. 200 dense masks would consume 25 GiB alone. Study independent per-instance sparse/chunked masks, dirty-chunk invalidation, bounded cache and history, streaming CAS; choose the simplest measured adequate representation. No new storage format, CAS limit or schema approved. Include process RSS, peak temporary allocations, GPU resource estimates/measurements, serialization, cold/warm reads, edit and render p50/p95; distinguish host RAM from GPU memory and real hardware from CI offscreen. Existing 2D resource budgets are unchanged and not automatically valid 3D budgets. Future evidence must address macOS/Windows/Ubuntu and packaged application compatibility.

## 6. Product admission and non-goals

First potential product scenario after lab review: admit a bounded native volume, visualize synchronized slices, edit one or two voxel masks under explicit semantics, commit/reopen exactly, and verify an independently decoded exchange artifact when the relevant medical contract is approved. This is a hypothesis, not an authorized delivery increment.

Deferred: native medical volumes, volumetric DICOM SEG, NIfTI/NRRD, registration, clinical data, broad 3D geometry portfolio, spatial ML profiles, 3D AI models, audio runtime, own GPU renderer and any dependency/binary distribution. Research uses synthetic fixtures initially; future medical data requires approved privacy and domain validation. No clinical certification or diagnostic claims.

## 7. Owner decision boundary

Agreed: isolate Universal3D/ISTE 3D direction in its own branch for later study. Proposed (not yet approved): voxel authority design, candidate libraries, numerical/storage policies, lab inventory, first product scenario and Slicer-as-comparator role. Implementation, dependencies, acceptance criteria, integration, and prioritization relative to medical/Keypoints remain HOLD/OPEN. Reconcile v1.4 medical strategy only after explicit decision. Current Universal2D qualification takes precedence.

