class AppError(Exception):
    """An error with a message meant for the UI (in Spanish) and an HTTP status."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


class NotFound(AppError):
    def __init__(self, message: str = "No encontrado"):
        super().__init__(message, 404)
