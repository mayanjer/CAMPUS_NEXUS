from typing import NoReturn

from django.core.exceptions import NON_FIELD_ERRORS
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import status
from rest_framework.exceptions import APIException, ErrorDetail, ValidationError
from rest_framework.serializers import as_serializer_error
from rest_framework.settings import api_settings


class AdminConflict(APIException):
    """409 for a request that is valid but clashes with the row's current state."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "conflict"

    def __init__(self, detail: str, code: str = "conflict"):
        self.detail = {"detail": ErrorDetail(detail, code), "code": ErrorDetail(code, code)}


def raise_validation_error(exc: DjangoValidationError) -> NoReturn:
    """Re-raise a model ValidationError as a 400 in the API's error format."""
    errors = as_serializer_error(exc)
    if NON_FIELD_ERRORS in errors:
        errors[api_settings.NON_FIELD_ERRORS_KEY] = errors.pop(NON_FIELD_ERRORS)
    raise ValidationError(errors) from exc
