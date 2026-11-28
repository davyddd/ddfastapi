import asyncio
from unittest import IsolatedAsyncioTestCase
from unittest.mock import MagicMock, call as mock_call, patch

from ddutils.scoped_registry import ScopedRegistry
from fastapi import FastAPI

from ddfastapi.middlewares import LogPropertiesManagerMiddleware, SentryTagsMiddleware
from tests.asgi import call
from tests.middlewares.log_properties import LogProperties, build_registry

GET_CURRENT_SCOPE = 'ddfastapi.middlewares.sentry_tags.sentry_sdk.get_current_scope'


async def inner_app(scope, receive, send) -> None: ...


class TestSentryTagsMiddleware(IsolatedAsyncioTestCase):
    def setUp(self):
        self.registry = build_registry()
        self.app = FastAPI()
        # The last added runs first: the manager creates the properties, the tags read them
        self.app.add_middleware(SentryTagsMiddleware, log_properties_registry=self.registry)  # type: ignore[arg-type]
        self.app.add_middleware(LogPropertiesManagerMiddleware, log_properties_registry=self.registry)  # type: ignore[arg-type]

        @self.app.get('/')
        async def index() -> dict:
            return {}

    async def test_properties_become_tags_of_the_sentry_scope(self):
        # Arrange
        sentry_scope = MagicMock()

        # Act
        with patch(GET_CURRENT_SCOPE, return_value=sentry_scope):
            response = await call(self.app, 'GET', '/', headers={'Host': 'api.example.com'})

        # Assert: nested fields are flattened, `None` is left out
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            sentry_scope.set_tag.call_args_list,
            [mock_call('request_id', 'request-1'), mock_call('headers.domain', 'api.example.com')],
        )

    async def test_tags_reach_the_real_sentry_scope(self):
        # Arrange
        import sentry_sdk

        tags = {}

        @self.app.get('/tags')
        async def read_tags() -> dict:
            scope = sentry_sdk.get_current_scope()
            tags.update(getattr(scope, '_tags', {}))
            return {}

        # Act
        await call(self.app, 'GET', '/tags', headers={'Host': 'api.example.com'})

        # Assert
        self.assertEqual(tags.get('request_id'), 'request-1')
        self.assertEqual(tags.get('headers.domain'), 'api.example.com')

    async def test_no_properties_no_tags(self):
        # Arrange: a registry scoped to the task, with nothing set in it
        registry = ScopedRegistry[LogProperties](create_func=LogProperties, scope_func=asyncio.current_task)
        middleware = SentryTagsMiddleware(inner_app, log_properties_registry=registry)
        sentry_scope = MagicMock()

        # Act
        with patch(GET_CURRENT_SCOPE, return_value=sentry_scope):
            await call(middleware, 'GET', '/')

        # Assert
        sentry_scope.set_tag.assert_not_called()

    async def test_anything_but_http_passes_through(self):
        # Arrange
        middleware = SentryTagsMiddleware(inner_app, log_properties_registry=self.registry)

        # Act & Assert: the registry is not read, outside of a scope it would raise
        with patch(GET_CURRENT_SCOPE) as get_current_scope:
            await call(middleware, 'GET', '/', scope_type='lifespan')
        get_current_scope.assert_not_called()

    def test_registry_of_a_model_is_required(self):
        # Arrange
        registry = ScopedRegistry[dict](create_func=dict, scope_func=asyncio.current_task)

        # Act & Assert
        with self.assertRaisesRegex(TypeError, 'Expected ScopedRegistry\\[BaseModel\\]'):
            SentryTagsMiddleware(inner_app, log_properties_registry=registry)
