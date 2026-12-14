# Архитектура и контракты Desktop v1.0

## Границы

Desktop реализован в Python/PySide6; локальная SQLite хранит рабочие данные и ревизии. MOCK authority — локальная демонстрационная реализация каталога, классификатора, lease, receipt, reviewer и dataset registry. Реальные Spring Boot, PostgreSQL, RustFS, OIDC и Training Job API — целевая архитектура LIVE, не подтвержденная эксплуатация. Не считать демонстрационные роли security boundary реального сервера.

```mermaid
flowchart TD
    L[Local photo/video] --> I[Intake]
    M[MOCK catalog] --> I
    I --> S[Immutable source / video frame]
    S --> P[Strict PREPARE ROI]
    P --> A[Polygon / MASK / AI draft]
    A --> Q[QC and local approval]
    Q --> R[SARA from original]
    R --> V[Coverage and edit review]
    Q --> O[MOCK base submission]
    V --> D[MOCK derived submission]
    O --> D
    O --> H[Reviewer]
    D --> H
    H --> G[Versioned MOCK Dataset Registry]
    G --> E[Physical COCO ZIP]
    E --> T[Independent audit / CPU training smoke]
```

## Модули

| Компонент | Ответственность |
|---|---|
| desktop/client_shell.py | MOCK-сессии, каталог, рабочая область, обмен, роли |
| desktop/app.py | Canvas, polygon/MASK, AI proposals, SARA review |
| desktop/preparation_dialog.py, rotation_preview_dialog.py | Строгая подготовка и preview |
| backend/studio/service.py | Транзакционный Studio / DesktopStudio |
| backend/studio/db.py | SQLite, ревизии, схема |
| backend/studio/standardization.py | Строгая ROI из оригинала |
| backend/studio/sara.py | Source-aware преобразования и проверки |
| backend/studio/augmentation_dedup.py | Семейство, исходная и текущая геометрия, пиксельная дедупликация |
| backend/studio/sara_review.py, augmentation_replay.py | Coverage, причина существенной правки, replay |
| backend/studio/mock_catalog.py, mock_intake.py | MOCK источники, задачи и получение |
| backend/studio/mock_outbox.py, mock_review.py | Staging, receipt, проверка, решение |
| backend/studio/mock_dataset.py, mock_dataset_export.py | Freeze snapshot, splits, COCO |
| backend/studio/typed_attributes.py | Семантика типизированных атрибутов |
| backend/studio/workspace_restore.py, restore_provenance.py | Проверка резервной копии и evidence |
| desktop/rest_transport.py, live_api.py, exchange_outbox.py | Частично реализованный LIVE foundation, не LIVE admission |

## Данные и инварианты

Source ID/version/hash, canonical image ID/hash/size, group ID, parent ID/revision, taxonomy/version, annotation revision, recipe, coverage decision, editReview. Источник остается неизменным. Координаты COCO относятся к canonical image; RLE и polygon должны соответствовать фактическим маскам. Все новые SARA-выходы извлекаются из исходного материала с фиксированной размерностью, а не из уже повернутого изображения. Геометрические и фотометрические параметры ограничиваются политикой проекта; legacy операции не являются отдельными функциями релиза.

DRAFT → APPROVED (локально) → staged immutable package → MOCK receipt → отдельный MOCK Reviewer → snapshot. Эти статусы принадлежат разным сущностям и не являются единым enum. Новый черновик не изменяет старую подтверждённую ревизию. Повторное отправление точной операции не должно создавать второй receipt. Base receipt является обязательной зависимостью SARA submission; SARA только TRAIN. Восстановление сверяет обязательное edit evidence, в том числе его отсутствие. Историческая правка без обязательного evidence не получает выдуманное подтверждение.

## Обмен

Локальный экспорт и MOCK semantic package отличаются областью и полномочиями. Проектная ревизия экспортируется через semantic contract; physical dataset — отдельный snapshot с manifest, checksums, COCO, taxonomy и provenance. Конкретные поля и версии определены [package contract](../contracts/package-semantic-contract-v2.md), [SARA admission proposal](../contracts/live-sara-admission-proposal.md), исходным кодом mock_submission/sara_exchange/mock_dataset_export и тестами. Не расширять схемы задним числом.

LIVE — [отдельный нормативный проект v1.6](../contracts/live-exchange-contract-v1.6.md). Требуются реальный server URL, OpenAPI, OIDC public client/redirect, авторитетные taxonomy/task/source, временный доступ к RustFS, независимое серверное утверждение. Не активировать SARA LIVE через существующий draft exchange. MOCK не присваивает права LIVE.
