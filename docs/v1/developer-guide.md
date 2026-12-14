# Разработка, тесты и эксплуатационная диагностика

## Окружение

Python 3.12, PySide6, SQLite, Pillow, NumPy, pycocotools, OpenCV; отдельные ONNX и Torch профили. Закреплённые зависимости в backend/requirements*.txt. FFmpeg/FFprobe внешние. Не смешивать Torch в frozen ONNX-only build. Не загружать веса автоматически в inference. Настройки локального запуска в scripts/desktop_pilot.py.

```bash
python -m pip install -r backend/requirements-dev.txt -r backend/requirements-opencv.txt
QT_QPA_PLATFORM=offscreen python -m pytest -q -rs tests/contracts tests/simulations tests/desktop
```
Windows PowerShell: $env:QT_QPA_PLATFORM = "offscreen"; затем python -m pytest. Для обязательного видео E2E поставьте FFmpeg/FFprobe и задайте MLF_REQUIRE_FFMPEG=1, как в Desktop workflow. Пропуск mandatory теста не считать PASS.

## Целевые регрессии
```bash
python -m pytest -q tests/desktop/test_sara_review_integrity.py tests/desktop/test_augmentation_dedup.py tests/desktop/test_material_preparation_final.py tests/desktop/test_sara_four_origins.py tests/desktop/test_sara_qt_seal.py
```
Тесты проверяют сохранность RLE, дедуп, restore, provenance, strict prep, semantic exchange и четыре origin flows. Qt offscreen не заменяет физический UAT. Сохраняйте exact SHA, тестовые логи и причину ошибок. Не убирайте assertion для получения GREEN.

## Нативная упаковка
```bash
python -m pip install -r backend/requirements-onnx.txt opencv-python-headless==4.11.0.86 pyinstaller==6.12.0
python -m scripts.build_desktop_bundle bundle-evidence --onnx
```
На каждой целевой ОС в чистой venv без Torch. Скрипт строит portable package, проверяет frozen window и extracted startup, фиксирует checksum. Не включает веса/FFmpeg; не signed installer и не native actual-inference qualification. Последняя требует отдельного input с approved packs и exact SHA, см. [local pilot final](../runbooks/local-pilot-final.md).

## Работа с дефектами

Feature Freeze: только воспроизводимые P0/P1. P0 — потеря/подмена материала, нарушения целостности, блокировка основного маршрута; P1 — существенная ошибка согласованного контракта. P2/P3 и новые возможности — backlog. Минимальный regression test, исправление, свежий CI, повторная проверка. Не изменять согласованный scope, пороги AI или тестовые данные ради GREEN. Не делать force push; перед main integration проверить ancestry и exact SHA. Документационные коммиты не меняют runtime, но являются отдельной Git-ревизией; не выдавать evidence предка за evidence нового commit.

При сбое сохраняйте SHA, ОС/архитектуру, локальную конфигурацию, action, воспроизводимые steps, ожидаемый/фактический результат, обезличенные логи и хэши. Сохраните backup, не редактируйте рабочую SQLite вручную. [Storage retention](../runbooks/storage-retention.md), [restore](user-guide.md#4-сохранность-данных), [physical UAT](../runbooks/professional-workspace-uat.md). LIVE и исследовательские задачи отдельными пакетами.
