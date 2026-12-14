"""Synchronous HTTPS JSON transport for worker threads. No automatic retries or redirects.

The v1 routes are a proposed server contract, not evidence of a deployed API.
"""
from __future__ import annotations

import http.client
import json
import re
import ssl
import socket
from dataclasses import dataclass
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

from .connection_profile import ConnectionProfile

MAX_JSON = 4 * 1024 * 1024
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")
TOKEN = re.compile(r"[A-Za-z0-9._~+/-]+=*\Z")
PATH = re.compile(r"/v1/[A-Za-z0-9._:/-]+\Z")


class ApiError(RuntimeError):
    def __init__(self, code, request_id, status=None, *, ambiguous=False):
        self.code, self.request_id, self.status = code, request_id, status
        self.ambiguous = ambiguous
        super().__init__(f"{code} (requestId={request_id}" + (f", HTTP {status}" if status else "") + ")")


def identifier(value):
    if not isinstance(value,str) or not ID.fullmatch(value):
        raise ValueError("Invalid API identifier")
    return value


def strict_object(raw):
    def unique(pairs):
        result = {}
        for key,value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result
    def constant(_):
        raise ValueError("Non-finite JSON constant")
    def floating(value):
        result = float(value)
        if not __import__("math").isfinite(result):
            raise ValueError("Non-finite JSON number")
        return result
    data = json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_constant=constant,parse_float=floating)
    if not isinstance(data,dict):
        raise ValueError("Expected JSON object")
    return data


def status_code(status):
    return {400:"BAD_REQUEST",401:"AUTH_REQUIRED",403:"FORBIDDEN",404:"NOT_FOUND",408:"REQUEST_TIMEOUT",
            409:"CONFLICT",412:"PRECONDITION_FAILED",413:"SIZE_LIMIT",422:"VALIDATION_FAILED",
            429:"RATE_LIMITED"}.get(status,"REDIRECT_BLOCKED" if 300<=status<400 else
                                       "SERVER_ERROR" if 500<=status<600 else "HTTP_ERROR")


def network_code(exc):
    if isinstance(exc,ssl.SSLError):return "TLS_ERROR"
    if isinstance(exc,socket.gaierror):return "DNS_ERROR"
    if isinstance(exc,TimeoutError):return "NETWORK_TIMEOUT"
    if isinstance(exc,ConnectionRefusedError):return "CONNECTION_REFUSED"
    if isinstance(exc,(ConnectionResetError,BrokenPipeError,http.client.RemoteDisconnected)):return "CONNECTION_LOST"
    return "NETWORK_ERROR"


@dataclass(frozen=True)
class JsonResponse:
    data: dict
    request_id: str
    status: int
    etag: str | None = None


class RestTransport:
    def __init__(self, profile: ConnectionProfile, token_provider, *, timeout=15):
        if profile.mode != "LIVE":
            raise ValueError("MOCK: network transport forbidden")
        if type(timeout) not in (int,float) or not 0 < timeout <= 60:
            raise ValueError("Invalid transport timeout")
        self.profile = profile
        self._token_provider = token_provider
        self.timeout = timeout

    def _connect(self):
        origin = urlsplit(self.profile.server_origin)
        return http.client.HTTPSConnection(origin.hostname,origin.port or 443,
            context=ssl.create_default_context(),timeout=self.timeout)

    def request(self, method, path, *, query=None, body=None, idempotency_key=None, if_match=None):
        if self.profile.mode != "LIVE":
            raise ValueError("MOCK: network transport forbidden")
        if method not in ("GET","POST") or not isinstance(path,str) or not PATH.fullmatch(path) or any(
                segment in ("",".","..") for segment in path[1:].split("/")):
            raise ValueError("Only relative canonical v1 API routes allowed")
        if method=="GET" and (body is not None or idempotency_key is not None or if_match is not None):
            raise ValueError("GET cannot carry mutation parameters")
        if method=="POST" and (not isinstance(body,dict) or idempotency_key is None):
            raise ValueError("POST requires JSON and explicit stable idempotency key")
        rid = str(uuid4())
        try:
            token = self._token_provider()
        except PermissionError:
            raise ApiError("AUTH_REQUIRED",rid) from None
        except (OSError,http.client.HTTPException) as exc:
            raise ApiError(network_code(exc),rid) from None
        if not isinstance(token,str) or len(token)>16384 or not TOKEN.fullmatch(token):
            raise ApiError("AUTH_REQUIRED",rid)
        headers = {"Accept":"application/json","Authorization":"Bearer "+token,
                   "X-Request-ID":rid,"Accept-Encoding":"identity"}
        if idempotency_key is not None:
            headers["Idempotency-Key"] = identifier(idempotency_key)
        if if_match is not None:
            if not isinstance(if_match,str) or len(if_match)>256 or not re.fullmatch(r'"[A-Za-z0-9._:-]+"',if_match):
                raise ValueError("Invalid strong ETag")
            headers["If-Match"] = if_match
        if query is not None:
            if not isinstance(query,dict) or len(query)>20 or any(
                    not isinstance(k,str) or not ID.fullmatch(k) or type(v) not in (str,int) or len(str(v))>2048
                    for k,v in query.items()):
                raise ValueError("Invalid query")
            path += "?" + urlencode(query)
        payload = None
        if body is not None:
            payload = json.dumps(body,ensure_ascii=True,allow_nan=False,separators=(",",":")).encode("utf-8")
            if len(payload)>MAX_JSON:
                raise ValueError("JSON request too large")
            headers["Content-Type"] = "application/json"
        connection = None
        try:
            connection = self._connect()
            connection.request(method,path,body=payload,headers=headers)
            response = connection.getresponse()
            status = response.status
            if not 200<=status<300:
                raise ApiError(status_code(status),rid,status,ambiguous=method=="POST" and (status>=500 or status==408))
            if response.getheader("Content-Encoding","identity").lower()!="identity":
                raise ApiError("UNSUPPORTED_ENCODING",rid,status,ambiguous=method=="POST")
            if response.getheader("Content-Type","").split(";",1)[0].strip().lower()!="application/json":
                raise ApiError("UNEXPECTED_CONTENT_TYPE",rid,status,ambiguous=method=="POST")
            length = response.getheader("Content-Length")
            if length is not None and (not length.isdecimal() or int(length)>MAX_JSON):
                raise ApiError("RESPONSE_SIZE_LIMIT",rid,status,ambiguous=method=="POST")
            raw = response.read(MAX_JSON+1)
            if len(raw)>MAX_JSON:
                raise ApiError("RESPONSE_SIZE_LIMIT",rid,status,ambiguous=method=="POST")
            if length is not None and len(raw)!=int(length):
                raise ApiError("INCOMPLETE_RESPONSE",rid,status,ambiguous=method=="POST")
            try:
                data = strict_object(raw)
            except (ValueError,RecursionError):
                raise ApiError("INVALID_JSON_RESPONSE",rid,status,ambiguous=method=="POST") from None
            return JsonResponse(data,rid,status,response.getheader("ETag"))
        except ApiError:
            raise
        except (OSError,http.client.HTTPException) as exc:
            raise ApiError(network_code(exc),rid,ambiguous=method=="POST") from None
        finally:
            if connection is not None:
                connection.close()
