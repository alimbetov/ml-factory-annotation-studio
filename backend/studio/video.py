"""Bounded local video import. Source PTS are checked against FFmpeg showinfo.

This pilot supports the first video stream of MP4/MOV H.264 or AVI MJPEG.
FFmpeg is a local dependency, never a network service. Inputs and frame output
are staged in a private temporary directory; callers own the DB transaction.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from pathlib import Path

MAX_SOURCE_BYTES = 256 * 1024 * 1024
MAX_OUTPUT_BYTES = 512 * 1024 * 1024
MAX_PROBE_BYTES = 8 * 1024 * 1024
MAX_LOG_BYTES = 8 * 1024 * 1024
MAX_FRAMES_SCAN = 18_000
MAX_SELECTED_FRAMES = 300
MAX_DURATION_SECONDS = 600
MAX_VIDEO_PIXELS = 12_000_000
MAX_SECONDS_PER_PROCESS = 180
INT64_MIN, INT64_MAX = -(2**63), 2**63 - 1
CHUNK = 1024 * 1024


class VideoError(ValueError):
    pass


def _sample_aspect_ratio(stream):
    """Use the decoder's square-pixel default when ffprobe omits SAR metadata."""
    ratio = stream.get("sample_aspect_ratio")
    if ratio in (None, "", "N/A"):
        return "1:1"
    if ratio != "1:1":
        raise VideoError("Поддерживаются только видеокадры с квадратным пикселем (SAR 1:1)")
    return ratio


@dataclass(frozen=True)
class SelectedFrame:
    index: int
    pts: int
    relative_us: int


@dataclass(frozen=True)
class VideoPlan:
    source_sha256: str
    source_size: int
    container: str
    codec: str
    stream_index: int
    source_width: int
    source_height: int
    time_base_num: int
    time_base_den: int
    stream_start_pts: int
    display_rotation: int
    sample_aspect_ratio: str
    ffmpeg_version: str
    ffprobe_version: str
    interval_us: int
    frames: tuple[SelectedFrame, ...]
    output_files: tuple[Path, ...]


def int64(value, label):
    if isinstance(value, bool):
        raise VideoError(f"Некорректное значение {label}")
    try:
        result = int(value)
    except (ValueError, TypeError, OverflowError) as exc:
        raise VideoError(f"Отсутствует достоверная временная метка {label}") from exc
    if str(result) != str(value) or not INT64_MIN <= result <= INT64_MAX:
        raise VideoError(f"Временная метка {label} вне диапазона int64")
    return result


