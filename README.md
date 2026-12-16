# ML Factory Annotation Studio

Настольная система подготовки данных Computer Vision: оригиналы фото/видео → стандартизированная ROI → ручная или AI-assisted разметка → Source-Aware ROI Augmentation (SARA) → QC → COCO, metadata и provenance.

**Desktop v1.0 candidate — LOCAL/MOCK pilot; LIVE и научная квалификация отдельно.** Основной интерфейс — Client Shell, Python 3.12 / PySide6 / SQLite. Интернет нужен для первоначальной установки зависимостей и выбранных моделей, но не для локального аннотирования. Текущий пользовательский режим — MOCK; отдельный LOCAL mode в shell не реализован. Локальные файлы можно импортировать внутри MOCK без LIVE сервера.

## Быстрый старт

Сборки Windows, macOS и Ubuntu 24.04: [Actions — Native Desktop Bundles](https://github.com/alimbetov/ml-factory-annotation-studio/actions/workflows/competitive-pro-release.yml).
Выберите run с нужным SHA и скачайте соответствующий native-bundle. Это неподписанный portable ZIP / TAR.GZ, не MSI/DMG/DEB. Проверьте SHA256SUMS; модели и FFmpeg устанавливаются отдельно. Не обходите защиту ОС.

Запуск из исходников (macOS/Linux, Python 3.12):
```bash
python3.12 scripts/desktop_pilot.py --setup --onnx --efficient
python3.12 scripts/desktop_pilot.py --launch --onnx --client-workspace ~/MLF_ONNX_Pilot
```

Windows PowerShell:
```powershell
py -3.12 scripts/desktop_pilot.py --setup --onnx --efficient
py -3.12 scripts/desktop_pilot.py --launch --onnx --client-workspace "$HOME/MLF_ONNX_Pilot"
```

Для ручной разметки можно опустить --efficient. SAM ONNX pack provision выполняется явно; не подменяйте контрольные суммы. Вход MOCK демонстрационный; не вводите реальные серверные пароли.

## Что входит в v1.0

- Локальные фото и видео, MOCK-каталог; четыре источника материала LOCAL_IMAGE, LOCAL_VIDEO, SERVER_IMAGE, SERVER_VIDEO (SERVER в MOCK — симулированный authority).
- Strict ROI: извлечение из оригинала без масштабирования, padding и фотометрической обработки; фиксированная размерность.
- Полигон, bbox как полигон, точные MASK/RLE, кисть/ластик, ручное утверждение; опциональные локальные AI-модели.
- Единственный пользовательский механизм аугментации SARA; проверка сохранности объектов, фиксированных размеров и исходного происхождения, подтверждение новых областей и существенных коррекций. Legacy-примитивы в историческом диагностическом коде не являются заявленными функциями релиза.
- Версии классификатора, атрибуты, QC, MOCK submission / Reviewer / Dataset Registry, COCO и резервное копирование.
- Фактический CPU Mask R-CNN smoke на синтетическом MOCK-экспорте; не доказательство точности модели, клинической диагностики или эффективности SARA.

## Документация

| Раздел | Документ |
|---|---|
| Обзор и карта | [docs/v1/README.md](docs/v1/README.md) |
| Установка и эксплуатация | [docs/v1/user-guide.md](docs/v1/user-guide.md) |
| Архитектура и контракты | [docs/v1/architecture.md](docs/v1/architecture.md) |
| Подготовка ML-датасетов | [docs/v1/ml-data-guide.md](docs/v1/ml-data-guide.md) |
| Разработка и диагностика | [docs/v1/developer-guide.md](docs/v1/developer-guide.md) |
| Приёмка и релиз | [docs/v1/release-acceptance.md](docs/v1/release-acceptance.md) |
| ТЗ v1.6 | [Нормативное ТЗ](docs/specs/annotation-studio-v1.6.md) |
| Справочник ТЗ / mlH915 | [Архитектурные решения](docs/specs/README.md) · [mlH915](docs/specs/mlH915.md) |
| Исторические разработки | [README.history.md](README.history.md) |

Документация v1 описывает текущее ограниченное поведение, а не заменяет ТЗ. Исторические описания legacy-режима и непроверенные планы не являются обещанием готовности. Статус CI относится только к фактическому проверенному SHA.

**Feature Freeze ACTIVE.** Release v1.0 требует GREEN обязательных CI, нативных пакетов, физической приёмки и семидневного пилота без P0/P1. Нет автоматического допуска в LIVE или промышленное обучение.


**Утверждённое направление развития (не статус текущего релиза):** профессионально квалифицированная платформа Universal2D для медицинского (Research Use Only), научного и промышленного Computer Vision. Единое ядро IMAGE_2D, шесть ML-профилей, Assisted Only, SARA; тяжёлые форматы отложены, 3D — отдельное исследование HOLD. [Final Product Direction v1.3](docs/specs/annotation-studio-universal2d-product-direction-v1.3.md). Новые возможности не активированы; Feature Freeze и текущие критерии приёмки сохранены.

**Next priority: ML Data Factory (Java / Vaadin / PostgreSQL).** Annotation Studio functional freeze; [assisted pilot and exact-SHA evidence](docs/reviews/assisted-final-admission.md). No autonomous quality waiver, no production admission.
