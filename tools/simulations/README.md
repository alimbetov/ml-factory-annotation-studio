# Reference-симуляция процесса

Скрипт создаёт синтетические изображения, видео, JSON и временную SQLite-базу. Это не приложение и не приёмочные E2E-тесты. В каталоги пользователя ничего не записывается; временные данные удаляются после завершения.

Требуются Python 3.10+, Pillow, `jsonschema`, доступные в PATH `ffmpeg` и `ffprobe`, а также encoder `libx264`. Для воспроизведения проверенной Python-конфигурации:

```sh
python3 -m pip install -r tools/simulations/requirements.txt
python3 -W ignore::DeprecationWarning tools/simulations/run_process_simulation.py
python3 -m unittest discover -s tests/simulations -v
python3 -m unittest discover -s tests/contracts -v
```

Проверявшийся системный FFmpeg был собран с GPL-компонентами. Это не рекомендация и не подтверждение лицензии для дистрибутива Studio. Качество полигонов здесь проверяется лишь на синтетических примерах, а не в GUI или настоящем COCO-потребителе.
