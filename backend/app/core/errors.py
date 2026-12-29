"""Domain errors. Services raise these; one handler turns them into a consistent JSON response."""


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str, *, code: str | None = None, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details
        if code:
            self.code = code


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class ConflictError(AppError):
    status_code = 409
    code = "conflict"


class UnauthorizedError(AppError):
    status_code = 401
    code = "unauthorized"


class ForbiddenError(AppError):
    status_code = 403
    code = "forbidden"


class ValidationFailedError(AppError):
    status_code = 422
    code = "invalid_input"


class PayloadTooLargeError(AppError):
    status_code = 413
    code = "file_too_large"


class RateLimitedError(AppError):
    status_code = 429
    code = "rate_limited"


class ServiceUnavailableError(AppError):
    status_code = 503
    code = "service_unavailable"


class ProviderError(ServiceUnavailableError):
    """An AI provider failed. `message` is safe to show.

    `retryable` says whether trying again can help, and `retry_after` how many seconds the provider asked
    to be left alone. `timed_out` means it accepted the request and never finished: repeating that at once
    would double a wait that was already too long.
    """

    code = "ai_unavailable"

    def __init__(
        self,
        message: str,
        *,
        retryable: bool = True,
        retry_after: float | None = None,
        timed_out: bool = False,
    ):
        super().__init__(message)
        self.retryable = retryable
        self.retry_after = retry_after
        self.timed_out = timed_out


class InvalidOutputError(ProviderError):
    """The model replied, but not in the requested structure. Asking again often works."""

    def __init__(self) -> None:
        super().__init__("The AI model returned an incomplete result. Try again.")
