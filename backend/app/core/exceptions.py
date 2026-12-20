from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError


class NexusError(Exception):
    """Base application exception."""

    def __init__(
        self,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        code: str = "nexus_error",
    ):
        self.message = message
        self.status_code = status_code
        self.code = code
        super().__init__(message)


class BadRequestError(NexusError):
    def __init__(self, message: str):
        super().__init__(
            message=message,
            status_code=status.HTTP_400_BAD_REQUEST,
            code="bad_request",
        )


class NotFoundError(NexusError):
    def __init__(self, resource: str, identifier: str):
        super().__init__(
            message=f"{resource} not found: {identifier}",
            status_code=status.HTTP_404_NOT_FOUND,
            code="not_found",
        )


class ConflictError(NexusError):
    def __init__(self, message: str):
        super().__init__(message=message, status_code=status.HTTP_409_CONFLICT, code="conflict")


class UnauthorizedError(NexusError):
    def __init__(self, message: str = "Authentication required"):
        super().__init__(
            message=message,
            status_code=status.HTTP_401_UNAUTHORIZED,
            code="unauthorized",
        )


class PrivacyViolationError(NexusError):
    def __init__(self, message: str = "Operation blocked by local_only privacy mode"):
        super().__init__(
            message=message,
            status_code=status.HTTP_403_FORBIDDEN,
            code="privacy_violation",
        )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(NexusError)
    async def nexus_error_handler(_: Request, exc: NexusError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message}},
        )

    @app.exception_handler(IntegrityError)
    async def integrity_error_handler(_: Request, _exc: IntegrityError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={
                "error": {
                    "code": "integrity_conflict",
                    "message": "Database constraint violation",
                }
            },
        )
