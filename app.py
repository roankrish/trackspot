"""Local Recruit Tracker server. Start with python3 app.py --demo."""
import argparse
from contextlib import closing
from datetime import date
from getpass import getpass
import hashlib
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import sqlite3
import time
from urllib.parse import urlsplit

from scoring import (
    CATEGORIES, DISCIPLINES, EVENTS, LEVELS, academic_index, disciplines, mark, number,
    program_fit, program_for_category, standards_by_category,
)

ROOT = Path(__file__).resolve().parent
DB = ROOT / 'tracker.sqlite3'
DEMO = False
FIELDS = ('marks', 'gpa', 'sat', 'act', 'contact', 'academic', 'overall', 'background')
REVIEW_STATUSES = ('Submitted', 'Interested', 'Closed', 'Offered')
BACKGROUND_FIELDS = ('high_school', 'club_team', 'hometown', 'graduation_year')


def connect():
    db = sqlite3.connect(DB)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize():
    with closing(connect()) as db, db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS users (
          id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, hash TEXT NOT NULL,
          role TEXT NOT NULL, data TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
          token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS submissions (
          athlete INTEGER REFERENCES users(id), coach INTEGER REFERENCES users(id),
          created TEXT DEFAULT CURRENT_TIMESTAMP, review TEXT DEFAULT 'Submitted',
          accepted_season INTEGER, needs_review INTEGER NOT NULL DEFAULT 1,
          PRIMARY KEY (athlete, coach)
        );
        CREATE TABLE IF NOT EXISTS roster (
          athlete INTEGER NOT NULL, coach INTEGER NOT NULL, season INTEGER NOT NULL,
          PRIMARY KEY (athlete, coach, season),
          FOREIGN KEY (athlete, coach) REFERENCES submissions(athlete, coach) ON DELETE CASCADE
        );
        """)
        db.execute('BEGIN IMMEDIATE')
        columns = {column['name'] for column in db.execute('PRAGMA table_info(submissions)')}
        if 'accepted_season' not in columns:
            db.execute('ALTER TABLE submissions ADD COLUMN accepted_season INTEGER')
        if 'needs_review' not in columns:
            db.execute('ALTER TABLE submissions ADD COLUMN needs_review INTEGER NOT NULL DEFAULT 1')
            db.execute("UPDATE submissions SET needs_review = 0 WHERE review <> 'Submitted' AND accepted_season IS NULL")


def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()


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


def sharing_preferences(profile):
    legacy = profile.get('visible', [])
    preferences = {}
    for audience in ('search', 'application'):
        selected = profile.get(audience + '_visible', legacy)
        if not isinstance(selected, list):
            raise ValueError('Choose the information to share for each audience.')
        preferences[audience + '_visible'] = [field for field in FIELDS if field in selected]
    return preferences


def save_profile(data):
    return {
        'name': clean(data['name'], 80, True),
        'category': option(data['category'], CATEGORIES),
        'level': option(data['level'], LEVELS),
        'marks': {option(event, EVENTS): mark(value, EVENTS[event])
                  for event, value in data['marks'].items()},
        'gpa': optional(data.get('gpa'), 0, 4),
        'sat': optional(data.get('sat'), 400, 1600, True),
        'act': optional(data.get('act'), 1, 36, True),
        'contact': clean(data.get('contact', ''), 120),
        'phone': clean(data.get('phone', ''), 40),
        'high_school': clean(data.get('high_school', ''), 120),
        'club_team': clean(data.get('club_team', ''), 120),
        'hometown': clean(data.get('hometown', ''), 120),
        'graduation_year': optional(data.get('graduation_year'), 1900, 9999, True),
        'expected_season': optional(data.get('expected_season'), 1900, 9999, True),
        'discover': data.get('discover') is True,
        **sharing_preferences(data),
    }


def save_program(data):
    return {
        'name': clean(data['name'], 100, True),
        'category': option(data['category'], CATEGORIES),
        'level': option(data['level'], LEVELS),
        'events': {option(event, EVENTS): mark(value, EVENTS[event])
                   for event, value in data['events'].items()},
        'scores': {option(key, ('academic', 'overall')): number(value, 0, 100)
                   for key, value in data['scores'].items() if value not in ('', None)},
        'margin': number(data.get('margin', 10), 0, 100),
    }


def program_page(program):
    return {
        'name': program['name'],
        'level': program['level'],
        **{key: program.get('page', {}).get(key, '') for key in ('location', 'description', 'website')},
    }


def save_program_page(data):
    website = clean(data.get('website', ''), 300)
    if website:
        url = urlsplit(website)
        if (url.scheme not in ('http', 'https') or not url.hostname or url.username is not None
                or any(c.isspace() or ord(c) < 32 or c == chr(92) for c in website)):
            raise ValueError('Enter a full website URL beginning with https:// or http://.')
    return {
        'location': clean(data.get('location', ''), 120),
        'description': clean(data.get('description', ''), 3000),
        'website': website,
    }


def create_account(db, email, password, role, data):
    email = clean(email, 254, True).lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        raise ValueError('Enter an email address.')
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        raise ValueError('Use a password of 12 to 128 characters.')
    salt = secrets.token_hex(16)
    try:
        cursor = db.execute('INSERT INTO users(email, hash, role, data) VALUES (?, ?, ?, ?)',
                            (email, salt + ':' + password_hash(password, salt), role, json.dumps(data)))
    except sqlite3.IntegrityError:
        raise ValueError('An account already uses this email.') from None
    return cursor.lastrowid


def project(profile, allowed):
    details = {key: profile.get(key) for key in ('marks', 'gpa', 'sat', 'act', 'contact') if key in allowed}
    if 'contact' in allowed:
        details['phone'] = profile.get('phone')
    if 'background' in allowed:
        details.update({key: profile.get(key) for key in BACKGROUND_FIELDS})
    return {'name': profile['name'], 'category': profile['category'],
            'disciplines': disciplines(profile['marks']) if 'marks' in allowed else [],
            'details': details,
            'scores': {'academic': academic_index(profile)} if 'academic' in allowed else {}}


def can_share_fit(program, allowed):
    return ('overall' in allowed
            and (not program['events'] or 'marks' in allowed)
            and ('academic' not in program['scores'] or 'academic' in allowed))


def dashboard(db, user):
    data = json.loads(user['data'])
    result = {'role': user['role'], 'data': data, 'submissions': []}
    athlete = user['role'] == 'athlete'
    if not athlete:
        data['standards'] = standards_by_category(data)
    if athlete:
        data.update(sharing_preferences(data))
        data.pop('visible', None)
        programs = db.execute("SELECT id, data FROM users WHERE role = 'coach' ORDER BY id").fetchall()
        result['programs'] = [
            {'id': row['id'], **program_page(json.loads(row['data']))} for row in programs
        ]
        result['academic'] = academic_index(data)
        rows = db.execute('SELECT s.*, u.data other FROM submissions s JOIN users u ON u.id = s.coach '
                          'WHERE s.athlete = ? ORDER BY s.created DESC', (user['id'],))
    else:
        result['athletes'] = []
        result['roster'] = {}
        for member in db.execute('SELECT athlete, season FROM roster WHERE coach = ? ORDER BY season',
                                 (user['id'],)):
            result['roster'].setdefault(member['athlete'], []).append(member['season'])
        for row in db.execute("SELECT id, data FROM users WHERE role = 'athlete'"):
            profile = json.loads(row['data'])
            program = program_for_category(data, profile['category'])
            if profile['discover'] and program is not None:
                allowed = sharing_preferences(profile)['search_visible']
                item = {'id': row['id'], **project(profile, allowed)}
                if can_share_fit(program, allowed):
                    fit, _ = program_fit(profile, program)
                    if fit is not None:
                        item['scores']['overall'] = fit
                result['athletes'].append(item)
        result['athletes'].sort(key=lambda item: item['scores'].get('overall', -1), reverse=True)
        rows = db.execute('SELECT s.*, u.data other FROM submissions s JOIN users u ON u.id = s.athlete '
                          'WHERE s.coach = ? ORDER BY s.created DESC', (user['id'],))
    for row in rows:
        other = json.loads(row['other'])
        profile, program = (data, other) if athlete else (other, data)
        item = {'id': row['coach' if athlete else 'athlete'], 'created': row['created'],
                'review': row['review'], 'level': program['level'],
                'accepted_season': row['accepted_season'],
                'season': row['accepted_season'] or profile.get('expected_season')}
        if athlete:
            item['name'] = program['name']
        else:
            matching_program = program_for_category(program, profile['category'])
            allowed = sharing_preferences(profile)['application_visible']
            item.update(project(profile, allowed))
            item['needs_review'] = bool(row['needs_review'])
            if matching_program is not None and can_share_fit(matching_program, allowed):
                score, status = program_fit(profile, matching_program)
                item['scores']['overall'] = score
                item['status'] = status
            if 'marks' in allowed and matching_program is not None:
                event_score, _ = program_fit(profile, {**matching_program, 'scores': {}})
                item['scores']['athletic'] = event_score
        result['submissions'].append(item)
    return result


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, payload, content_type='application/json', cookie=None):
        body = json.dumps(payload).encode() if content_type == 'application/json' else payload
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        if cookie:
            self.send_header('Set-Cookie', cookie + '; Path=/; HttpOnly; SameSite=Strict')
        self.end_headers()
        self.wfile.write(body)

    def identity(self, db):
        cookies = SimpleCookie(self.headers.get('Cookie', ''))
        token = cookies['session'].value if 'session' in cookies else ''
        user = db.execute('SELECT u.* FROM sessions s JOIN users u ON s.user_id = u.id '
                          'WHERE s.token = ? AND s.expires > ?', (token, time.time())).fetchone()
        return user, token

    def do_GET(self):
        assets = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'),
                  '/style.css': ('style.css', 'text/css'), '/theme.js': ('theme.js', 'text/javascript'),
                  '/logo-light.png': ('logo-light.png', 'image/png'),
                  '/logo-dark.png': ('logo-dark.png', 'image/png'),
                  '/track-hero.jpg': ('track-hero.jpg', 'image/jpeg')}
        if self.path in assets:
            name, content = assets[self.path]
            self.reply(200, (ROOT / 'static' / name).read_bytes(), content)
        elif self.path == '/api/state':
            with closing(connect()) as db:
                user, _ = self.identity(db)
                self.reply(200, {'events': EVENTS, 'disciplines': DISCIPLINES,
                                 'levels': LEVELS, 'categories': CATEGORIES,
                                 'demo': DEMO,
                                 'account': dashboard(db, user) if user else None})
        else:
            self.reply(404, {'error': 'Page unavailable.'})

    def do_POST(self):
        if (self.headers.get_content_type() != 'application/json'
                or self.headers.get('Sec-Fetch-Site') not in (None, 'same-origin')):
            self.reply(403, {'error': 'Use the tracker to send this request.'})
            return
        try:
            length = int(self.headers.get('Content-Length', 0))
            if not 0 < length <= 32768:
                raise ValueError('Invalid request size.')
            data = json.loads(self.rfile.read(length))
            with closing(connect()) as db, db:
                if self.path in ('/api/save', '/api/save-program-page', '/api/review', '/api/accept-offer', '/api/roster-add'):
                    db.execute('BEGIN IMMEDIATE')
                user, token = self.identity(db)
                cookie = self.mutate(db, user, token, data)
            self.reply(200, {'ok': True}, cookie=cookie)
        except PermissionError as error:
            self.reply(403, {'error': str(error)})
        except ValueError as error:
            self.reply(400, {'error': str(error)})
        except (KeyError, AttributeError, TypeError, OverflowError):
            self.reply(400, {'error': 'Check the information you entered.'})

    def mutate(self, db, user, token, data):
        action = self.path.removeprefix('/api/')
        if action == 'register':
            profile = save_profile({'name': data['name'], 'level': 'NCAA DIII',
                                    'category': data['category'], 'marks': {}})
            create_account(db, data['email'], data['password'], 'athlete', profile)
            action = 'login'
            data = {**data, 'role': 'athlete'}
        if action == 'login':
            email = clean(data['email'], 254).lower()
            password = data['password']
            if not isinstance(password, str) or not 12 <= len(password) <= 128:
                raise PermissionError('Check your email, password, and sign-in role.')
            account = db.execute('SELECT * FROM users WHERE email = ?', (email,)).fetchone()
            if account and account['role'] == data['role']:
                salt, expected = account['hash'].split(':')
                if secrets.compare_digest(password_hash(password, salt), expected):
                    new_token = secrets.token_urlsafe(32)
                    db.execute('DELETE FROM sessions WHERE token = ? OR expires < ?', (token, time.time()))
                    db.execute('INSERT INTO sessions VALUES (?, ?, ?)',
                               (new_token, account['id'], int(time.time()) + 86400))
                    return 'session=' + new_token + '; Max-Age=86400'
            raise PermissionError('Check your email, password, and sign-in role.')
        if user is None:
            raise PermissionError('Sign in to continue.')
        uid, role = user['id'], user['role']
        if action == 'logout':
            db.execute('DELETE FROM sessions WHERE token = ?', (token,))
            return 'session=; Max-Age=0'
        if action in ('save', 'save-program-page') and role == 'coach':
            saved = json.loads(user['data'])
            if action == 'save-program-page':
                saved.update(name=clean(data['name'], 100, True), level=option(data['level'], LEVELS),
                             page=save_program_page(data))
            else:
                updated = save_program({**data, 'name': saved['name'], 'level': saved['level']})
                standards = standards_by_category(saved)
                standards.update(standards_by_category(updated))
                saved.update(standards[saved['category']], standards=standards)
            db.execute('UPDATE users SET data = ? WHERE id = ?', (json.dumps(saved), uid))
        elif action == 'save' and role == 'athlete':
            saved = save_profile(data)
            if saved != save_profile(json.loads(user['data'])):
                db.execute('UPDATE users SET data = ? WHERE id = ?', (json.dumps(saved), uid))
                db.execute('UPDATE submissions SET needs_review = 1 WHERE athlete = ?', (uid,))
        elif action in ('submit', 'withdraw') and role == 'athlete':
            coach = data['id']
            if action == 'withdraw':
                db.execute('DELETE FROM submissions WHERE athlete = ? AND coach = ?', (uid, coach))
            else:
                cursor = db.execute("INSERT OR IGNORE INTO submissions(athlete, coach) "
                                    "SELECT ?, id FROM users WHERE id = ? AND role = 'coach'", (uid, coach))
                if cursor.rowcount == 0:
                    raise ValueError('Program unavailable or already submitted.')
        elif action == 'accept-offer' and role == 'athlete':
            season = json.loads(user['data']).get('expected_season')
            if season is None:
                raise ValueError('Set your expected team season on your profile first.')
            cursor = db.execute("UPDATE submissions SET accepted_season = ?, needs_review = 1 WHERE athlete = ? AND coach = ? "
                                "AND review = 'Offered' AND accepted_season IS NULL", (season, uid, data['id']))
            if not cursor.rowcount:
                raise ValueError('This offer is unavailable or already accepted.')
        elif action == 'roster-add' and role == 'coach':
            cursor = db.execute("INSERT OR IGNORE INTO roster(athlete, coach, season) "
                                "SELECT athlete, coach, accepted_season FROM submissions "
                                "WHERE athlete = ? AND coach = ? AND review = 'Offered' AND accepted_season IS NOT NULL",
                                (data['id'], uid))
            if not cursor.rowcount:
                raise ValueError('An accepted offer is required, or the athlete is already on the roster for that season.')
        elif action == 'roster-remove' and role == 'coach':
            season = optional(data['season'], 1900, 9999, integer=True)
            if season is None:
                raise ValueError('Enter a season year.')
            db.execute('DELETE FROM roster WHERE athlete = ? AND coach = ? AND season = ?',
                       (data['id'], uid, season))
        elif action == 'review' and role == 'coach':
            status = option(data['review'], REVIEW_STATUSES)
            cursor = db.execute("UPDATE submissions SET review = ?, "
                                "accepted_season = CASE WHEN ? = 'Offered' THEN accepted_season END, "
                                "needs_review = CASE WHEN review = ? THEN needs_review ELSE 0 END "
                                "WHERE athlete = ? AND coach = ?", (status, status, status, data['id'], uid))
            if not cursor.rowcount:
                raise ValueError('This submission is unavailable.')
        else:
            raise PermissionError('This action is unavailable for your account.')
        return None


def seed_demo_recruits(db, coach):
    first_names = ('Avery', 'Blair', 'Cameron', 'Drew', 'Ellis', 'Finley',
                   'Harper', 'Jamie', 'Morgan', 'Parker', 'Quinn', 'Reese')
    event_groups = {
        'Alvarez': {'100m': 12.8, '200m': 26.6},
        'Bennett': {'800m': 145, '1500m': 304},
        'Chen': {'3000m': 675, '5000m': 1190},
        'Desai': {'100m Hurdles': 16.3, '400m Hurdles': 68.4},
        'Foster': {'High Jump': 1.55, 'Long Jump': 5.12},
        'Okafor': {'Shot Put': 10.8, 'Discus': 32},
        'Patel': {'Heptathlon': 3700},
        'Reyes': {'400m': 61, '800m': 145, 'Long Jump': 4.85},
    }
    submission_year_offsets = (0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 2)
    roster_year_offsets = {0: (0,), 1: (0,), 2: (0,), 3: (0,), 8: (0, 1), 9: (1,), 11: (1, 2)}
    gpas = (3.76, 3.15, 3.55, 3.94, 2.58, 3.2, 3.82, 3.18, 3.64, 3.72, None, 2.85)
    today = date.today()

    for group, (last_name, events) in enumerate(event_groups.items()):
        for index, first_name in enumerate(first_names):
            email = f'mock-athlete-{group + 1:02d}-{index + 1:02d}@example.test'
            # Seed the application and roster only when the synthetic account is new.
            if db.execute('SELECT 1 FROM users WHERE email = ?', (email,)).fetchone():
                continue
            variant = index + group
            variation = (index - 5) * .025
            marks = {event: round(base * (1 + (variation if EVENTS[event] == 'seconds' else -variation)), 2)
                     for event, base in events.items()}
            application_visible = list(FIELDS)
            if index == 3:
                application_visible.remove('marks')
            if index == 6:
                application_visible.remove('academic')
            submission_year = today.year - submission_year_offsets[index]
            athlete = create_account(db, email, secrets.token_urlsafe(24), 'athlete', save_profile({
                'name': f'{first_name} {last_name}', 'category': 'Women', 'level': 'NCAA DIII',
                'marks': marks, 'gpa': gpas[variant % len(gpas)],
                'sat': 1080 + 40 * (variant % 10) if variant % 3 == 0 else None,
                'act': 21 + variant % 10 if variant % 3 == 1 else None,
                'contact': email, 'discover': index % 3 != 1,
                'high_school': 'Example High School', 'club_team': 'Example Track Club',
                'hometown': 'Example City', 'graduation_year': submission_year, 'expected_season': submission_year,
                'search_visible': ['marks', 'academic', 'overall'],
                'application_visible': application_visible,
            }))
            submitted_on = min(date(submission_year, group + 1, 2 * index + 1), today)
            created = f'{submitted_on} {index + 8:02d}:{group * 5:02d}:00'
            review = REVIEW_STATUSES[variant % len(REVIEW_STATUSES)]
            db.execute('INSERT INTO submissions (athlete, coach, created, review, needs_review) VALUES (?, ?, ?, ?, ?)',
                       (athlete, coach, created, review, review == 'Submitted'))
            seasons = [(athlete, coach, today.year - offset) for offset in roster_year_offsets.get(index, ())]
            db.executemany('INSERT INTO roster (athlete, coach, season) VALUES (?, ?, ?)', seasons)


def seed():
    with closing(connect()) as db, db:
        db.execute('BEGIN IMMEDIATE')
        entries = [
            ('runner@example.test', 'athlete', save_profile({
                'name': 'Jordan Rivera', 'category': 'Women', 'level': 'NCAA DIII',
                'marks': {'800m': 138.2, '1500m': 281.4, 'Long Jump': 5.2},
                'gpa': 3.78, 'sat': 1370, 'discover': True,
                'visible': ['marks']})),
            ('coach@example.test', 'coach', save_program({
                'name': 'Ridgeline College', 'category': 'Women', 'level': 'NCAA DIII',
                'events': {'800m': 145}, 'scores': {'academic': 75}, 'margin': 10})),
            ('harbor@example.test', 'coach', save_program({
                'name': 'Harbor State', 'category': 'Women', 'level': 'NCAA DI',
                'events': {'800m': 118}, 'scores': {'overall': 75}, 'margin': 10})),
        ]
        for email, role, data in entries:
            if not db.execute('SELECT 1 FROM users WHERE email = ?', (email,)).fetchone():
                create_account(db, email, 'track-demo-2026', role, data)
        coach = db.execute("SELECT id FROM users WHERE email = ? AND role = 'coach'",
                           ('coach@example.test',)).fetchone()
        if coach:
            seed_demo_recruits(db, coach['id'])


def main():
    global DB, DEMO
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--db', type=Path)
    parser.add_argument('--demo', action='store_true')
    parser.add_argument('--add-coach', metavar='EMAIL')
    args = parser.parse_args()
    DEMO = args.demo
    DB = args.db or (ROOT / 'demo.sqlite3' if DEMO else DB)
    initialize()
    if args.add_coach:
        data = save_program({'name': input('Program name: '), 'category': input('Category (Women/Men): '),
                             'level': input(f'Division ({", ".join(LEVELS)}): '), 'events': {}, 'scores': {}})
        with closing(connect()) as db, db:
            create_account(db, args.add_coach, getpass('Coach password: '), 'coach', data)
        return
    if DEMO:
        seed()
    with ThreadingHTTPServer(('127.0.0.1', args.port), Handler) as server:
        print(f'Recruit Tracker at http://127.0.0.1:{args.port}', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
