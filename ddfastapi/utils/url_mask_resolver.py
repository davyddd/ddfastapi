import re
from collections.abc import Sequence
from typing import Any

from fastapi.routing import iter_route_contexts
from starlette.routing import BaseRoute
from starlette.types import ASGIApp


class _TrieNode:
    __slots__ = ('children', 'dynamic_child', 'mask')

    def __init__(self) -> None:
        self.children: dict[str, _TrieNode] = {}
        self.dynamic_child: tuple[str, _TrieNode] | None = None
        self.mask: str | None = None


class UrlMaskResolver:
    """
    The route a URL path belongs to, as a mask: `/users/42/orders/7` is `/users/<user_id>/orders/<order_id>`.
    Built once from the routes of the application, it resolves a path without running the router, so a
    middleware can name the route before the request reaches it. A path no route matches is returned as is.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._root = _TrieNode()
        # FastAPI keeps included routers nested in `routes`; the route contexts carry the full path of each route
        for route_context in iter_route_contexts(self._find_routes(app)):
            if route_context.path is None:
                continue
            url_mask = re.sub(r'\{(\w+)\}', r'<\1>', route_context.path)
            self._insert(route_context.path, url_mask)

    def _insert(self, path: str, url_mask: str) -> None:
        node = self._root
        for segment in path.strip('/').split('/'):
            if segment.startswith('{') and segment.endswith('}'):
                dynamic_child = node.dynamic_child or (segment[1:-1], _TrieNode())
                node.dynamic_child = dynamic_child
                node = dynamic_child[1]
            else:
                if segment not in node.children:
                    node.children[segment] = _TrieNode()
                node = node.children[segment]
        node.mask = url_mask

    @staticmethod
    def _find_routes(app: ASGIApp) -> Sequence[BaseRoute]:
        # The application is wrapped in its middlewares: walk down to the one that holds the routes
        current: Any = app
        while current:
            if hasattr(current, 'routes'):
                return current.routes  # ty: ignore[invalid-return-type]
            current = getattr(current, 'app', None)
        return []

    def resolve(self, url_path: str) -> str:
        node = self._root
        for segment in url_path.strip('/').split('/'):
            if segment in node.children:
                node = node.children[segment]
            elif node.dynamic_child is not None:
                node = node.dynamic_child[1]
            else:
                return url_path
        return node.mask or url_path


__all__ = ('UrlMaskResolver',)
