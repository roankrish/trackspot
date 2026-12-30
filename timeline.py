"""Contact history between a program and its applicants.

Coach and athlete views use separate queries. The athlete functions never read
coach_notes and select only shared entries, so private text cannot reach them.
"""
from collections import defaultdict
from datetime import date, timedelta
import json
import time

from fields import calendar_date, clean, option


KINDS = ('call', 'message', 'meet', 'visit')
EARLIEST = date(2000, 1, 1)
OPEN_VISITS = ('Proposed', 'Confirmed')


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS contact_events (
          id INTEGER PRIMARY KEY, athlete INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          coach INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          kind TEXT NOT NULL, date TEXT NOT NULL, summary TEXT NOT NULL,
          shared INTEGER NOT NULL DEFAULT 0, visit_status TEXT, proposed_by TEXT, created INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS contact_events_pair ON contact_events(coach, athlete, date);
        CREATE INDEX IF NOT EXISTS contact_events_athlete ON contact_events(athlete, coach, date);
        CREATE TABLE IF NOT EXISTS coach_notes (
          id INTEGER PRIMARY KEY, athlete INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          coach INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
          body TEXT NOT NULL, created INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS coach_notes_pair ON coach_notes(coach, athlete);
    """)


def application(db, coach, athlete):
    return db.execute('SELECT created FROM submissions WHERE coach = ? AND athlete = ?', (coach, athlete)).fetchone()


def require_application(db, coach, athlete):
    if application(db, coach, athlete) is None:
        raise ValueError('This timeline is unavailable.')


def threads(applications, events, viewer):
    """Summarize each conversation from rows the viewer may already see."""
    by_person = defaultdict(list)
    for event in events:
        by_person[event['person']].append(event)
    items = []
    for row in applications:
        entries = by_person[row['id']]
        active = [entry for entry in entries if entry['visit_status'] in (None, *OPEN_VISITS)]
        last = max(active, key=lambda entry: (entry['date'], entry['id']), default=None)
        applied = row['created'][:10]
        latest = {'date': applied, 'kind': 'application'}
        if last is not None and last['date'] >= applied:
            latest = {'date': last['date'], 'kind': last['kind']}
        items.append({'id': row['id'], 'name': json.loads(row['data'])['name'], 'count': len(entries) + 1, 'last': latest,
                      'visit_waiting': any(waiting_on(entry, viewer) for entry in entries)})
    return sorted(items, key=lambda item: (item['last']['date'], item['id']), reverse=True)


def waiting_on(entry, viewer):
    return entry['visit_status'] == 'Proposed' and entry['proposed_by'] != viewer


def timeline_entries(rows, created, viewer):
    entries = [{**dict(row), 'can_respond': waiting_on(row, viewer), 'can_cancel': row['visit_status'] in OPEN_VISITS
                and not waiting_on(row, viewer)} for row in rows]
    entries.append({'id': None, 'kind': 'application', 'date': created[:10], 'summary': '', 'visit_status': None,
                    'can_respond': False, 'can_cancel': False})
    return sorted(entries, key=lambda entry: (entry['date'], entry['id'] or 0), reverse=True)


def coach_threads(db, coach):
    people = db.execute('SELECT s.athlete id, s.created, u.data FROM submissions s JOIN users u ON u.id = s.athlete '
                        'WHERE s.coach = ?', (coach,)).fetchall()
    events = db.execute('SELECT id, athlete person, kind, date, visit_status, proposed_by FROM contact_events '
                        'WHERE coach = ?', (coach,))
    return threads(people, events, 'coach')


def coach_timeline(db, coach, athlete):
    applied = application(db, coach, athlete)
    if applied is None:
        return None
    person = db.execute('SELECT data FROM users WHERE id = ?', (athlete,)).fetchone()
    rows = db.execute('SELECT id, kind, date, summary, shared, visit_status, proposed_by FROM contact_events '
                      'WHERE coach = ? AND athlete = ?', (coach, athlete))
    notes = db.execute('SELECT id, body, created FROM coach_notes WHERE coach = ? AND athlete = ? ORDER BY id DESC',
                       (coach, athlete))
    return {'id': athlete, 'name': json.loads(person['data'])['name'],
            'entries': timeline_entries(rows, applied['created'], 'coach'), 'notes': [dict(note) for note in notes]}


def athlete_threads(db, athlete):
    people = db.execute('SELECT s.coach id, s.created, u.data FROM submissions s JOIN users u ON u.id = s.coach '
                        'WHERE s.athlete = ?', (athlete,)).fetchall()
    events = db.execute('SELECT id, coach person, kind, date, visit_status, proposed_by FROM contact_events '
                        'WHERE athlete = ? AND shared = 1', (athlete,))
    return threads(people, events, 'athlete')


def athlete_timeline(db, athlete, coach):
    applied = application(db, coach, athlete)
    if applied is None:
        return None
    program = db.execute('SELECT data FROM users WHERE id = ?', (coach,)).fetchone()
    rows = db.execute('SELECT id, kind, date, summary, visit_status, proposed_by FROM contact_events '
                      'WHERE athlete = ? AND coach = ? AND shared = 1', (athlete, coach))
    return {'id': coach, 'name': json.loads(program['data'])['name'],
            'entries': timeline_entries(rows, applied['created'], 'athlete')}


def add_visit(db, coach, athlete, proposed_by, data, today):
    require_application(db, coach, athlete)
    day = calendar_date(data['date'], today, today + timedelta(days=730))
    summary = clean(data.get('summary', ''), 1000)
    if db.execute("SELECT 1 FROM contact_events WHERE coach = ? AND athlete = ? AND visit_status = 'Proposed'",
                  (coach, athlete)).fetchone():
        raise ValueError('A proposed visit is already waiting for a reply.')
    # Both sides see visits because the other side has to confirm them.
    db.execute('INSERT INTO contact_events (athlete, coach, kind, date, summary, shared, visit_status, proposed_by, created) '
               "VALUES (?, ?, 'visit', ?, ?, 1, 'Proposed', ?, ?)",
               (athlete, coach, day, summary, proposed_by, int(time.time())))


def coach_action(db, coach, action, data, today=None):
    today = today or date.today()
    if action == 'timeline-add':
        kind, athlete = option(data['kind'], KINDS), data['id']
        if kind == 'visit':
            add_visit(db, coach, athlete, 'coach', data, today)
            return
        require_application(db, coach, athlete)
        latest = today + timedelta(days=730 if kind == 'meet' else 0)
        db.execute('INSERT INTO contact_events (athlete, coach, kind, date, summary, shared, created) VALUES (?, ?, ?, ?, ?, ?, ?)',
                   (athlete, coach, kind, calendar_date(data['date'], EARLIEST, latest),
                    clean(data['summary'], 1000, True), data.get('shared') is True, int(time.time())))
        return
    if action == 'note-add':
        require_application(db, coach, data['id'])
        db.execute('INSERT INTO coach_notes (athlete, coach, body, created) VALUES (?, ?, ?, ?)',
                   (data['id'], coach, clean(data['body'], 3000, True), int(time.time())))
        return
    if action == 'timeline-share':
        cursor = db.execute("UPDATE contact_events SET shared = ? WHERE id = ? AND coach = ? AND kind <> 'visit'",
                            (data['shared'] is True, data['entry'], coach))
    elif action == 'timeline-delete':
        cursor = db.execute("DELETE FROM contact_events WHERE id = ? AND coach = ? AND kind <> 'visit'", (data['entry'], coach))
    else:
        cursor = db.execute('DELETE FROM coach_notes WHERE id = ? AND coach = ?', (data['entry'], coach))
    if not cursor.rowcount:
        raise ValueError('This item is unavailable.')


def respond(db, user, role, action, data):
    """Confirm, decline, or cancel a visit. Only the side that did not propose it can answer."""
    column = 'coach' if role == 'coach' else 'athlete'
    if action == 'visit-respond':
        cursor = db.execute(f"UPDATE contact_events SET visit_status = ? WHERE id = ? AND {column} = ? "
                            "AND visit_status = 'Proposed' AND proposed_by <> ?",
                            (option(data['response'], ('Confirmed', 'Declined')), data['entry'], user, role))
    else:
        cursor = db.execute(f"UPDATE contact_events SET visit_status = 'Canceled' WHERE id = ? AND {column} = ? "
                            "AND (visit_status = 'Confirmed' OR (visit_status = 'Proposed' AND proposed_by = ?))",
                            (data['entry'], user, role))
    if not cursor.rowcount:
        raise ValueError('This visit is unavailable or was already answered.')
