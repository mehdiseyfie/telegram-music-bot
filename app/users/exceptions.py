from app.exceptions import AppError


class UserNotFoundError(AppError):
    key = "errors.user_not_found"
