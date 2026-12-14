from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import math
import os
import re
import secrets
import signal
import subprocess
import sys
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path, PurePath
from tempfile import TemporaryDirectory
from time import monotonic
from typing import Literal
from urllib.parse import unquote, urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .documents import DocumentError, DocumentText, MAX_FILE_BYTES, Section, check_file
from .local_ai import OllamaClient, OllamaError
from .profile import Extraction, build_profile, date_bounds, extract_facts, parse_date
from .report import render_report
from .rules import FIELDS, evaluate_routes


STATIC = Path(__file__).parent / 'static'
COOKIE = 'visa_workspace'
ID_PATTERN = re.compile(r'^[a-zA-Z0-9_-]{43}$')
SESSION_SECONDS = 90 * 60
SESSION_LIMIT = 8
DOCUMENT_LIMIT = 12
PENDING_LIMIT = 75 * 1024 * 1024
GLOBAL_PENDING_LIMIT = 200 * 1024 * 1024
REVIEW_LIMIT = 64 * 1024
VALID_DECISIONS = {'confirmed', 'rejected', 'pending'}
EXPERIENCE_USES = {'it', 'qualification'}
SECURITY_HEADERS = {
    'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
    'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY',
    'Permissions-Policy': 'camera=(), microphone=(), geolocation=()',
    'Content-Security-Policy': "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
}


@dataclass
class Uploaded:
    id: str
    name: str
    size: int
    digest: str
    data: bytes | None
    status: str = 'ready'
    extraction: Extraction | None = None
    error: str | None = None


@dataclass
class Workspace:
    documents: dict[str, Uploaded] = field(default_factory=dict)
    decisions: dict[str, str] = field(default_factory=dict)
    answers: dict = field(default_factory=dict)
    relevance: dict = field(default_factory=dict)
    experience_use: dict = field(default_factory=dict)
    corrections: dict = field(default_factory=dict)
    touched: float = field(default_factory=monotonic)
    busy: bool = False
    reading: bool = False


def safe_name(encoded: str) -> str:
    try:
        name = unquote(encoded, errors='strict').strip()
    except UnicodeError:
        raise HTTPException(400, 'Некорректное имя файла.') from None
    if not name or len(name) > 160 or any(ord(c) < 32 or c in '/\\' for c in name):
        raise HTTPException(400, 'Некорректное имя файла.')
    return name


def parse_in_worker(data: bytes, suffix: str) -> DocumentText:
    separate_group = {'start_new_session': True} if sys.platform != 'win32' else {'creationflags': subprocess.CREATE_NO_WINDOW}
    worker_env = {key: os.environ[key] for key in ('PATH', 'SYSTEMROOT', 'WINDIR', 'TESSDATA_PREFIX', 'LANG', 'TZ') if key in os.environ}
    worker_env.update(PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1', OMP_THREAD_LIMIT='2')
    with TemporaryDirectory(prefix='visa-parser-') as scratch:
        worker_env.update(TMPDIR=scratch, TMP=scratch, TEMP=scratch)
        with subprocess.Popen(
            [sys.executable, '-m', 'visa_v2.parser_worker', suffix], stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=worker_env, **separate_group,
        ) as process:
            try:
                output, _ = process.communicate(data, timeout=180)
            except subprocess.TimeoutExpired:
                if sys.platform == 'win32':
                    process.kill()
                else:
                    with suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGKILL)
                process.communicate()
                raise DocumentError('Превышено время чтения. Разделите файл на несколько частей.') from None
    if process.returncode or len(output) > 4 * 1024 * 1024:
        raise DocumentError('Не удалось прочитать структуру файла в пределах безопасных ограничений.')
    try:
        result = json.loads(output)
        if 'error' in result:
            raise DocumentError(result['error'])
        parsed = result['document']
        return DocumentText(parsed['page_count'], [Section(**item) for item in parsed['sections']], parsed['warnings'])
    except (UnicodeError, ValueError, KeyError, TypeError) as error:
        if isinstance(error, DocumentError):
            raise
        raise DocumentError('Не удалось прочитать структуру файла.') from None


