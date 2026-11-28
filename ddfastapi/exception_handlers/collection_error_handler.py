from dddesign.structure.domains.errors import CollectionError
from starlette.requests import Request
from starlette.responses import JSONResponse

from ddfastapi.exception_handlers.response import build_collection_error_response


async def handle_collection_error(request: Request, exc: CollectionError) -> JSONResponse:  # noqa: ARG001
    return build_collection_error_response(exc)


__all__ = ('handle_collection_error',)
