"""Conservative read recovery for an authenticated LIVE scope; not UI admission.
Worker-owned instances only. No disk cache, no automatic retries, no mutations.
"""
from dataclasses import dataclass
from datetime import datetime,timezone
import copy
from .rest_transport import ApiError

TRANSIENT={"DNS_ERROR","NETWORK_TIMEOUT","CONNECTION_REFUSED","CONNECTION_LOST","NETWORK_ERROR",
           "REQUEST_TIMEOUT","RATE_LIMITED","SERVER_ERROR"}
MESSAGES={
    "DNS_ERROR":"Не удалось разрешить имя сервера. Проверьте DNS.",
    "NETWORK_TIMEOUT":"Сервер не ответил вовремя.",
    "CONNECTION_REFUSED":"Сервер отклонил соединение.",
    "CONNECTION_LOST":"Связь с сервером прервана.",
    "NETWORK_ERROR":"Сетевое соединение недоступно.",
    "REQUEST_TIMEOUT":"Истекло время обработки запроса.",
    "RATE_LIMITED":"Слишком много запросов. Повторите позже.",
    "SERVER_ERROR":"Сервер временно недоступен или вернул внутреннюю ошибку.",
    "AUTH_REQUIRED":"Необходимо повторно авторизоваться.",
    "FORBIDDEN":"Доступ запрещён. Проверьте права проекта.",
    "TLS_ERROR":"Не удалось подтвердить защищённое соединение TLS.",
    "NOT_FOUND":"API или ресурс не найден.",
    "REDIRECT_BLOCKED":"Перенаправление API заблокировано.",
    "CONFLICT":"Конфликт версии или состояния. Обновите контекст.",
    "PRECONDITION_FAILED":"Контекст изменился. Обновите его.",
    "INVALID_CONTRACT_RESPONSE":"Ответ не соответствует API-контракту.",
}
def failure(exc):
    if isinstance(exc,ApiError):
        code=exc.code if exc.code in MESSAGES else "API_ERROR"
        # A request id is generated locally by the transport; never persist raw errors.
        from .rest_transport import ID
        rid=exc.request_id if isinstance(exc.request_id,str) and ID.fullmatch(exc.request_id) else None
        return {"code":code,"requestId":rid,"httpStatus":exc.status if type(exc.status) is int else None,
                "ambiguous":bool(exc.ambiguous),"retryRead":code in TRANSIENT}
    return {"code":"SCOPE_OR_ACCESS" if isinstance(exc,PermissionError) else "OPERATION_ERROR",
            "requestId":None,"httpStatus":None,"ambiguous":False,"retryRead":False}

def message(info):
    value=MESSAGES.get(info["code"],"Операция не выполнена. Проверьте состояние и контекст.")
    if info["ambiguous"]:value+=" Результат отправки неизвестен; требуется сверка с сервером."
    if info["requestId"]:value+=" Request ID: "+info["requestId"]
    return value

@dataclass(frozen=True)
class ReadView:
    state:str
    value:object
    fetched_at:str|None
    error:dict|None

class ScopedReadRecovery:
    """Only for display of an already verified history snapshot in one live session.
    Explicit refresh calls loader once. Cached data never authorizes a mutation.
    A security/contract error purges the cache. Scope is caller-bound and immutable.
    """
    def __init__(self,scope_key,loader):
        self.scope_key,self._loader=scope_key,loader
        self._snapshot=None;self._timestamp=None;self._closed=False

    def clear(self):
        self._snapshot=None;self._timestamp=None;self._closed=True

    def refresh(self,scope_key):
        if self._closed or scope_key!=self.scope_key:
            self.clear()
            raise PermissionError("History scope no longer active")
        try:
            value=self._loader()
            self._snapshot=copy.deepcopy(value)
            self._timestamp=datetime.now(timezone.utc).isoformat()
            return ReadView("ONLINE",copy.deepcopy(value),self._timestamp,None)
        except Exception as exc:
            info=failure(exc)
            if info["retryRead"]:
                return ReadView("STALE" if self._snapshot is not None else "UNAVAILABLE",
                                copy.deepcopy(self._snapshot),self._timestamp,info)
            self._snapshot=None;self._timestamp=None
            return ReadView("BLOCKED",None,None,info)
