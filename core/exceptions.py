class ApplicationError(Exception):
    """
    Base exception for application-level errors.
    """

    status_code: int = 500
    error_code: str = "APPLICATION_ERROR"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message

class AuthenticationError(ApplicationError):
    """
    Raised when authentication is required or
    authentication credentials are invalid.
    """

    status_code = 401
    error_code = "AUTHENTICATION_REQUIRED"


class AuthorizationError(ApplicationError):
    """
    Raised when an authenticated user does not have
    permission to perform an operation.
    """

    status_code = 403
    error_code = "FORBIDDEN"
    

class NotFoundError(ApplicationError):
    """
    Raised when a requested resource does not exist.
    """

    status_code = 404
    error_code = "NOT_FOUND"


class ConflictError(ApplicationError):
    """
    Raised when a request conflicts with existing data
    or the current application state.
    """

    status_code = 409
    error_code = "CONFLICT"


class BusinessRuleError(ApplicationError):
    """
    Raised when a request violates an application rule.
    """

    status_code = 400
    error_code = "BUSINESS_RULE_VIOLATION"

class EmailDeliveryError(ApplicationError):
    """
    Raised when an application email could not be delivered.
    """

    status_code = 503
    error_code = "EMAIL_DELIVERY_FAILED"