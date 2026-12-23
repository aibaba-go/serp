from typing import Any


class DomainError(Exception):
    status = 422

    def __init__(self, code: str, message: str, *, field: str | None = None, details: Any = None, status: int | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.field = field
        self.details = details
        if status:
            self.status = status

    def body(self) -> dict:
        error = {'code': self.code, 'message': self.message}
        if self.field:
            error['field'] = self.field
        if self.details is not None:
            error['details'] = self.details
        return {'error': error}


class NotFound(DomainError):
    status = 404

    def __init__(self, entity: str, ident: Any = None):
        super().__init__('not_found', f'{entity} not found', details={'entity': entity, 'id': str(ident) if ident is not None else None})


class Forbidden(DomainError):
    status = 403

    def __init__(self, permission: str, message: str = 'Permission denied'):
        super().__init__('forbidden', message, details={'permission': permission})


class Unauthenticated(DomainError):
    status = 401

    def __init__(self, message: str = 'Authentication required'):
        super().__init__('unauthenticated', message)


class Conflict(DomainError):
    status = 409


class InvalidState(DomainError):
    status = 409

    def __init__(self, message: str, *, details: Any = None):
        super().__init__('invalid_state', message, details=details)


def require(condition: bool, code: str, message: str, *, field: str | None = None, details: Any = None) -> None:
    if not condition:
        raise DomainError(code, message, field=field, details=details)
