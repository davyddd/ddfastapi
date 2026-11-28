from fastapi.exceptions import RequestValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse

from ddfastapi.exception_handlers.response import build_errors_response, build_external_error

VALIDATION_STATUS_CODE = 400


async def handle_request_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:  # noqa: ARG001
    """
    One error per invalid field, all with status 400. `field_name` is the location of the field without its
    source (`body`, `query`, `path`), joined with dots: `items.0.price`.
    """
    errors = []
    for error in exc.errors():
        field_name = '.'.join(str(item) for item in error['loc'][1:]) or None
        errors.append(build_external_error(error['msg'], VALIDATION_STATUS_CODE, field_name))
    return build_errors_response(*errors)


__all__ = ('handle_request_validation_error',)
