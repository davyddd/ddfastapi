import asyncio
from typing import Any
from unittest import IsolatedAsyncioTestCase

from fastapi import FastAPI

from ddfastapi.middlewares import LogPropertiesManagerMiddleware
from tests.asgi import call
from tests.middlewares.log_properties import build_registry


class TestLogPropertiesManagerMiddleware(IsolatedAsyncioTestCase):
    def setUp(self):
        self.registry = build_registry()
        self.seen: list[Any] = []
        self.app = FastAPI()
        self.app.add_middleware(LogPropertiesManagerMiddleware, log_properties_registry=self.registry)  # type: ignore[arg-type]

        @self.app.get('/')
        async def index(delay: float = 0) -> dict:
            await asyncio.sleep(delay)
            self.seen.append(self.registry.get())
            return {}

    async def test_properties_live_for_the_request_with_its_headers(self):
        # Act
        response = await call(self.app, 'GET', '/', headers={'Host': 'api.example.com', 'X-Forwarded-For': '10.0.0.1'})

        # Assert: created from the headers, gone when the request is over
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.seen), 1)
        self.assertEqual(self.seen[0].headers.domain, 'api.example.com')
        self.assertEqual(self.seen[0].headers.ip_address, '10.0.0.1')
        self.assertEqual(self.registry.registry, {})

    async def test_every_request_has_its_own_properties(self):
        # Act
        await asyncio.gather(
            call(self.app, 'GET', '/?delay=0.02', headers={'Host': 'first'}),
            call(self.app, 'GET', '/', headers={'Host': 'second'}),
        )

        # Assert
        self.assertEqual([properties.headers.domain for properties in self.seen], ['second', 'first'])
        self.assertIsNot(self.seen[0], self.seen[1])
        self.assertEqual(self.registry.registry, {})

    async def test_properties_are_removed_when_the_request_fails(self):
        # Arrange
        @self.app.get('/failure')
        async def failure() -> None:
            raise RuntimeError('boom')

        # Act
        with self.assertRaisesRegex(RuntimeError, 'boom'):
            await call(self.app, 'GET', '/failure')

        # Assert
        self.assertEqual(self.registry.registry, {})

    async def test_anything_but_http_passes_through(self):
        # Arrange
        scopes = []

        async def inner(scope, receive, send) -> None:  # noqa: ARG001
            scopes.append((scope['type'], dict(self.registry.registry)))

        middleware = LogPropertiesManagerMiddleware(inner, log_properties_registry=self.registry)

        # Act
        await call(middleware, 'GET', '/', scope_type='websocket')

        # Assert: no properties were created
        self.assertEqual(scopes, [('websocket', {})])