def choose_frames(frames, start_pts, numerator, denominator, interval_us, limit=MAX_SELECTED_FRAMES):
    """First frame at or after each exact rational time boundary, never duplicate."""
    if (not isinstance(interval_us, int) or isinstance(interval_us, bool) or interval_us < 1
            or not 1 <= numerator <= 2**31-1 or not 1 <= denominator <= 2**31-1):
        raise VideoError("Некорректный интервал или time base")
    start_pts = int64(start_pts, "start_pts")
    if not frames or len(frames) > MAX_FRAMES_SCAN:
        raise VideoError("Нет кадров либо превышен лимит кадров для анализа")
    chosen = []
    target = 0
    previous = None
    for index, frame in enumerate(frames):
        pts = int64(frame.get("pts"), "PTS")
        best = int64(frame.get("best_effort_timestamp"), "best_effort_timestamp")
        if pts != best or (previous is not None and pts < previous):
            raise VideoError("PTS ненадёжны или идут не по порядку; автоматическое извлечение остановлено")
        previous = pts
        relative = Fraction((pts - start_pts) * numerator * 1_000_000, denominator)
        if relative >= target:
            rounded = round(relative)  # Fraction implements round-half-even.
            if not INT64_MIN <= rounded <= INT64_MAX:
                raise VideoError("Вычисленное время кадра вне диапазона int64")
            chosen.append(SelectedFrame(index, pts, rounded))
            if len(chosen) > limit:
                raise VideoError(f"Выбрано более {limit} кадров; увеличьте интервал")
            # Jump past every boundary crossed by this source frame: no duplication.
            target = (relative.numerator // (relative.denominator * interval_us) + 1) * interval_us
    if not chosen:
        raise VideoError("Нет кадров с достоверным временем в выбранном диапазоне")
    return tuple(chosen)


def _check_size(path: Path, maximum: int, label: str):
    if path.exists() and path.stat().st_size > maximum:
        raise VideoError(f"Превышен допустимый размер {label}")


def _run(argv, directory: Path, *, checkpoint, progress, output_dir=None):
    """No shell, bounded log/output, timeout, cooperative cancellation."""
    stdout_path = directory / "process.out"
    stderr_path = directory / "process.err"
    started = time.monotonic()
    with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
        try:
            proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr,
                                    cwd=directory, close_fds=True)
        except OSError as exc:
            raise VideoError("Не удалось запустить FFmpeg/ffprobe. Проверьте установку.") from exc
        try:
            while proc.poll() is None:
                checkpoint()
                if time.monotonic() - started > MAX_SECONDS_PER_PROCESS:
                    raise VideoError("Превышено время обработки видео")
                _check_size(stdout_path, MAX_PROBE_BYTES, "результата ffprobe")
                _check_size(stderr_path, MAX_LOG_BYTES, "журнала FFmpeg")
                if output_dir is not None:
                    total = sum(entry.stat().st_size for entry in output_dir.iterdir() if entry.is_file())
                    if total > MAX_OUTPUT_BYTES:
                        raise VideoError("Извлечённые кадры превышают лимит рабочего места")
                time.sleep(0.1)
            checkpoint()
            if proc.returncode != 0:
                raise VideoError("FFmpeg не смог обработать видео. Формат или поток не поддерживается.")
        except BaseException:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=3)
            raise
    _check_size(stdout_path, MAX_PROBE_BYTES, "результата ffprobe")
    _check_size(stderr_path, MAX_LOG_BYTES, "журнала FFmpeg")
    if output_dir is not None and sum(p.stat().st_size for p in output_dir.iterdir() if p.is_file()) > MAX_OUTPUT_BYTES:
        raise VideoError("Извлечённые кадры превышают лимит рабочего места")
    return stdout_path.read_bytes(), stderr_path.read_text("utf-8", errors="replace")


def _json_output(argv, directory, *, checkpoint, progress):
    data, _ = _run(argv, directory, checkpoint=checkpoint, progress=progress)
    try:
        parsed = json.loads(data)
    except (ValueError, UnicodeDecodeError) as exc:
        raise VideoError("ffprobe вернул некорректные метаданные") from exc
    if not isinstance(parsed, dict):
        raise VideoError("ffprobe вернул некорректные метаданные")
    return parsed


def _version(binary, directory, *, checkpoint, progress):
    data, _ = _run([binary, "-version"], directory, checkpoint=checkpoint, progress=progress)
    try:
        first = data.decode("utf-8").splitlines()[0]
    except (UnicodeDecodeError, IndexError) as exc:
        raise VideoError("Не удалось определить версию FFmpeg") from exc
    return first[:128]


def stage_video(path: Path, directory: Path, *, checkpoint, progress):
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in {".mp4", ".mov", ".avi"}:
        raise VideoError("Поддерживаются MP4/MOV H.264 и AVI MJPEG")
    snapshot = directory / ("source" + suffix)
    sha = hashlib.sha256()
    size = 0
    progress("Копирование и проверка исходного видео…")
    try:
        with path.open("rb") as source, snapshot.open("xb") as target:
            while True:
                checkpoint()
                data = source.read(CHUNK)
                if not data:
                    break
                size += len(data)
                if size > MAX_SOURCE_BYTES:
                    raise VideoError("Видео превышает предел 256 МиБ для пилотной версии")
                sha.update(data)
                target.write(data)
            target.flush()
            os.fsync(target.fileno())
    except OSError as exc:
        raise VideoError("Не удалось прочитать или временно сохранить видео") from exc
    if not size:
        raise VideoError("Видео пустое")
    return snapshot, sha.hexdigest(), size


