from ddutils.scoped_registry import ScopedRegistry
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send


class LogPropertiesManagerMiddleware:
    """
    Pure ASGI middleware that enters the scope of the log properties registry for the duration of each HTTP
    request: the properties are created on enter, with the request headers as `headers`, and removed when the
    request is complete. Inside the request they are what `log_properties_registry.get()` returns, for a log
    formatter or `SentryTagsMiddleware` to read.

    Important: implemented as pure ASGI middleware (not BaseHTTPMiddleware) to avoid breaking context-dependent
    connection scoping.
    """

    def __init__(self, app: ASGIApp, log_properties_registry: ScopedRegistry) -> None:
        self.app = app
        self.log_properties_registry = log_properties_registry

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope['type'] != 'http':
            await self.app(scope, receive, send)
            return

        headers = dict(Headers(scope=scope).items())
        async with self.log_properties_registry.scope(headers=headers):
            await self.app(scope, receive, send)


__all__ = ('LogPropertiesManagerMiddleware',)
