"""API-facing errors.

Provider exceptions stay inside the provider layer. These types are the only
errors the HTTP layer turns into a response body.
"""

from __future__ import annotations


class GatewayError(Exception):
    def __init__(self, message: str, *, code: str, status_code: int, error_type: str) -> None:
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code
        self.error_type = error_type


class AuthenticationError(GatewayError):
    def __init__(self, message: str = "Invalid or missing API key") -> None:
        super().__init__(
            message,
            code="unauthorized",
            status_code=401,
            error_type="authentication_error",
        )


class BadRequestError(GatewayError):
    def __init__(self, message: str, *, code: str = "bad_request") -> None:
        super().__init__(
            message,
            code=code,
            status_code=400,
            error_type="invalid_request_error",
        )


class PayloadTooLargeError(GatewayError):
    def __init__(self, message: str = "Request body exceeds the configured limit") -> None:
        super().__init__(
            message,
            code="payload_too_large",
            status_code=413,
            error_type="invalid_request_error",
        )


class UpstreamUnavailable(GatewayError):
    def __init__(self, message: str = "Every configured provider failed") -> None:
        super().__init__(
            message,
            code="upstream_unavailable",
            status_code=502,
            error_type="provider_error",
        )


class GatewayTimeout(GatewayError):
    def __init__(self, message: str = "The request timed out") -> None:
        super().__init__(
            message,
            code="timeout",
            status_code=504,
            error_type="timeout_error",
        )


class NotReadyError(GatewayError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="not_ready", status_code=503, error_type="availability_error")


class NotFoundError(GatewayError):
    def __init__(self, message: str) -> None:
        super().__init__(message, code="not_found", status_code=404, error_type="invalid_request_error")
