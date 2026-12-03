"""Anything raised as ApiError becomes a clean JSON error message for the browser."""


class ApiError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.message = message
        self.status = status
