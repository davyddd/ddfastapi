from dddesign.structure.domains.errors import BaseError
from starlette.requests import Request
from starlette.responses import JSONResponse

from ddfastapi.exception_handlers.response import build_errors_response


async def handle_base_error(request: Request, exc: BaseError) -> JSONResponse:  # noqa: ARG001
    return build_errors_response(exc)


__all__ = ('handle_base_error',)
