"""Dated results and the rules that describe an athlete's progression."""
from collections import defaultdict
from datetime import date

from fields import calendar_date, clean, long_date, option
from scoring import EVENTS, TRACK_SEASONS, mark


NOTABLE_PERCENT = 2
EARLIEST = date(1990, 1, 1)
VERTICAL = ('High Jump', 'Pole Vault')


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS athlete_results (
          id INTEGER PRIMARY KEY, athlete INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          event TEXT NOT NULL, season TEXT NOT NULL, mark REAL NOT NULL, date TEXT NOT NULL, meet TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS athlete_results_athlete ON athlete_results(athlete, event, season, date);
    """)


def lower_is_better(event):
    return EVENTS[event] == 'seconds'


def improvement(event, before, after):
    """Return how much better a mark became. Negative values are worse."""
    return round(before - after if lower_is_better(event) else after - before, 4)


def save(db, athlete, data, today=None):
    event = option(data['event'], EVENTS)
    values = (event, option(data['season'], TRACK_SEASONS), mark(data['mark'], EVENTS[event]),
              calendar_date(data['date'], EARLIEST, today or date.today()), clean(data.get('meet', ''), 120))
    if data.get('id') is None:
        db.execute('INSERT INTO athlete_results (event, season, mark, date, meet, athlete) VALUES (?, ?, ?, ?, ?, ?)',
                   (*values, athlete))
    elif not db.execute('UPDATE athlete_results SET event = ?, season = ?, mark = ?, date = ?, meet = ? '
                        'WHERE athlete = ? AND id = ?', (*values, athlete, data['id'])).rowcount:
        raise ValueError('This result is unavailable.')


def delete(db, athlete, result):
    if not db.execute('DELETE FROM athlete_results WHERE athlete = ? AND id = ?', (athlete, result)).rowcount:
        raise ValueError('This result is unavailable.')


def load(db, athlete):
    return [dict(row) for row in db.execute(
        'SELECT id, event, season, mark, date, meet FROM athlete_results WHERE athlete = ? ORDER BY date, id', (athlete,))]


def beats_listed(result, profile):
    # Older PRs were saved without an indoor or outdoor label.
    listed = profile.get('seasonal_marks', {}).get(result['season'], {}).get(
        result['event'], profile.get('marks', {}).get(result['event']))
    return listed is None or improvement(result['event'], listed, result['mark']) > 0


def new_prs(results, profile):
    """Return the ids worth offering as PRs: each event and season's best result, if it beats the listed PR."""
    best = {}
    for result in results:
        key = result['event'], result['season']
        if key not in best or improvement(result['event'], best[key]['mark'], result['mark']) > 0:
            best[key] = result
    return {result['id'] for result in best.values() if beats_listed(result, profile)}


def format_mark(event, value):
    unit = EVENTS[event]
    if unit == 'seconds':
        # Round first so 59.996 displays as 1:00.00.
        value = round(value, 2)
        if value >= 60:
            return f'{int(value // 60)}:{value % 60:05.2f}'
        return f'{value:.2f} s'
    return f'{value:g} m' if unit == 'meters' else f'{value:g} points'


def format_gap(event, amount):
    amount = abs(amount)
    text = f'{amount:.2f}'.rstrip('0').rstrip('.') if amount >= .005 else f'{amount:.4f}'.rstrip('0')
    return text + {'seconds': 's', 'meters': ' m', 'points': ' points'}[EVENTS[event]]


def comparison(event, change):
    if EVENTS[event] == 'seconds':
        return 'faster' if change > 0 else 'slower'
    if EVENTS[event] == 'points' or event in VERTICAL:
        return 'higher' if change > 0 else 'lower'
    return 'farther' if change > 0 else 'shorter'


def event_phrase(event):
    return 'the ' + event.lower()


def season_year(season, day):
    # An indoor season that starts in the fall belongs to the next calendar year.
    return day.year + (season == 'indoor' and day.month >= 8)


def summarize(event, season, points, listed, today):
    if len(points) < 2:
        return {'headline': 'Not enough results for a trend',
                'details': [{'kind': 'info', 'text': 'Add at least two dated results to compare them.'}]}

    better = min if lower_is_better(event) else max
    years = defaultdict(list)
    for point in points:
        years[point['year']].append(point)
    latest_year = max(years)
    current = years[latest_year]
    when = 'this season' if latest_year == season_year(season, today) else f'in the {latest_year} {season} season'
    current_best = better(point['mark'] for point in current)
    gained = improvement(event, current[0]['mark'], current_best)
    phrase = event_phrase(event)
    details = []

    if len(current) == 1:
        headline = f'One result in {phrase} {when}: {format_mark(event, current_best)}'
    elif gained > 0:
        headline = f'{"Dropped" if lower_is_better(event) else "Added"} {format_gap(event, gained)} in {phrase} {when}'
    else:
        headline = f'No improvement on the {format_mark(event, current[0]["mark"])} opener in {phrase} {when}'

    best = better(points, key=lambda point: point['mark'])
    details.append({'kind': 'pr', 'text': f'Best dated mark is {format_mark(event, best["mark"])} on '
                    f'{long_date(date.fromisoformat(best["date"]))}' + (f' at {best["meet"]}' if best['meet'] else '') + '.'})
    earlier = [year for year in years if year < latest_year]
    if earlier:
        previous = better(point['mark'] for point in years[max(earlier)])
        change = improvement(event, previous, current_best)
        details.append({'kind': 'up' if change > 0 else 'down' if change < 0 else 'info',
                        'text': f'Season best matches {max(earlier)}.' if not change else
                        f'Season best is {format_gap(event, change)} {comparison(event, change)} than in {max(earlier)}.'})
    notable = [point for point in current if point['notable']]
    if notable:
        biggest = max(notable, key=lambda point: abs(point['percent']))
        details.append({'kind': 'up' if biggest['change'] > 0 else 'down',
                        'text': f'Biggest change: {abs(biggest["percent"]):.1f}% {comparison(event, biggest["change"])} on '
                        f'{long_date(date.fromisoformat(biggest["date"]))}.'})
    if listed is not None and improvement(event, best['mark'], listed) > 0:
        details.append({'kind': 'info', 'text': f'The listed PR of {format_mark(event, listed)} has no dated result.'})
    return {'headline': headline, 'details': details}


def build(results, profile, today=None):
    """Group results by event and season, then mark PRs and notable changes."""
    today = today or date.today()
    groups = defaultdict(list)
    for result in results:
        groups[result['event'], result['season']].append(result)
    series = []
    for (event, season), group in groups.items():
        points, best, previous = [], None, None
        for result in sorted(group, key=lambda item: (item['date'], item['id'])):
            value = result['mark']
            change = None if previous is None else improvement(event, previous, value)
            percent = None if change is None else round(100 * change / previous, 2)
            points.append({
                'date': result['date'], 'mark': value, 'meet': result['meet'],
                'year': season_year(season, date.fromisoformat(result['date'])),
                'pr': best is not None and improvement(event, best, value) > 0,
                'change': change, 'percent': percent,
                'notable': percent is not None and abs(percent) >= NOTABLE_PERCENT,
            })
            if best is None or improvement(event, best, value) > 0:
                best = value
            previous = value
        listed = profile.get('seasonal_marks', {}).get(season, {}).get(event)
        series.append({'event': event, 'season': season, 'lower_is_better': lower_is_better(event), 'points': points,
                       'summary': summarize(event, season, points, listed, today)})
    return sorted(series, key=lambda item: (-len(item['points']), item['event'], item['season']))
