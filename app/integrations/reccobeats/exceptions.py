from __future__ import annotations

from app.integrations.errors import IntegrationError, IntegrationNotFound, IntegrationUnavailable


class ReccoBeatsError(IntegrationError):
    pass


class ReccoBeatsUnavailable(ReccoBeatsError, IntegrationUnavailable):
    pass


class ReccoBeatsNotFound(ReccoBeatsError, IntegrationNotFound):
    pass
