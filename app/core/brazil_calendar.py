import calendar
from datetime import UTC, date, datetime, timedelta
from functools import lru_cache


def calculate_easter_sunday(year: int) -> date:
    a = year % 19
    b = year // 100
    c = year % 100
    d = b // 4
    e = b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i = c // 4
    k = c % 4
    ell = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * ell) // 451
    month = (h + ell - 7 * m + 114) // 31
    day = ((h + ell - 7 * m + 114) % 31) + 1
    return date(year, month, day)


@lru_cache(maxsize=64)
def get_brazil_national_holidays(year: int) -> frozenset[date]:
    easter = calculate_easter_sunday(year)
    good_friday = easter - timedelta(days=2)
    holidays = {
        date(year, 1, 1),    # Confraternização Universal
        good_friday,         # Sexta-feira Santa
        date(year, 4, 21),   # Tiradentes
        date(year, 5, 1),    # Dia do Trabalho
        date(year, 9, 7),    # Independência do Brasil
        date(year, 10, 12),  # Nossa Senhora Aparecida
        date(year, 11, 2),   # Finados
        date(year, 11, 15),  # Proclamação da República
        date(year, 12, 25),  # Natal
    }
    if year >= 2024:
        holidays.add(date(year, 11, 20))  # Dia da Consciência Negra
    return frozenset(holidays)


def clamp_date(year: int, month: int, day: int) -> date:
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(day, last_day))


def add_months(first_of_month: date, months: int) -> date:
    total_months = (first_of_month.year * 12 + (first_of_month.month - 1)) + months
    year, zero_based_month = divmod(total_months, 12)
    return date(year, zero_based_month + 1, 1)


def parse_reference_month(month_str: str | None) -> date:
    if month_str is None:
        today = datetime.now(UTC).date()
        return date(today.year, today.month, 1)
    year_str, month_part = month_str.split("-")
    return date(int(year_str), int(month_part), 1)


def format_reference_month(reference_month: date) -> str:
    return f"{reference_month.year:04d}-{reference_month.month:02d}"


def build_occurred_at_for_month(reference_month: date, fallback_day: int) -> datetime:
    now = datetime.now(UTC)
    if now.year == reference_month.year and now.month == reference_month.month:
        return now
    target = clamp_date(reference_month.year, reference_month.month, fallback_day)
    return datetime(target.year, target.month, target.day, 12, 0, tzinfo=UTC)


def calculate_payday(
    year: int,
    month: int,
    *,
    payday_rule: str,
    payday_value: int | None,
    business_days_mode: str = "mon_fri",
    consider_national_holidays: bool = True,
) -> date:
    if payday_rule == "fixed_day":
        if payday_value is None:
            msg = "payday_value é obrigatório para fixed_day."
            raise ValueError(msg)
        return clamp_date(year, month, payday_value)

    max_weekday = 4 if business_days_mode == "mon_fri" else 5
    holidays = (
        get_brazil_national_holidays(year)
        if consider_national_holidays
        else frozenset()
    )
    days_in_month = calendar.monthrange(year, month)[1]
    business_days = [
        date(year, month, day)
        for day in range(1, days_in_month + 1)
        if date(year, month, day).weekday() <= max_weekday
        and date(year, month, day) not in holidays
    ]

    if payday_rule == "last_business_day":
        return business_days[-1]

    if payday_rule == "nth_business_day":
        if payday_value is None or payday_value < 1:
            msg = "payday_value deve ser >= 1 para nth_business_day."
            raise ValueError(msg)
        index = min(payday_value, len(business_days)) - 1
        return business_days[index]

    msg = f"Regra de pagamento inválida: {payday_rule}"
    raise ValueError(msg)