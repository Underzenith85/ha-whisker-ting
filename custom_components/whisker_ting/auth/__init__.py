"""Cognito authentication support for the Whisker Ting integration."""

from .client import (
    AuthenticationError,
    AuthenticationUnavailableError,
    WhiskerAuth,
    _cognito_error_code,
)
from .srp import CognitoSRP

__all__ = [
    "AuthenticationError",
    "AuthenticationUnavailableError",
    "CognitoSRP",
    "WhiskerAuth",
    "_cognito_error_code",
]
