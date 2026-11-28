from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from fastapi import APIRouter, FastAPI, WebSocket
from parameterized import parameterized
from starlette.applications import Starlette
from starlette.middleware.errors import ServerErrorMiddleware

from ddfastapi.utils.url_mask_resolver import UrlMaskResolver


def build_app() -> FastAPI:
    app = FastAPI()
    api = APIRouter(prefix='/api/v1')
    users = APIRouter(prefix='/users')

    @users.get('/')
    async def user_list() -> None: ...

    @users.get('/me')
    async def user_me() -> None: ...

    @users.get('/{user_id}')
    async def user_detail(user_id: int) -> None: ...

    @users.get('/{user_id}/orders/{order_id}')
    async def user_order(user_id: int, order_id: int) -> None: ...

    @app.get('/health')
    async def health() -> None: ...

    @app.websocket('/ws/{room_id}')
    async def room(websocket: WebSocket, room_id: int) -> None: ...

    api.include_router(users)
    app.include_router(api)
    app.mount('/static', Starlette())
    return app


class TestUrlMaskResolver(TestCase):
    def setUp(self):
        self.resolver = UrlMaskResolver(build_app())

    @parameterized.expand(
        [
            ('static', '/health', '/health'),
            ('nested_static', '/api/v1/users/', '/api/v1/users/'),
            ('dynamic', '/api/v1/users/42', '/api/v1/users/<user_id>'),
            ('two_dynamic', '/api/v1/users/42/orders/7', '/api/v1/users/<user_id>/orders/<order_id>'),
            ('static_beats_dynamic', '/api/v1/users/me', '/api/v1/users/me'),
            ('trailing_slash', '/api/v1/users/42/', '/api/v1/users/<user_id>'),
            ('websocket', '/ws/7', '/ws/<room_id>'),
        ]
    )
    def test_path_is_resolved_to_the_mask_of_its_route(self, _name, path, mask):
        # Act & Assert
        self.assertEqual(self.resolver.resolve(path), mask)

    @parameterized.expand(
        [
            ('unknown', '/nowhere'),
            ('deeper_than_any_route', '/api/v1/users/42/orders/7/items'),
            ('prefix_of_a_route', '/api/v1'),
            ('root', '/'),
            ('under_a_mount', '/static/app.css'),
        ]
    )
    def test_path_without_a_route_is_returned_as_is(self, _name, path):
        # Act & Assert
        self.assertEqual(self.resolver.resolve(path), path)

    def test_routes_are_found_under_the_middlewares(self):
        # Arrange
        wrapped = ServerErrorMiddleware(app=ServerErrorMiddleware(app=build_app()))

        # Act & Assert
        self.assertEqual(UrlMaskResolver(wrapped).resolve('/api/v1/users/42'), '/api/v1/users/<user_id>')

    def test_route_without_a_path_is_skipped(self):
        # Arrange
        contexts = [SimpleNamespace(path=None), SimpleNamespace(path='/items/{item_id}')]

        # Act
        with patch('ddfastapi.utils.url_mask_resolver.iter_route_contexts', return_value=contexts):
            resolver = UrlMaskResolver(FastAPI())

        # Assert
        self.assertEqual(resolver.resolve('/items/5'), '/items/<item_id>')

    def test_application_without_routes_resolves_nothing(self):
        # Arrange
        async def bare_app(scope, receive, send) -> None: ...

        # Act & Assert
        self.assertEqual(UrlMaskResolver(bare_app).resolve('/api/v1/users/42'), '/api/v1/users/42')
