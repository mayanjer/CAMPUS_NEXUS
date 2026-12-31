"""Request parsers that answer malformed bodies with 400 instead of a server error."""

import json

from rest_framework.exceptions import ParseError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser


class Utf8BodyMixin:
    """Ignore the charset the client names: it can select a codec that is not a text encoding."""

    def parse(self, stream, media_type=None, parser_context=None):
        return super().parse(stream, media_type, {**(parser_context or {}), "encoding": "utf-8"})


class AdminJSONParser(Utf8BodyMixin, JSONParser):
    """Also reject excessive nesting, overflowing numbers (1e999) and lone surrogates."""

    def parse(self, stream, media_type=None, parser_context=None):
        try:
            data = super().parse(stream, media_type, parser_context)
            json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        except (RecursionError, ValueError) as exc:
            raise ParseError("JSON parse error - the body holds values that cannot be processed.") from exc
        return data


class AdminFormParser(Utf8BodyMixin, FormParser):
    pass


class AdminMultiPartParser(Utf8BodyMixin, MultiPartParser):
    pass


ADMIN_PARSER_CLASSES = (AdminJSONParser, AdminFormParser, AdminMultiPartParser)
