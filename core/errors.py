"""One error type for every expected failure. The API turns it into JSON."""


class AppError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def not_found(what: str) -> AppError:
    # The same answer for "does not exist" and "belongs to someone else".
    return AppError(404, "NOT_FOUND", f"{what} not found.")
