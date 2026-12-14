"""Call a private Ollama service for schema-constrained document extraction."""

import http.client
import ipaddress
import json
import math
import os
import re
import socket
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError


DEFAULT_MODEL = "qwen3.5:9b-q4_K_M"
MAX_DOCUMENT_CHARS = 14_000
MAX_RESPONSE_BYTES = 1_048_576
LOCAL_HOSTS = {"localhost": "127.0.0.1", "127.0.0.1": "127.0.0.1", "::1": "::1"}
PRIVATE_NETWORKS = tuple(
    ipaddress.ip_network(network)
    for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
)
MODEL_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}(?::[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63})?")


class OllamaError(RuntimeError):
    """A configuration, transport or output validation failure."""


class OllamaOutputError(OllamaError):
    """Ollama responded but did not produce a complete, valid extraction."""


class OllamaTransientError(OllamaError):
    """The local server timed out or returned a temporary server error."""


def _parse_endpoint(endpoint):
    try:
        url = urlsplit(endpoint)
        host, port = url.hostname, url.port
    except (AttributeError, ValueError):
        raise OllamaError("Invalid local Ollama address.") from None
    if (
        (host not in LOCAL_HOSTS and host != "ollama")
        or url.scheme != "http"
        or url.username is not None
        or url.path not in ("", "/")
        or "?" in endpoint
        or "#" in endpoint
        or any(char.isspace() or ord(char) < 32 for char in endpoint)
        or port == 0
    ):
        raise OllamaError("Ollama must use a loopback address or the private Docker service.")
    return LOCAL_HOSTS.get(host, host), port or 11434


def _connect_address(host, port):
    if host != "ollama":
        return host
    for address in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        ip = ipaddress.ip_address(address[4][0])
        if any(ip in network for network in PRIVATE_NETWORKS):
            return str(ip)
    raise OllamaError("The Ollama Docker service has no private address.")


def _unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def _reject_constant(_value):
    raise ValueError("Invalid JSON constant")


def _finite_float(value):
    parsed = float(value)
    if not math.isfinite(parsed):
        raise ValueError("JSON number is outside the supported range")
    return parsed


def _decode_json(text):
    return json.loads(text, object_pairs_hook=_unique_object, parse_constant=_reject_constant, parse_float=_finite_float)


def _require_internal_schema_refs(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key in ("$ref", "$dynamicRef") and isinstance(child, str) and not child.startswith("#"):
                raise OllamaError("Ollama extraction requires a self-contained output schema.")
            _require_internal_schema_refs(child)
    elif isinstance(value, list):
        for child in value:
            _require_internal_schema_refs(child)


class OllamaClient:
    def __init__(self, endpoint=None, model=None, timeout=180, context_tokens=12288):
        if endpoint is None:
            endpoint = os.environ.get("VISA_V2_OLLAMA_URL", "http://127.0.0.1:11434")
        self.host, self.port = _parse_endpoint(endpoint)
        self.model = model if model is not None else os.environ.get("VISA_V2_OLLAMA_MODEL", DEFAULT_MODEL)
        if not isinstance(self.model, str) or not MODEL_NAME.fullmatch(self.model):
            raise OllamaError("Invalid local Ollama model name.")
        if "cloud" in re.split(r"[:.\-_]", self.model.lower()):
            raise OllamaError("Choose a local Ollama model.")
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or not 1 <= timeout <= 300:
            raise OllamaError("Invalid Ollama timeout.")
        if type(context_tokens) is not int or not 4096 <= context_tokens <= 32768:
            raise OllamaError("Invalid Ollama context size.")
        self.timeout = timeout
        self.context_tokens = context_tokens
        self._recovery_available = True

    def extract(self, system_prompt: str, document_text: str, schema: dict) -> dict:
        if not isinstance(document_text, str) or not document_text.strip():
            raise OllamaError("The document has no readable text.")
        if len(document_text) > MAX_DOCUMENT_CHARS:
            raise OllamaError("This document section is too large for local analysis.")
        try:
            Draft202012Validator.check_schema(schema)
        except (SchemaError, RecursionError):
            raise OllamaError("Invalid Ollama output schema.") from None
        _require_internal_schema_refs(schema)

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": document_text},
            ],
            "stream": False,
            "think": False,
            "format": schema,
            "options": {
                "temperature": 0,
                "num_ctx": self.context_tokens,
                "num_predict": 4096,
            },
            "keep_alive": "2m",
        }
        response = self._chat(payload)
        try:
            if response["done"] is not True or response.get("done_reason") == "length":
                raise OllamaOutputError("The local model did not finish the structured response.")
            result = _decode_json(response["message"]["content"])
            if not isinstance(result, dict):
                raise OllamaOutputError("The local model did not return a JSON object.")
            Draft202012Validator(schema).validate(result)
        except (KeyError, TypeError, ValueError, ValidationError, RecursionError):
            raise OllamaOutputError("The local model returned an invalid structured response.") from None
        return result

    def _chat(self, payload):
        try:
            return self._request_chat(payload, self.timeout)
        except OllamaTransientError:
            if not self._recovery_available:
                raise
            # A cold runner can take most of the first timeout to load.
            self._recovery_available = False
            return self._request_chat(payload, min(self.timeout, 60))

    def _request_chat(self, payload, timeout):
        try:
            address = _connect_address(self.host, self.port)
            connection = http.client.HTTPConnection(address, self.port, timeout=timeout)
            try:
                connection.request(
                    "POST",
                    "/api/chat",
                    body=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                    headers={"Content-Type": "application/json", "Accept": "application/json"},
                )
                with connection.getresponse() as response:
                    if response.status == 404:
                        raise OllamaError("The configured local Ollama model is unavailable.")
                    if response.status in (500, 502, 503, 504):
                        raise OllamaTransientError(f"Local Ollama returned HTTP {response.status}.")
                    if response.status != 200:
                        raise OllamaError(f"Local Ollama returned HTTP {response.status}.")
                    raw = response.read(MAX_RESPONSE_BYTES + 1)
                    if len(raw) > MAX_RESPONSE_BYTES:
                        raise OllamaError("The local Ollama response is too large.")
                    return _decode_json(raw)
            finally:
                connection.close()
        except TimeoutError:
            raise OllamaTransientError("The local Ollama request timed out.") from None
        except (OSError, http.client.HTTPException):
            raise OllamaError("The local Ollama server is unavailable.") from None
        except (ValueError, RecursionError):
            raise OllamaError("The local Ollama server returned an invalid HTTP response.") from None
