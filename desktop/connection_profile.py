"""Non-secret client connection profile. One HTTPS origin; no implicit mode fallback."""
from __future__ import annotations

from dataclasses import dataclass
import ipaddress
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit

HOST_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
MAX_CONFIG = 4096


def normalize_origin(value):
    if not isinstance(value,str) or not value or len(value)>512 or any(c.isspace() or ord(c)<32 for c in value):
        raise ValueError("Укажите домен HTTPS без пробелов")
    if "://" not in value:
        value = "https://" + value
    try:
        u = urlsplit(value)
        port = u.port
    except ValueError as exc:
        raise ValueError("Некорректный адрес сервера") from exc
    if u.scheme.lower()!="https" or not u.hostname or u.username is not None or u.password is not None or u.path not in ("","/") or "?" in value or "#" in value or "\\" in value or "%" in value:
        raise ValueError("Требуется HTTPS origin без логина, пути, query или fragment")
    host = u.hostname.lower()
    try:
        ip = ipaddress.ip_address(host)
        host = f"[{ip.compressed}]" if ip.version==6 else ip.compressed
    except ValueError:
        try:
            host = host.encode("idna").decode("ascii")
        except UnicodeError as exc:
            raise ValueError("Некорректный домен") from exc
        if len(host)>253 or not all(HOST_LABEL.fullmatch(label) for label in host.split(".")):
            raise ValueError("Некорректный домен")
    if port is not None and not 1<=port<=65535:
        raise ValueError("Некорректный порт")
    return "https://" + host + (f":{port}" if port not in (None,443) else "")


@dataclass(frozen=True)
class ConnectionProfile:
    mode: str = "MOCK"
    server_origin: str = ""

    def __post_init__(self):
        if self.mode not in ("MOCK","LIVE"):
            raise ValueError("Недопустимый режим подключения")
        if not isinstance(self.server_origin,str):
            raise ValueError("Некорректный домен")
        if self.server_origin:
            object.__setattr__(self,"server_origin",normalize_origin(self.server_origin))
        elif self.mode=="LIVE":
            raise ValueError("Для LIVE укажите домен сервера")

    def session_url(self):
        if self.mode!="LIVE":
            raise ValueError("MOCK: сетевые запросы запрещены")
        return self.server_origin + "/v1/session"


def load_profile(path):
    path = Path(path)
    if not path.exists():
        return ConnectionProfile()
    with path.open("rb") as stream:
        raw = stream.read(MAX_CONFIG+1)
    if len(raw)>MAX_CONFIG:
        raise ValueError("Слишком большой файл настроек")
    def unique(pairs):
        result={}
        for k,v in pairs:
            if k in result:
                raise ValueError("Повторяющееся поле настроек")
            result[k]=v
        return result
    data=json.loads(raw.decode("utf-8"),object_pairs_hook=unique)
    if not isinstance(data,dict) or set(data)!={"schemaVersion","mode","serverOrigin"} or type(data["schemaVersion"]) is not int or data["schemaVersion"]!=1:
        raise ValueError("Неизвестная схема настроек подключения")
    return ConnectionProfile(data["mode"],data["serverOrigin"])


def save_profile(path, profile):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    data=json.dumps({"schemaVersion":1,"mode":profile.mode,"serverOrigin":profile.server_origin},ensure_ascii=True,sort_keys=True).encode("utf-8")
    fd,temporary=tempfile.mkstemp(prefix=".connection-",dir=path.parent)
    try:
        with os.fdopen(fd,"wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary,path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def probe_result(status):
    """Reachability only. An unauthenticated response is never LIVE admission."""
    if status==401:
        return "AUTH_REQUIRED", "HTTP 401: endpoint доступен, требуется авторизация"
    if status==403:
        return "ACCESS_DENIED", "HTTP 403: доступ запрещён"
    if 200<=status<300:
        return "UNVERIFIED", f"HTTP {status}: ответ получен, контракт и авторизация не проверены"
    if 300<=status<400:
        return "REDIRECT_BLOCKED", f"HTTP {status}: перенаправление запрещено"
    if status==404:
        return "ENDPOINT_NOT_FOUND", "HTTP 404: /v1/session не найден"
    if status==429:
        return "HTTP_ERROR","HTTP 429: лимит запросов, повторите проверку позже"
    if 500<=status<600:
        return "HTTP_ERROR",f"HTTP {status}: сервер недоступен или внутренняя ошибка"
    return "HTTP_ERROR", f"HTTP {status}: подключение не квалифицировано"
