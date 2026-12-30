"""Shared validation for submitted values."""
from datetime import date

from scoring import number


def clean(value, maximum, required=False):
    if not isinstance(value, str) or len(value.strip()) > maximum or (required and not value.strip()):
        raise ValueError(f'Enter text of up to {maximum} characters.')
    return value.strip()


def option(value, choices):
    if value not in choices:
        raise ValueError('Choose a listed option.')
    return value


def optional(value, low, high, integer=False):
    if value in ('', None):
        return None
    result = number(value, low, high)
    if integer and not result.is_integer():
        raise ValueError('Enter a whole number.')
    return int(result) if integer else result


def calendar_date(value, earliest, latest):
    try:
        day = date.fromisoformat(value)
    except (TypeError, ValueError):
        raise ValueError('Enter a valid date.') from None
    if not earliest <= day <= latest:
        raise ValueError(f'Enter a date from {long_date(earliest)} to {long_date(latest)}.')
    return day.isoformat()


def long_date(day):
    return f'{day:%b} {day.day}, {day.year}'
