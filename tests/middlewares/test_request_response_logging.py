import json
import logging
from collections.abc import AsyncIterator
from typing import Any, cast
from unittest import IsolatedAsyncioTestCase

from fastapi import FastAPI, Response as FastAPIResponse
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel

from ddfastapi.middlewares import RequestResponseLoggingMiddleware
from tests.asgi import Response, call

LOGGER = 'ddfastapi.middlewares.request_response_logging'
LIMIT = 64


class Order(BaseModel):
    name: str
    amount: int


def build_app(max_body_log_size: int = LIMIT) -> FastAPI:
    app = FastAPI()
    app.add_middleware(RequestResponseLoggingMiddleware, max_body_log_size=max_body_log_size)  # type: ignore[arg-type]

    @app.get('/users/{user_id}')
    async def user(user_id: int) -> dict:
        return {'user_id': user_id}

    @app.post('/orders')
    async def create_order(order: Order) -> Order:
        return order

    @app.get('/list')
    async def items() -> list[int]:
        return [1, 2]

    @app.get('/text')
    async def text() -> PlainTextResponse:
        return PlainTextResponse('hello')

    @app.delete('/users/{user_id}', status_code=204)
    async def delete_user(user_id: int) -> FastAPIResponse:  # noqa: ARG001
        return FastAPIResponse(status_code=204)

    @app.get('/stream')
    async def stream(chunks: int) -> StreamingResponse:
        async def body() -> AsyncIterator[bytes]:
            for _ in range(chunks):
                yield b'0123456789'

        return StreamingResponse(body(), media_type='application/octet-stream')

    @app.post('/orders/export')
    async def export_orders(order: Order) -> StreamingResponse:
        async def body() -> AsyncIterator[bytes]:
            yield order.name.encode()

        return StreamingResponse(body(), media_type='text/csv')

    @app.get('/failure')
    async def failure() -> None:
        raise RuntimeError('boom')

    return app