def extract_frames(snapshot: Path, source_sha: str, source_size: int, interval_us: int, *, checkpoint, progress):
    directory = snapshot.parent
    ffmpeg = shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        raise VideoError("Установите FFmpeg и ffprobe и добавьте их в PATH")
    ffmpeg_version = _version(ffmpeg, directory, checkpoint=checkpoint, progress=progress)
    ffprobe_version = _version(ffprobe, directory, checkpoint=checkpoint, progress=progress)
    # At least the same release is needed to interpret decoder presentation order.
    if ffmpeg_version.split()[:3][2:] != ffprobe_version.split()[:3][2:]:
        raise VideoError("Версии FFmpeg и ffprobe различаются")
    demuxer = "avi" if snapshot.suffix.lower() == ".avi" else "mov"
    input_options = ["-protocol_whitelist", "file,pipe", "-f", demuxer]
    if demuxer == "mov":
        input_options += ["-enable_drefs", "0"]
    progress("Анализ потока и временных меток…")
    common = [ffprobe, "-v", "error", "-threads", "2", *input_options, "-select_streams", "v:0"]
    info = _json_output([*common, "-show_entries",
        "stream=index,codec_name,width,height,time_base,start_pts,sample_aspect_ratio:stream_side_data=rotation:format=format_name,duration",
        "-of", "json", "-i", str(snapshot)], directory, checkpoint=checkpoint, progress=progress)
    streams = info.get("streams") or []
    if len(streams) != 1:
        raise VideoError("Не удалось прочитать первый видеопоток")
    stream = streams[0]
    codec = stream.get("codec_name")
    if (demuxer == "mov" and codec != "h264") or (demuxer == "avi" and codec != "mjpeg"):
        raise VideoError("Поддерживаются только MP4/MOV H.264 и AVI MJPEG")
    try:
        duration = Decimal(str(info["format"]["duration"]))
        width, height = int(stream["width"]), int(stream["height"])
        stream_index = int(stream["index"])
        numerator, denominator = (int(x) for x in stream["time_base"].split("/"))
    except (KeyError, ValueError, TypeError, InvalidOperation) as exc:
        raise VideoError("Недостаточно точных метаданных видеопотока") from exc
    if not duration.is_finite() or not 0 < duration <= MAX_DURATION_SECONDS:
        raise VideoError("В пилоте длительность видео ограничена 10 минутами")
    if width < 1 or height < 1 or width * height > MAX_VIDEO_PIXELS:
        raise VideoError("Размер кадра превышает предел 12 Мп")
    ratio = _sample_aspect_ratio(stream)
    start = int64(stream.get("start_pts"), "start_pts")
    rotations = [int(item["rotation"]) for item in (stream.get("side_data_list") or []) if "rotation" in item]
    if len(set(rotations)) > 1:
        raise VideoError("Неоднозначная ориентация видео")
    rotation = rotations[0] if rotations else 0
    if rotation % 90:
        raise VideoError("Произвольный угол поворота видео пока не поддерживается")
    probe = _json_output([*common, "-show_entries", "frame=pts,best_effort_timestamp", "-of", "json",
                          "-i", str(snapshot)], directory, checkpoint=checkpoint, progress=progress)
    chosen = choose_frames(probe.get("frames") or [], start, numerator, denominator, interval_us)
    progress(f"Извлечение выбранных кадров: {len(chosen)}…")
    output_dir = directory / "frames"
    output_dir.mkdir()
    select = "+".join(f"eq(n\\,{frame.index})" for frame in chosen)
    _, log = _run([ffmpeg, "-hide_banner", "-loglevel", "info", "-nostats", "-nostdin", "-copyts",
                   "-threads", "2", *input_options, "-i", str(snapshot), "-map", f"0:{stream_index}", "-an", "-sn", "-dn", "-filter_threads", "2",
                   "-vf", f"select={select},showinfo", "-fps_mode", "passthrough", "-threads", "2", "-frames:v", str(len(chosen)),
                   "-map_metadata", "-1", "-y", str(output_dir / "frame-%05d.png")], directory,
                  checkpoint=checkpoint, progress=progress, output_dir=output_dir)
    bases = re.findall(r"showinfo[^\n]*config in time_base:\s*(\d+)/(\d+)", log)
    actual_pts = [int(value) for value in re.findall(r"showinfo[^\n]*\bn:\s*\d+\s+pts:\s*(-?\d+)\s+pts_time:", log)]
    if len(bases) != 1 or tuple(map(int, bases[0])) != (numerator, denominator) or actual_pts != [f.pts for f in chosen]:
        raise VideoError("FFmpeg и ffprobe не подтвердили соответствие PTS выбранным кадрам")
    files = tuple(sorted(output_dir.glob("frame-*.png")))
    if len(files) != len(chosen):
        raise VideoError("Число извлечённых кадров не совпадает с выбранным")
    return VideoPlan(source_sha, source_size, demuxer, codec, stream_index, width, height, numerator,
                     denominator, start, rotation, ratio, ffmpeg_version, ffprobe_version, interval_us, chosen, files)
