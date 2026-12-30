"""Match programs to an athlete's answers and explain every decision."""
from fields import clean, option, optional
from progression import format_mark, improvement
from scoring import EVENTS, academic_index, mark, number, program_for_category


def posted_standards(program, category):
    """Return what a coach chose to publish, or None. The recruit score minimum is never included."""
    if program.get('publish_standards') is not True:
        return None
    standards = program_for_category(program, category)
    if standards is None:
        return {'events': {}, 'academic': None}
    return {'events': standards['events'], 'academic': standards['scores'].get('academic')}


def text_list(value):
    if not isinstance(value, list) or len(value) > 100:
        raise ValueError('Choose a listed option.')
    return [clean(item, 100, True) for item in value]


def read_answers(data):
    marks = data.get('marks') or {}
    return {
        'events': [option(event, EVENTS) for event in text_list(data.get('events') or [])],
        'marks': {option(event, EVENTS): mark(value, EVENTS[event]) for event, value in marks.items()},
        'reach': number(data.get('reach') or 0, 0, 10),
        'divisions': text_list(data.get('divisions') or []),
        'regions': text_list(data.get('regions') or []),
        'gpa': optional(data.get('gpa'), 0, 4),
        'sat': optional(data.get('sat'), 400, 1600, True),
        'act': optional(data.get('act'), 1, 36, True),
    }


def compare_mark(event, value, cutoff, reach):
    shortfall = round(-100 * improvement(event, cutoff, value) / cutoff, 4)
    yours, theirs = format_mark(event, value), format_mark(event, cutoff)
    if shortfall <= 0:
        text = f'Your {event} mark of {yours} meets the {theirs} cutoff'
    elif shortfall <= reach:
        text = f'Your {event} mark of {yours} is within {reach:g}% of the {theirs} cutoff'
    else:
        text = f'Your {event} mark of {yours} is {shortfall:.1f}% away from the {theirs} cutoff'
    return shortfall, text


def evaluate(program, category, answers):
    """Each reason is True for a match, False for a mismatch, and None when the program gives no answer."""
    reasons = []

    def reason(question, matches, text):
        reasons.append({'question': question, 'matches': matches, 'text': text})

    if answers['divisions']:
        reason('division', program['level'] in answers['divisions'], f'Division: {program["level"]}')
    if answers['regions']:
        region = program.get('region') or None
        reason('location', None if region is None else region in answers['regions'],
               f'Region: {region or "not listed"}')

    index = academic_index(answers)
    if answers['events'] or answers['marks'] or index is not None:
        standards = posted_standards(program, category)
        if standards is None:
            reason('standards', None, 'Standards not published')
        elif not standards['events'] and standards['academic'] is None:
            reason('standards', None, f'No standards posted for {category}’s events')
        else:
            cutoffs = standards['events']
            chosen = answers['events'] or list(answers['marks'])
            shared = [event for event in chosen if event in cutoffs]
            if not cutoffs:
                if chosen:
                    reason('events', None, 'No event cutoffs posted')
            elif answers['events']:
                reason('events', bool(shared), 'Lists cutoffs for ' + ', '.join(shared or cutoffs))
            elif not shared and chosen:
                reason('events', None, 'No cutoffs posted for your events')
            compared = [compare_mark(event, answers['marks'][event], cutoffs[event], answers['reach'])
                        for event in shared if event in answers['marks']]
            if compared:
                shortfall, text = min(compared)
                reason('marks', shortfall <= answers['reach'], text)
            if index is not None:
                minimum = standards['academic']
                if minimum is None:
                    reason('academics', None, 'No academic minimum posted')
                else:
                    reason('academics', index >= minimum,
                           f'Your academic index of {index} {"meets" if index >= minimum else "is below"} the {minimum:g} minimum')
    return {'match': all(item['matches'] is not False for item in reasons), 'reasons': reasons}
