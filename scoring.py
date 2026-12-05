"""Recruiting estimates, independent of account and HTTP handling."""
import csv
import math
from collections import defaultdict

LEVELS = ('NCAA DI', 'NCAA DII', 'NCAA DIII', 'NAIA', 'NJCAA')
CATEGORIES = ('Women', 'Men')
TRACK_SEASONS = ('indoor', 'outdoor')
EVENTS = dict.fromkeys(('55m', '60m', '100m', '200m', '300m', '400m', '500m', '600m',
    '800m', '1000m', '1500m', '1600m', 'Mile', '3000m', '3200m', '2 Mile', '5000m',
    '10000m', '55m Hurdles', '60m Hurdles', '100m Hurdles', '110m Hurdles',
    '300m Hurdles', '400m Hurdles', '2000m Steeplechase', '3000m Steeplechase'), 'seconds')
EVENTS.update(dict.fromkeys(('High Jump', 'Pole Vault', 'Long Jump', 'Triple Jump',
    'Shot Put', 'Discus', 'Hammer', 'Weight Throw', 'Javelin'), 'meters'))
EVENTS.update(dict.fromkeys(('Pentathlon', 'Heptathlon', 'Decathlon'), 'points'))


DISCIPLINES = {
    'Sprints': ('55m', '60m', '100m', '200m', '300m', '400m', '500m'),
    'Middle distance': ('600m', '800m', '1000m', '1500m', '1600m', 'Mile'),
    'Distance': ('3000m', '3200m', '2 Mile', '5000m', '10000m', '2000m Steeplechase',
                 '3000m Steeplechase'),
    'Hurdles': ('55m Hurdles', '60m Hurdles', '100m Hurdles', '110m Hurdles',
                '300m Hurdles', '400m Hurdles'),
    'Jumps': ('High Jump', 'Pole Vault', 'Long Jump', 'Triple Jump'),
    'Throws': ('Shot Put', 'Discus', 'Hammer', 'Weight Throw', 'Javelin'),
    'Combined events': ('Pentathlon', 'Heptathlon', 'Decathlon'),
}


def disciplines(marks):
    return [label for label, events in DISCIPLINES.items() if any(event in marks for event in events)]


def best_marks(profile):
    marks = dict(profile['marks'])
    for seasonal in profile.get('seasonal_marks', {}).values():
        for event, value in seasonal.items():
            best = min if EVENTS[event] == 'seconds' else max
            marks[event] = best(marks.get(event, value), value)
    return marks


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
    for event, value in best_marks(profile).items():
        cohort = cohorts.get((level, profile['category'], event))
        if cohort:
            lower_is_better = EVENTS[event] == 'seconds'
            beaten = sum(value < other if lower_is_better else value > other for other in cohort)
            ties = cohort.count(value)
            percentiles.append((beaten + ties / 2) * 100 / len(cohort))
    athletic = round(max(percentiles)) if percentiles else None
    academic = academic_index(profile)
    overall = None if athletic is None or academic is None else round(.7 * athletic + .3 * academic)
    return {'athletic': athletic, 'academic': academic, 'overall': overall}

def academic_index(profile):
    gpa, sat, act = (profile.get(key) for key in ('gpa', 'sat', 'act'))
    tests = [score for score in (sat / 16 if sat is not None else None,
                                 act * 100 / 36 if act is not None else None) if score is not None]
    return None if gpa is None else round(
        gpa * 25 if not tests else gpa * 25 * 2 / 3 + max(tests) / 3)


def standards_by_category(program):
    if 'standards' in program:
        return program['standards']
    return {program['category']: {key: program[key] for key in ('events', 'scores', 'margin')}}


def program_for_category(program, category):
    standards = standards_by_category(program).get(category)
    if standards is None:
        return None
    return {**program, **standards, 'category': category}


def program_fit(profile, program, *, score_enabled=True):
    """Screen against coach standards and calculate the recruit score when enabled."""
    if profile['category'] != program['category']:
        return None, 'Needs review'

    gaps = []
    minimum = program['scores'].get('academic')
    if minimum is not None:
        academic = academic_index(profile)
        gaps.append(None if academic is None else minimum - academic)

    if program['events']:
        event_gaps = []
        marks = best_marks(profile)
        for event, cutoff in program['events'].items():
            value = marks.get(event)
            if value is not None:
                shortfall = value - cutoff if EVENTS[event] == 'seconds' else cutoff - value
                event_gaps.append(round(100 * shortfall / cutoff, 9))
        gaps.append(min(event_gaps, default=None))

    known_gaps = [max(0, gap) for gap in gaps if gap is not None]
    complete = bool(gaps) and len(known_gaps) == len(gaps)
    recruit_score = 100 - min(100, max(known_gaps)) if complete and score_enabled else None

    fit_minimum = program['scores'].get('overall') if score_enabled else None
    screening_gaps = gaps.copy()
    if fit_minimum is not None:
        screening_gaps.append(None if recruit_score is None else fit_minimum - recruit_score)
    margin = program['margin']
    if any(gap is not None and gap > 0 and gap >= margin for gap in screening_gaps):
        status = 'Not currently viable'
    elif not complete or any(gap is None or gap > 0 for gap in screening_gaps):
        status = 'Needs review'
    else:
        status = 'Meets standards'
    return round(recruit_score, 1) if recruit_score is not None else None, status