async def bounded_body(request: Request, limit: int) -> bytes:
    declared = request.headers.get('content-length')
    if declared is not None:
        if not declared.isascii() or not declared.isdigit() or len(declared) > 16:
            raise HTTPException(400, 'Некорректный размер запроса.')
        if int(declared) > limit:
            raise HTTPException(413, 'Размер запроса превышает допустимый лимит.')
    data = bytearray()
    try:
        async with asyncio.timeout(45):
            async for chunk in request.stream():
                if len(data) + len(chunk) > limit:
                    raise HTTPException(413, 'Размер запроса превышает допустимый лимит.')
                data.extend(chunk)
    except TimeoutError:
        raise HTTPException(408, 'Превышено время загрузки.') from None
    return bytes(data)


def active_documents(workspace: Workspace):
    return [(item.id, item.name, item.extraction) for item in workspace.documents.values() if item.extraction]


def profile_for(workspace: Workspace, as_of: date):
    return build_profile(active_documents(workspace), workspace.decisions, workspace.answers, workspace.relevance, as_of,
                         experience_use=workspace.experience_use, corrections=workspace.corrections)


def correct_answer(key, value):
    specification = FIELDS.get(key)
    if specification is None:
        return False
    if value is None:
        return True
    match specification['type']:
        case 'boolean':
            return type(value) is bool
        case 'enum':
            return type(value) is str and value in specification['options']
        case 'number':
            return (type(value) in (int, float) and -1e9 <= value <= 1e9 and math.isfinite(value)
                    and specification.get('min', 0) <= value <= specification.get('max', 1e9)
                    and (specification.get('step', 1) != 1 or value == int(value)))
    return False


def valid_correction(key, value, today):
    if value is None:
        return True
    if key in FIELDS:
        return correct_answer(key, value) and (key != 'training_duration_years' or value > 0)
    if key == 'ects_credits':
        return type(value) in (int, float) and 0 < value <= 1500 and round(value, 2) == value
    if type(value) is not str or not value.strip() or len(value) > 240 or any(ord(char) < 32 for char in value):
        return False
    if key in {'start', 'end', 'graduate_date', 'birth_date'}:
        if key == 'end' and value == 'present':
            return True
        parsed = parse_date(value)
        return parsed is not None and parsed <= today
    if key == 'study_period':
        dates = [parse_date(part) for part in value.split('/')]
        return len(dates) == 2 and all(dates) and dates[0] <= dates[1] <= today
    return True


