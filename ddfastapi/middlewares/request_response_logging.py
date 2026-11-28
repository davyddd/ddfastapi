import logging
from collections.abc import Iterable
from typing import Any

from dddesign.structure.domains.constants import BaseEnum
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from ddfastapi.utils.body_formatter import DEFAULT_MAX_BODY_LOG_SIZE, format_body
from ddfastapi.utils.url_mask_resolver import UrlMaskResolver

logger = logging.getLogger(__name__)

METHODS_WITH_BODY = {'POST', 'PUT', 'PATCH'}
SERVER_ERROR_STATUS_CODE = 500


class LogType(str, BaseEnum):
    REQUEST = 'REQUEST'
    RESPONSE = 'RESPONSE'

    @property
    def data_field(self) -> str:
        return f'{self.value.lower()}_data'


class RequestResponseLoggingMiddleware:
    """
    Pure ASGI middleware that logs incoming HTTP requests and outgoing responses, a dict per record: the method,
    the path, its route mask (`url_mask`, `masked_request`) and the status code of the response.

    For POST, PUT, PATCH requests, the request body is logged as `request_data`. For all responses, the response
    body is logged as `response_data`. A JSON body of at most `max_body_log_size` bytes is logged parsed, anything
    else as its content type and size (see `format_body`). A response that outgrows the limit is not kept in
    memory, only measured, so a stream is safe to log; a request body is read whole before the application gets
    it. OPTIONS requests are not logged.

    Important: implemented as pure ASGI middleware (not BaseHTTPMiddleware) to avoid breaking context-dependent
    connection scoping.
    """

    def __init__(self, app: ASGIApp, max_body_log_size: int = DEFAULT_MAX_BODY_LOG_SIZE) -> None:
        self.app = app
        self.max_body_log_size = max_body_log_size
        self.url_mask_resolver = UrlMaskResolver(app)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        http_method: str = scope.get('method', '')

        if scope['type'] != 'http' or http_method == 'OPTIONS':
            await self.app(scope, receive, send)
            return

        url_path: str = scope.get('path', '')
        url_mask = self.url_mask_resolver.resolve(url_path)

        message_template = f'{{log_type}} {http_method} {url_path}'
        base_log: dict = {
            'http_method': http_method,
            'url_path': url_path,
            'url_mask': url_mask,
            'masked_request': f'{http_method} {url_mask}',
        }

        request_body, receive = await self._observe_request_data(http_method, receive)
        request_content_type = self._get_content_type(scope.get('headers', []))
        logger.info(
            self._get_log(LogType.REQUEST, base_log, message_template, request_body, len(request_body), request_content_type)
        )

        try:
            response_body, response_size, status_code, response_content_type = await self._observe_response_data(
                scope, receive, send
            )
        except Exception:
            logger.exception(self._get_log(LogType.RESPONSE, base_log, message_template, status_code=SERVER_ERROR_STATUS_CODE))
            raise
        logger.info(
            self._get_log(
                LogType.RESPONSE,
                base_log,
                message_template,
                response_body,
                response_size,
                response_content_type,
                status_code=status_code,
            )
        )

    def _get_log(
        self,
        log_type: LogType,
        base_log: dict,
        message_template: str,
        body: bytes = b'',
        body_size: int = 0,
        content_type: str | None = None,
        **kwargs: Any,
    ) -> dict:
        log: dict = {**base_log, 'message': message_template.format(log_type=log_type), 'log_type': log_type, **kwargs}
        if body_size:
            log[log_type.data_field] = format_body(body, content_type, max_size=self.max_body_log_size, size=body_size)
        return log

    @staticmethod
    def _get_content_type(headers: Iterable[tuple[bytes, bytes]]) -> str | None:
        for name, value in headers:
            if name.lower() == b'content-type':
                return value.decode('latin-1')
        return None

    @staticmethod
    async def _observe_request_data(http_method: str, receive: Receive) -> tuple[bytes, Receive]:
        if http_method not in METHODS_WITH_BODY:
            return b'', receive

        body_parts: list[bytes] = []
        while True:
            message = await receive()
            body_parts.append(message.get('body', b''))
            if not message.get('more_body', False):
                break

        body = b''.join(body_parts)
        body_sent = False

        async def receive_wrapper() -> Message:
            nonlocal body_sent
            if not body_sent:
                body_sent = True
                return {'type': 'http.request', 'body': body, 'more_body': False}
            return await receive()

        return body, receive_wrapper

    async def _observe_response_data(
        self, scope: Scope, receive: Receive, send: Send
    ) -> tuple[bytes, int, int | None, str | None]:
        status_code: int | None = None
        content_type: str | None = None
        size = 0
        body_parts: list[bytes] = []

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code, content_type, size
            if message['type'] == 'http.response.start':
                status_code = message.get('status')
                content_type = self._get_content_type(message.get('headers', []))
            elif message['type'] == 'http.response.body':
                chunk = message.get('body', b'')
                size += len(chunk)
                # A body past the limit is logged by its size only: keep nothing of it
                if size <= self.max_body_log_size:
                    body_parts.append(chunk)
                else:
                    body_parts.clear()
            await send(message)

        await self.app(scope, receive, send_wrapper)
        return b''.join(body_parts), size, status_code, content_type


__all__ = ('LogType', 'RequestResponseLoggingMiddleware')
