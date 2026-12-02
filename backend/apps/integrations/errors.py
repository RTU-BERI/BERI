"""Safe errors shared with P1 and the HTTP boundary; never provider text."""

_MESSAGES = {
    "invalid_input": (400, "Проверьте переданные данные."),
    "not_found": (404, "Сохранённая организация не найдена."),
    "permission_denied": (403, "Доступ разрешён только активному клиенту."),
    "rate_limited": (429, "Превышен лимит запросов. Повторите позже."),
    "upstream_unavailable": (503, "Внешний сервис временно недоступен."),
}


class IntegrationError(Exception):
    def __init__(self, code):
        self.code = code
        self.status, self.detail = _MESSAGES[code]
        super().__init__(self.detail)