def create_app(*, model=None, password=None, require_auth=None, public_origin=None) -> FastAPI:
    password = os.getenv('VISA_V2_PASSWORD', '') if password is None else password
    require_auth = require_auth is not False
    public_origin = os.getenv('VISA_V2_PUBLIC_ORIGIN', '') if public_origin is None else public_origin
    origin = urlsplit(public_origin)
    if public_origin and (origin.scheme != 'https' or not origin.hostname or origin.username is not None
                          or origin.path or origin.query or origin.fragment or not require_auth):
        raise RuntimeError('VISA_V2_PUBLIC_ORIGIN requires an exact HTTPS origin and required authentication.')
    if require_auth and len(password.strip()) < 24:
        raise RuntimeError('VISA_V2_PASSWORD must be at least 24 characters.')
    password_bytes = ('family:' + password).encode()
    sessions: dict[str, Workspace] = {}
    job = None
    uploading = 0

    def expired():
        cutoff = monotonic() - SESSION_SECONDS
        for identity, workspace in list(sessions.items()):
            if workspace.touched < cutoff and not workspace.busy and not workspace.reading:
                del sessions[identity]

    @asynccontextmanager
    async def lifespan(_app):
        async def cleanup():
            while True:
                await asyncio.sleep(60)
                expired()

        cleanup_task = asyncio.create_task(cleanup())
        try:
            yield
        finally:
            cleanup_task.cancel()
            with suppress(asyncio.CancelledError):
                await cleanup_task
            if job and not job.done():
                job.cancel()
                with suppress(asyncio.CancelledError):
                    await job
            sessions.clear()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.middleware('http')
    async def guard(request, call_next):
        host = request.headers.get('host', '')
        local_host = re.fullmatch(r'(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?', host)
        is_public = bool(public_origin and host == origin.netloc)
        if not local_host and not is_public:
            response = JSONResponse({'detail': 'Недопустимое имя сервера.'}, status_code=400)
        else:
            authenticated = not password
            if password:
                try:
                    scheme, credential = request.headers.get('authorization', '').split(' ', 1)
                    authenticated = scheme.lower() == 'basic' and secrets.compare_digest(
                        base64.b64decode(credential, validate=True), password_bytes,
                    )
                except ValueError:
                    authenticated = False
            current_origin = public_origin if is_public else f'http://{host}'
            supplied_origin = request.headers.get('origin')
            if not authenticated:
                response = JSONResponse({'detail': 'Требуется вход.'}, status_code=401,
                                        headers={'WWW-Authenticate': 'Basic realm="Germany Visa Workspace", charset="UTF-8"'})
            elif request.method not in {'GET', 'HEAD'} and (
                    request.headers.get('x-visa-workspace') != '1'
                    or request.headers.get('sec-fetch-site') == 'cross-site'
                    or (supplied_origin is not None and supplied_origin != current_origin)):
                response = JSONResponse({'detail': 'Запрос из другого источника отклонён.'}, status_code=403)
            else:
                response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        if is_public:
            response.headers['Strict-Transport-Security'] = 'max-age=86400'
        return response

    def get_workspace(request: Request, *, create=False):
        identity = request.cookies.get(COOKIE, '')
        expired()
        workspace = sessions.get(identity) if ID_PATTERN.fullmatch(identity) else None
        if workspace is None and create:
            if len(sessions) >= SESSION_LIMIT:
                raise HTTPException(429, 'Все рабочие места заняты. Попробуйте позже.')
            identity, workspace = secrets.token_urlsafe(32), Workspace()
            sessions[identity] = workspace
        if workspace is None:
            raise HTTPException(409, 'Сессия закончилась. Обновите страницу.')
        workspace.touched = monotonic()
        return identity, workspace

    def snapshot(workspace: Workspace) -> dict:
        result = evaluate_routes({})
        today = date.fromisoformat(result['as_of'])
        profile = profile_for(workspace, today)
        if profile['facts']:
            result = evaluate_routes(profile['facts'], as_of=today)
        return {
            'documents': [
                {'id': item.id, 'name': item.name, 'size': item.size, 'status': item.status, 'error': item.error,
                 'kind': item.extraction.kind if item.extraction else None,
                 'page_count': item.extraction.page_count if item.extraction else None,
                 'warnings': item.extraction.warnings if item.extraction else []}
                for item in workspace.documents.values()
            ],
            'busy': workspace.busy, 'can_upload': not workspace.busy and (
                len(workspace.documents) < DOCUMENT_LIMIT or any(item.status == 'error' for item in workspace.documents.values())),
            'answers': workspace.answers, 'answer_fields': [FIELDS[key] for key in workspace.answers], 'assessment': result,
            'question_fields': [{'key': key, **spec} for key, spec in FIELDS.items()],
            **{key: value for key, value in profile.items() if key != 'facts'},
        }

    async def analyze(workspace: Workspace, documents: list[Uploaded], as_of: date):
        try:
            inference = model or OllamaClient()
            for item in documents:
                item.status = 'processing'
                data, item.data = item.data, None
                try:
                    document = await asyncio.to_thread(parse_in_worker, data, PurePath(item.name).suffix.lower())
                    del data
                    item.extraction = await asyncio.to_thread(extract_facts, document, inference, work_date=as_of)
                    item.status = 'analyzed'
                except DocumentError as error:
                    item.status, item.error = 'error', str(error)
                except OllamaError:
                    item.status, item.error = 'error', 'Локальная модель не завершила анализ. Проверьте Ollama и загрузите файл повторно.'
                except Exception:
                    item.status, item.error = 'error', 'Файл не обработан. Попробуйте загрузить его повторно.'
        finally:
            for item in documents:
                if item.status in {'processing', 'queued'}:
                    item.data = None
                    item.status, item.error = 'error', 'Анализ недоступен. Проверьте настройку локальной модели.'
            workspace.busy, workspace.touched = False, monotonic()

    @app.get('/')
    async def index():
        return FileResponse(STATIC / 'index.html')

    @app.get('/api/workspace')
    async def workspace_snapshot(request: Request):
        identity, workspace = get_workspace(request, create=True)
        response = JSONResponse(snapshot(workspace))
        response.set_cookie(COOKIE, identity, httponly=True, secure=request.headers.get('host') == origin.netloc,
                            samesite='strict', max_age=SESSION_SECONDS, path='/api')
        return response

    @app.get('/api/report.pdf')
    async def report_pdf(request: Request, format: Literal['short', 'full'] = 'short'):
        _, workspace = get_workspace(request)
        if workspace.busy or not (workspace.answers or any(item.extraction for item in workspace.documents.values())):
            raise HTTPException(409, 'Сначала завершите анализ или заполните сведения профиля.')
        data = render_report(snapshot(workspace), format)
        return Response(data, media_type='application/pdf',
                        headers={'Content-Disposition': f'attachment; filename="Germany-Visa-AI-{format}.pdf"'})

    @app.post('/api/documents', status_code=201)
    async def upload(request: Request):
        nonlocal uploading
        _, workspace = get_workspace(request)
        if workspace.busy or workspace.reading or uploading >= 2:
            raise HTTPException(429, 'Рабочее место занято. Повторите попытку после завершения операции.')
        if len(workspace.documents) >= DOCUMENT_LIMIT and not any(item.status == 'error' for item in workspace.documents.values()):
            raise HTTPException(413, 'В рабочем месте может быть до 12 файлов.')
        name = safe_name(request.headers.get('x-document-name', ''))
        remaining = PENDING_LIMIT - sum(len(item.data) for item in workspace.documents.values() if item.data is not None)
        workspace.reading, uploading = True, uploading + 1
        try:
            data = await bounded_body(request, min(MAX_FILE_BYTES, remaining))
            try:
                check_file(data, name)
            except DocumentError as error:
                raise HTTPException(422, str(error)) from None
            digest = hashlib.sha256(data).hexdigest()
            existing = next((item for item in workspace.documents.values() if item.digest == digest), None)
            if existing and existing.status != 'error':
                raise HTTPException(409, 'Этот файл уже добавлен.')
            if existing is None and len(workspace.documents) >= DOCUMENT_LIMIT:
                raise HTTPException(413, 'Удалите один из файлов, чтобы добавить новый.')
            pending_bytes = sum(item.size for other in sessions.values() for item in other.documents.values() if item.data is not None)
            if pending_bytes + len(data) > GLOBAL_PENDING_LIMIT:
                raise HTTPException(429, 'Очередь файлов заполнена. Дождитесь обработки и повторите загрузку.')
            identity = existing.id if existing else secrets.token_urlsafe(12)
            workspace.documents[identity] = Uploaded(identity, name, len(data), digest, data)
            workspace.touched = monotonic()
            return snapshot(workspace)
        finally:
            workspace.reading, uploading = False, uploading - 1

    @app.post('/api/analyze', status_code=202)
    async def start_analysis(request: Request):
        nonlocal job
        _, workspace = get_workspace(request)
        if workspace.reading or (job and not job.done()):
            raise HTTPException(429, 'Локальная обработка уже занята. Повторите попытку через минуту.')
        documents = [item for item in workspace.documents.values() if item.status == 'ready']
        if not documents:
            raise HTTPException(409, 'Добавьте документы для анализа.')
        workspace.busy = True
        for item in documents:
            item.status = 'queued'
        result = snapshot(workspace)
        job = asyncio.create_task(analyze(workspace, documents, date.fromisoformat(result['assessment']['as_of'])))
        return result

    @app.delete('/api/documents/{identity}')
    async def delete_document(identity: str, request: Request):
        _, workspace = get_workspace(request)
        if workspace.busy or workspace.reading:
            raise HTTPException(409, 'Сначала дождитесь завершения обработки.')
        if identity not in workspace.documents:
            raise HTTPException(404, 'Документ не найден.')
        del workspace.documents[identity]
        result = snapshot(workspace)
        valid_ids = {item['id'] for item in result['candidates'] + result['credentials'] + result['internships'] + result['experience']['periods']}
        workspace.decisions = {key: value for key, value in workspace.decisions.items() if key in valid_ids}
        workspace.relevance = {key: value for key, value in workspace.relevance.items() if key in valid_ids}
        workspace.experience_use = {use: {key: value for key, value in values.items() if key in valid_ids}
                                    for use, values in workspace.experience_use.items()}
        workspace.corrections = {key: value for key, value in workspace.corrections.items() if key in valid_ids}
        return result

    @app.delete('/api/workspace')
    async def reset_workspace(request: Request):
        identity, workspace = get_workspace(request)
        if workspace.busy or workspace.reading:
            raise HTTPException(409, 'Сначала дождитесь завершения обработки.')
        sessions[identity] = Workspace()
        return snapshot(sessions[identity])

    @app.patch('/api/review')
    async def review(request: Request):
        if request.headers.get('content-type', '').split(';')[0] != 'application/json':
            raise HTTPException(415, 'Ожидается запрос JSON.')
        try:
            data = json.loads(await bounded_body(request, REVIEW_LIMIT))
        except (ValueError, RecursionError):
            raise HTTPException(400, 'Некорректный запрос JSON.') from None
        if type(data) is not dict or set(data) - {'decisions', 'relevance', 'answers', 'experience_use', 'corrections'} or any(type(v) is not dict for v in data.values()):
            raise HTTPException(422, 'Некорректные данные проверки.')
        _, workspace = get_workspace(request)
        if workspace.busy or workspace.reading:
            raise HTTPException(409, 'Сначала дождитесь завершения обработки.')
        previous = snapshot(workspace)
        periods = {item['id'] for item in previous['experience']['periods']}
        entries = {item['id']: item for item in previous['candidates'] + previous['credentials'] + previous['internships'] + previous['experience']['periods']}
        decisions, relevance, answers = (data.get(key, {}) for key in ('decisions', 'relevance', 'answers'))
        experience_use = data.get('experience_use', {})
        if (any(key not in entries or type(value) is not str or value not in VALID_DECISIONS for key, value in decisions.items())
                or any(key not in periods or (value is not None and type(value) is not bool) for key, value in relevance.items())
                or any(use not in EXPERIENCE_USES or type(values) is not dict
                       or any(key not in periods or (value is not None and type(value) is not bool) for key, value in values.items())
                       for use, values in experience_use.items())
                or any(not correct_answer(key, value) for key, value in answers.items())):
            raise HTTPException(422, 'Не удалось сохранить ответ. Проверьте формат или обновите страницу.')
        today = date.fromisoformat(previous['assessment']['as_of'])
        corrections = dict(workspace.corrections)
        for identifier, changes in data.get('corrections', {}).items():
            entry = entries.get(identifier)
            if (not entry or type(changes) is not dict or set(changes) - set(entry['editable_fields'])
                    or any(not valid_correction(key, value, today) for key, value in changes.items())):
                raise HTTPException(422, 'Не удалось сохранить правку. Проверьте формат значения.')
            edited = {**corrections.get(identifier, {}), **changes}
            edited = {key: value.strip() if isinstance(value, str) else value for key, value in edited.items() if value is not None}
            if 'start' in entry:
                original = entry.get('original', {})
                start, end = (edited.get(key, original.get(key, entry[key])) for key in ('start', 'end'))
                if end and end != 'present' and parse_date(start) > date_bounds(end)[1]:
                    raise HTTPException(422, 'Начало периода должно быть раньше окончания.')
            if edited:
                corrections[identifier] = edited
            else:
                corrections.pop(identifier, None)
        workspace.corrections = corrections
        workspace.decisions.update(decisions)
        workspace.relevance.update(relevance)
        for use, values in experience_use.items():
            workspace.experience_use.setdefault(use, {}).update(values)
        workspace.answers.update(answers)
        workspace.answers = {key: value for key, value in workspace.answers.items() if value is not None}
        return snapshot(workspace)

    app.mount('/static', StaticFiles(directory=STATIC), name='static')
    return app


# Use uvicorn visa_v2.app:create_app --factory to validate secrets at startup.
