# ML Dataset & SARA — руководство ML Engineer

## 1. Контракт материала

Оригинал сохраняется; PREPARE извлекает ROI 1:1 фиксированного размера, без растяжения/letterbox/photometry в строгой подготовке. SARA использует тот же исходный материал и целевую размерность. Запрещено потерять обязательный унаследованный объект или подменить его ID/категорию. Дополнительные области могут содержать новые объекты: требуется просмотр всего кадра, ручное добавление и подтверждение. INHERIT только для явно разрешённых инвариантных INSTANCE-атрибутов; остальные требуют повторной проверки. Геометрическое изменение не означает автоматической истинности маски. Существенная правка фиксируется как editReview конкретной ревизии.

## 2. Dataset

Подтвердите базовый receipt, производные receipt и их независимое MOCK review. Определяйте TRAIN/VAL/TEST по независимым группам источников; SARA только TRAIN. Не делите кадры одного видео или разные фото одного реального растения по выборкам. Хэш файла не доказывает, что это разные наблюдения. Реальные subject/session/observation ID и права требуется предоставить и проверить отдельно. Снимок должен быть неизменяемым. В MOCK trainingEligible=false.

Проверка архива:
```bash
python -m scripts.audit_dataset_leakage dataset.zip leakage.json --threshold 5
python -m scripts.qualify_model_input dataset.zip resize-qc.json --observations observations.json --width 640 --height 640 --minimum-side 8
```
640 и 8 — иллюстративные параметры, не универсальный SLA. Проверка resize — reference stretch/nearest, а не полный preprocessing конкретной сети. Не игнорируйте REVIEW_REQUIRED (например, perceptual candidates). Фактический адаптер должен проверить свои операции resize/padding и сохранность малых объектов. Наблюдения привязываются к archive SHA и dataset manifest SHA; declared consistency не доказывает истинность идентичности.

## 3. Воспроизводимый инженерный smoke

В отдельном окружении Python 3.12:
```bash
python -m pip install -r backend/requirements-opencv.txt
python -m pip install torch==2.6.0 torchvision==0.21.0 --index-url https://download.pytorch.org/whl/cpu
python -m scripts.qualify_external_training reviewed-training-evidence --reviewed-fixture
python -m scripts.qualify_sara_training sara-training-evidence
```
Используйте новые output directories. Smoke создаёт синтетические fixtures через приложение, физический COCO export и запускает Mask R-CNN ResNet-50 FPN. Парный эксперимент проверяет одинаковую инициализацию, два optimizer steps, конечные loss/gradients, изменение веса, TRAIN-only оптимизацию и одинаковую VAL; TEST не используется. Это не полноценный тренинг реального датасета. [Фактический exact-code-SHA run](https://github.com/alimbetov/ml-factory-annotation-studio/actions/runs/49265497039). Не переносить PASS на новый SHA без проверки.

## 4. AI качество и реальная квалификация — отдельно от Desktop

SAM 2.1 Tiny/Small и EfficientSAM FP32/INT8: [исторический benchmark V3](../reviews/ml-public-reference-v3-actual-results.md). 184/200 завершённых случаев, 0/4 по предложенным критериям качества; не выдавать за автоматическое утверждение масок. Tiny — кандидат для AI-assisted ручной работы, не диагностическая модель. MobileSAM исключён из пользовательского выбора модели; исторический адаптер сохранён для воспроизводимости. ONNX-first — целевой коммерческий профиль; существующие Tiny/Small PyTorch остаются в legacy/reference окружении, не расширяются. Перед распространением любых моделей проверить условия лицензии.

Независимый GOLDEN_REAL_PHOTO_1 — 50 реальных положительных эталонных случаев, пять групп по десять, отдельные автор/reviewer, зафиксированные изображения и маски, отрицательные случаи отдельным протоколом. [Runbook](../runbooks/ai-reference-qualification.md).
```bash
python -m scripts.audit_annotation_agreement GOLDEN PAIRED agreement.json
python -m scripts.qualify_ai_suite GOLDEN WEIGHTS AI_EVIDENCE --threads 4
```
Paired audit измеряет одну бинарную цель; не доказывает независимость авторов, полноту instance matching или согласованность диагнозов. Реальные маски, права, идентичность и независимое решение предметных экспертов остаются внешними входами. Научная SARA ablation — сравнение baseline vs SARA с фиксированными группами, бюджетом, несколькими seeds, метриками по классу/размеру и нетронутым TEST. Не является блокером ограниченного Desktop v1.0.
