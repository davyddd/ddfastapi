import json

DEFAULT_MAX_BODY_LOG_SIZE = 1_048_576  # 1 MB

JSON_MEDIA_TYPE = 'application/json'
JSON_MEDIA_TYPE_SUFFIX = '+json'


def _get_media_type(content_type: str | None) -> str | None:
    if content_type is None:
        return None
    return content_type.split(';', 1)[0].strip().lower()


def _parse_json(body: bytes) -> dict | None:
    try:
        parsed = json.loads(body.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return None
    match parsed:
        case dict():
            return parsed
        case list():
            return {'items': parsed}
        case _:
            return {'raw': parsed}


def format_body(
    body: bytes, content_type: str | None, max_size: int = DEFAULT_MAX_BODY_LOG_SIZE, size: int | None = None
) -> dict:
    """
    A body as an object for a log record: the parsed JSON for a JSON body of at most `max_size` bytes (a list
    under `items`, a scalar under `raw`), and `{'content_type': ..., 'size': ...}` for everything else. Always an
    object, so the field can be mapped as one (`flattened` in Elasticsearch).

    `size` is the size of the whole body when `body` holds only a part of it, or nothing: a body that outgrew
    `max_size` is not kept.
    """
    size = len(body) if size is None else size
    media_type = _get_media_type(content_type)
    is_json = media_type is not None and (media_type == JSON_MEDIA_TYPE or media_type.endswith(JSON_MEDIA_TYPE_SUFFIX))
    if is_json and size <= max_size and (parsed := _parse_json(body)) is not None:
        return parsed
    return {'content_type': media_type, 'size': size}


__all__ = ('DEFAULT_MAX_BODY_LOG_SIZE', 'format_body')
