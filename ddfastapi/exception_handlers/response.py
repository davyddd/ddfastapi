import json
from typing import Any

from dddesign.components.domains.dto import Errors
from dddesign.structure.domains.errors import BaseError, CollectionError
from starlette.responses import JSONResponse


def build_external_error(message: Any, status_code: int, field_name: str | None = None) -> BaseError:
    """
    A `BaseError` for a message that comes from outside the application: an `HTTPException` detail, a validation
    message. `BaseError` reads `{name}` in its message as a placeholder to fill, so the text is set as is after
    the error is built; a detail that is not a string is dumped to JSON.
    """
    error = BaseError(message='error', status_code=status_code, field_name=field_name)
    error.message = message if isinstance(message, str) else json.dumps(message, default=str)
    return error


def build_errors_response(*errors: BaseError) -> JSONResponse:
    """The `Errors` body of the given errors, with the status code `Errors` derives from them."""
    collection_error = CollectionError()
    for error in errors:
        collection_error.add(error)
    return build_collection_error_response(collection_error)


def build_collection_error_response(collection_error: CollectionError) -> JSONResponse:
    errors = Errors.factory(collection_error)
    return JSONResponse(status_code=errors.status_code, content=errors.model_dump())


__all__ = ('build_collection_error_response', 'build_errors_response', 'build_external_error')
