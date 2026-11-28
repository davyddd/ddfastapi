import asyncio
import contextvars
import json
from dataclasses import dataclass
from typing import Any


@dataclass
class Response:
    status_code: int
    headers: dict[str, str]
    body: bytes
    chunks: list[bytes]

    def json(self) -> Any:
        return json.loads(self.body)


async def call(
    app: Any,
    method: str,
    path: str,
    *,
    json_body: Any = None,
    chunks: list[bytes] | None = None,
    headers: dict[str, str] | None = None,
    scope_type: str = 'http',
) -> Response:
    """
    One request to an ASGI application, the way a server makes it: in a task of its own with an empty context,
    the body handed over chunk by chunk.
    """
    raw_headers = [(name.lower().encode(), value.encode()) for name, value in (headers or {}).items()]
    if json_body is not None:
        chunks = [json.dumps(json_body).encode()]
        raw_headers.append((b'content-type', b'application/json'))
    path, _, query_string = path.partition('?')
    scope = {
        'type': scope_type,
        'asgi': {'version': '3.0'},
        'http_version': '1.1',
        'method': method,
        'scheme': 'http',
        'path': path,
        'raw_path': path.encode(),
        'query_string': query_string.encode(),
        'root_path': '',
        'headers': raw_headers,
        'client': ('client', 50000),
        'server': ('server', 80),
    }
    pending = list(chunks or [b''])
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        if pending:
            chunk = pending.pop(0)
            return {'type': 'http.request', 'body': chunk, 'more_body': bool(pending)}
        return {'type': 'http.disconnect'}

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    await asyncio.create_task(app(scope, receive, send), context=contextvars.Context())

    start = next((message for message in sent if message['type'] == 'http.response.start'), None)
    body_chunks = [message.get('body', b'') for message in sent if message['type'] == 'http.response.body']
    return Response(
        status_code=start['status'] if start else 0,
        headers={name.decode(): value.decode() for name, value in (start['headers'] if start else [])},
        body=b''.join(body_chunks),
        chunks=body_chunks,
    )