class TestRequestResponseLoggingMiddleware(IsolatedAsyncioTestCase):
    def setUp(self):
        self.app = build_app()

    async def call(self, method: str, path: str, **kwargs: Any) -> tuple[Response, list[dict]]:
        """The response and the two log records of the request, as the dicts that were logged."""
        with self.assertLogs(LOGGER, level=logging.INFO) as captured:
            response = await call(self.app, method, path, **kwargs)
        return response, [cast('dict', record.msg) for record in captured.records]

    async def test_request_and_response_are_logged_with_the_route_mask(self):
        # Act
        response, (request_log, response_log) = await self.call('GET', '/users/42')

        # Assert
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            request_log,
            {
                'message': 'REQUEST GET /users/42',
                'log_type': 'REQUEST',
                'http_method': 'GET',
                'url_path': '/users/42',
                'url_mask': '/users/<user_id>',
                'masked_request': 'GET /users/<user_id>',
            },
        )
        self.assertEqual(
            response_log,
            {
                'message': 'RESPONSE GET /users/42',
                'log_type': 'RESPONSE',
                'http_method': 'GET',
                'url_path': '/users/42',
                'url_mask': '/users/<user_id>',
                'masked_request': 'GET /users/<user_id>',
                'status_code': 200,
                'response_data': {'user_id': 42},
            },
        )

    async def test_request_body_is_logged_and_still_reaches_the_application(self):
        # Arrange
        order = {'name': 'book', 'amount': 2}

        # Act
        response, (request_log, response_log) = await self.call('POST', '/orders', json_body=order)

        # Assert
        self.assertEqual((response.status_code, response.json()), (200, order))
        self.assertEqual(request_log['request_data'], order)
        self.assertEqual(response_log['response_data'], order)

    async def test_request_body_that_arrives_in_chunks_is_put_together(self):
        # Act
        response, (request_log, _) = await self.call(
            'POST',
            '/orders',
            chunks=[b'{"name": "bo', b'ok", "amo', b'unt": 2}'],
            headers={'Content-Type': 'application/json'},
        )

        # Assert
        self.assertEqual(response.json(), {'name': 'book', 'amount': 2})
        self.assertEqual(request_log['request_data'], {'name': 'book', 'amount': 2})

    async def test_application_that_keeps_listening_after_the_body_gets_the_rest(self):
        # Act: a streamed answer waits for the client to disconnect, past the replayed body
        response, (request_log, response_log) = await self.call(
            'POST', '/orders/export', json_body={'name': 'book', 'amount': 2}
        )

        # Assert
        self.assertEqual((response.status_code, response.body), (200, b'book'))
        self.assertEqual(request_log['request_data'], {'name': 'book', 'amount': 2})
        self.assertEqual(response_log['response_data'], {'content_type': 'text/csv', 'size': 4})

    async def test_request_without_a_body_has_no_request_data(self):
        # Act
        _, (get_log, _) = await self.call('GET', '/users/42')
        _, (post_log, _) = await self.call('POST', '/orders')

        # Assert
        self.assertNotIn('request_data', get_log)
        self.assertNotIn('request_data', post_log)

    async def test_body_that_is_not_an_object_is_wrapped(self):
        # Act
        _, (_, list_log) = await self.call('GET', '/list')
        _, (_, text_log) = await self.call('GET', '/text')

        # Assert
        self.assertEqual(list_log['response_data'], {'items': [1, 2]})
        self.assertEqual(text_log['response_data'], {'content_type': 'text/plain', 'size': 5})

    async def test_response_without_a_body_has_no_response_data(self):
        # Act
        response, (_, response_log) = await self.call('DELETE', '/users/42')

        # Assert
        self.assertEqual((response.status_code, response_log['status_code']), (204, 204))
        self.assertNotIn('response_data', response_log)

    async def test_body_over_the_limit_is_logged_by_its_size(self):
        # Arrange
        order = {'name': 'x' * LIMIT, 'amount': 2}

        # Act
        response, (request_log, response_log) = await self.call('POST', '/orders', json_body=order)

        # Assert: both ways the body is intact, only the log is short
        self.assertEqual(response.json(), order)
        request_size = len(json.dumps(order).encode())
        self.assertGreater(request_size, LIMIT)
        self.assertEqual(request_log['request_data'], {'content_type': 'application/json', 'size': request_size})
        self.assertEqual(response_log['response_data'], {'content_type': 'application/json', 'size': len(response.body)})

    async def test_stream_is_passed_on_chunk_by_chunk_and_measured(self):
        # Act
        short, (_, short_log) = await self.call('GET', '/stream?chunks=3')
        long, (_, long_log) = await self.call('GET', '/stream?chunks=500')

        # Assert: the client gets every chunk, the log gets the size
        self.assertEqual((len(short.body), len(long.body)), (30, 5000))
        self.assertGreater(len(long.chunks), 400)
        self.assertEqual(short_log['response_data'], {'content_type': 'application/octet-stream', 'size': 30})
        self.assertEqual(long_log['response_data'], {'content_type': 'application/octet-stream', 'size': 5000})

    async def test_unknown_path_is_logged_as_is(self):
        # Act
        response, (request_log, response_log) = await self.call('GET', '/nowhere')

        # Assert
        self.assertEqual(response.status_code, 404)
        self.assertEqual((request_log['url_mask'], request_log['masked_request']), ('/nowhere', 'GET /nowhere'))
        self.assertEqual(response_log['status_code'], 404)

    async def test_failure_is_logged_as_a_500_and_raised(self):
        # Act
        with self.assertLogs(LOGGER, level=logging.INFO) as captured, self.assertRaisesRegex(RuntimeError, 'boom'):
            await call(self.app, 'GET', '/failure')

        # Assert
        request_record, response_record = captured.records
        request_log, response_log = cast('dict', request_record.msg), cast('dict', response_record.msg)
        self.assertEqual((request_log['log_type'], request_record.levelno), ('REQUEST', logging.INFO))
        self.assertEqual((response_log['log_type'], response_log['status_code']), ('RESPONSE', 500))
        self.assertEqual(response_record.levelno, logging.ERROR)
        self.assertIsNotNone(response_record.exc_info)

    async def test_options_and_anything_but_http_are_not_logged(self):
        # Act & Assert
        with self.assertNoLogs(LOGGER, level=logging.INFO):
            await call(self.app, 'OPTIONS', '/users/42')
            await call(RequestResponseLoggingMiddleware(_bare_app), 'GET', '/', scope_type='websocket')

    async def test_default_limit_is_one_megabyte(self):
        # Act & Assert
        self.assertEqual(RequestResponseLoggingMiddleware(_bare_app).max_body_log_size, 1024 * 1024)


async def _bare_app(scope, receive, send) -> None: ...
