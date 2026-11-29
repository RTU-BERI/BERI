"""Расчёт стоимости по сохранённой ставке без Django и обращения к БД."""

from datetime import UTC, datetime
from decimal import Context, Decimal, ROUND_HALF_UP, localcontext


CENT = Decimal("0.01")
# Совпадает с NUMERIC(12,2) Rental; импорт модели связал бы чистый расчёт с Django.
MAX_AMOUNT = Decimal("9999999999.99")


def calculate_rental_cost(
    started_at: datetime, ended_at: datetime, hourly_rate: Decimal
) -> Decimal:
    """Вернуть стоимость в рублях: точное время, минимум 1.00, HALF_UP до копеек.

    Время должно быть timezone-aware, окончание не раньше начала. Ставка —
    конечный положительный Decimal до MAX_AMOUNT, без дробных копеек.
    Недопустимые аргументы и превышение лимита после округления дают ValueError.
    Вызывающий сервис передаёт Rental.hourly_rate_applied и сохраняет результат.
    """
    if not isinstance(started_at, datetime) or not isinstance(ended_at, datetime):
        raise ValueError("Rental timestamps must be timezone-aware datetimes.")
    try:
        if started_at.utcoffset() is None or ended_at.utcoffset() is None:
            raise ValueError("Rental timestamps must be timezone-aware datetimes.")
        # UTC нужен и для разных смещений, и для повторяющегося часа при смене DST.
        started_utc = started_at.astimezone(UTC)
        ended_utc = ended_at.astimezone(UTC)
    except (OverflowError, TypeError) as error:
        raise ValueError("Rental timestamps must be representable in UTC.") from error
    if ended_utc < started_utc:
        raise ValueError("Rental end must not precede its start.")
    if (
        not isinstance(hourly_rate, Decimal)
        or not hourly_rate.is_finite()
        or not Decimal("0") < hourly_rate <= MAX_AMOUNT
    ):
        raise ValueError("Hourly rate must be a finite positive Decimal within the limit.")

    duration = ended_utc - started_utc
    # total_seconds() вернул бы float и мог потерять микросекунды длинной аренды.
    microseconds = (
        (duration.days * 86_400 + duration.seconds) * 1_000_000
        + duration.microseconds
    )
    # 40 знаков покрывают произведение ставки NUMERIC(12,2) на весь диапазон datetime.
    with localcontext(Context(prec=40, rounding=ROUND_HALF_UP)):
        if hourly_rate != hourly_rate.quantize(CENT):
            raise ValueError("Hourly rate must not contain fractional kopecks.")
        amount = hourly_rate * Decimal(microseconds) / Decimal(3_600_000_000)
        amount = max(Decimal("1.00"), amount).quantize(CENT, rounding=ROUND_HALF_UP)
        # Проверяется сохраняемая сумма: небольшое превышение до округления допустимо.
        if amount > MAX_AMOUNT:
            raise ValueError("Rounded rental cost exceeds the monetary limit.")
        return amount
