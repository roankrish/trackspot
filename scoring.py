"""Recruiting estimates, independent of account and HTTP handling."""
import csv
import math
from collections import defaultdict

LEVELS = ('NCAA DI', 'NCAA DII', 'NCAA DIII', 'NAIA', 'NJCAA')
CATEGORIES = ('Women', 'Men')
EVENTS = dict.fromkeys(('55m', '60m', '100m', '200m', '300m', '400m', '500m', '600m',
    '800m', '1000m', '1500m', '1600m', 'Mile', '3000m', '3200m', '2 Mile', '5000m',
    '10000m', '55m Hurdles', '60m Hurdles', '100m Hurdles', '110m Hurdles',
    '300m Hurdles', '400m Hurdles', '2000m Steeplechase', '3000m Steeplechase'), 'seconds')
EVENTS.update(dict.fromkeys(('High Jump', 'Pole Vault', 'Long Jump', 'Triple Jump',
    'Shot Put', 'Discus', 'Hammer', 'Weight Throw', 'Javelin'), 'meters'))
EVENTS.update(dict.fromkeys(('Pentathlon', 'Heptathlon', 'Decathlon'), 'points'))


def number(value, low, high):
    if isinstance(value, bool):
        raise ValueError('Enter a number.')
    try:
        result = float(value)
    except (ValueError, TypeError):
        raise ValueError('Enter a number.') from None
    if not math.isfinite(result) or not low <= result <= high:
        raise ValueError(f'Enter a value between {low:g} and {high:g}.')
    return result


def mark(value, unit):
    parts = str(value).split(':')
    if len(parts) == 2 and unit == 'seconds':
        minutes = number(parts[0], 0, 120)
        if not minutes.is_integer():
            raise ValueError('Enter whole minutes before the colon.')
        value = minutes * 60 + number(parts[1], 0, 59.999)
    limit = {'seconds': 7200, 'meters': 150, 'points': 20000}[unit]
    return number(value, 0.01, limit)


def load_cohorts(path):
    cohorts = defaultdict(list)
    with open(path, newline='', encoding='utf-8-sig') as file:
        for row in csv.DictReader(file):
            level, category, event = (row[key] for key in ('level', 'category', 'event'))
            if level not in LEVELS or category not in CATEGORIES or event not in EVENTS:
                raise ValueError(f'Invalid benchmark cohort: {level}, {category}, {event}')
            cohorts[level, category, event].append(mark(row['mark'], EVENTS[event]))
    return {key: values for key, values in cohorts.items() if len(values) >= 20}


def scores(profile, level, cohorts):
    percentiles = []
    for event, value in profile['marks'].items():
        cohort = cohorts.get((level, profile['category'], event))
        if cohort:
            lower_is_better = EVENTS[event] == 'seconds'
            beaten = sum(value < other if lower_is_better else value > other for other in cohort)
            ties = cohort.count(value)
            percentiles.append((beaten + ties / 2) * 100 / len(cohort))
    athletic = round(max(percentiles)) if percentiles else None
    gpa, sat, act = (profile.get(key) for key in ('gpa', 'sat', 'act'))
    tests = [score for score in (sat / 16 if sat is not None else None,
                                 act * 100 / 36 if act is not None else None) if score is not None]
    academic = None if gpa is None else round(
        gpa * 25 if not tests else gpa * 25 * 2 / 3 + max(tests) / 3)
    overall = None if athletic is None or academic is None else round(.7 * athletic + .3 * academic)
    return {'athletic': athletic, 'academic': academic, 'overall': overall}


def screen(profile, program, score):
    checks = []
    for key, minimum in program['scores'].items():
        value = score[key]
        checks.append(None if value is None else minimum - value)
    for event, cutoff in program['events'].items():
        value = profile['marks'].get(event)
        if profile['category'] != program['category'] or value is None:
            checks.append(None)
        else:
            difference = value - cutoff if EVENTS[event] == 'seconds' else cutoff - value
            checks.append(100 * difference / cutoff)
    if profile['category'] != program['category']:
        return 'Needs review'
    if any(gap is not None and gap > 0 and gap >= program['margin'] for gap in checks):
        return 'Not currently viable'
    if not checks or any(gap is None or gap > 0 for gap in checks):
        return 'Needs review'
    return 'Meets standards'
