from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse

from ddfastapi.exception_handlers.response import build_errors_response, build_external_error


async def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:  # noqa: ARG001
    """
    Takes Starlette's `HTTPException`, which FastAPI's own subclasses: registered for the Starlette class, it
    also answers the 404 and 405 the router raises.
    """
    return build_errors_response(build_external_error(exc.detail, exc.status_code))


__all__ = ('handle_http_exception',)
