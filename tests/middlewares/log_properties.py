from typing import Any

from ddutils.scoped_registry import ScopedRegistry, execution_scope
from pydantic import BaseModel, Field


class Headers(BaseModel):
    domain: str | None = Field(None, alias='host')
    ip_address: str | None = Field(None, alias='x-forwarded-for')


class LogProperties(BaseModel):
    request_id: str = 'request-1'
    headers: Headers | None = None


async def create_log_properties(**kwargs: Any) -> LogProperties:
    return LogProperties.model_validate(kwargs)


def build_registry() -> ScopedRegistry[LogProperties]:
    """A registry scoped to one execution, the way an application declares the one of its log properties."""
    return ScopedRegistry[LogProperties](create_func=create_log_properties, scope_func=execution_scope('log_properties'))
