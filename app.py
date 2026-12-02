"""Local Recruit Tracker server. Start with python3 app.py --demo."""
import argparse
from contextlib import closing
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

from scoring import (
    CATEGORIES, DISCIPLINES, EVENTS, LEVELS, academic_index, disciplines, mark, number,
    program_fit, program_for_category, standards_by_category,
)

ROOT = Path(__file__).resolve().parent
DB = ROOT / 'tracker.sqlite3'
DEMO = False
FIELDS = ('marks', 'gpa', 'sat', 'act', 'contact', 'academic', 'overall')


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
          PRIMARY KEY (athlete, coach)
        );
        CREATE TABLE IF NOT EXISTS roster (
          athlete INTEGER NOT NULL, coach INTEGER NOT NULL, season INTEGER NOT NULL,
          PRIMARY KEY (athlete, coach, season),
          FOREIGN KEY (athlete, coach) REFERENCES submissions(athlete, coach) ON DELETE CASCADE
        );
        """)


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
        'discover': data.get('discover') is True,
        'visible': [field for field in FIELDS if field in data.get('visible', [])],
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


def project(profile):
    allowed = set(profile['visible'])
    return {'name': profile['name'], 'category': profile['category'],
            'disciplines': disciplines(profile['marks']) if 'marks' in allowed else [],
            'details': {key: profile[key] for key in ('marks', 'gpa', 'sat', 'act', 'contact')
                        if key in allowed},
            'scores': {'academic': academic_index(profile)} if 'academic' in allowed else {}}


def discovery_fit(profile, program):
    allowed = set(profile['visible'])
    if 'overall' not in allowed:
        return None
    if program['events'] and 'marks' not in allowed:
        return None
    if 'academic' in program['scores'] and 'academic' not in allowed:
        return None
    score, _ = program_fit(profile, program)
    return score


def dashboard(db, user):
    data = json.loads(user['data'])
    result = {'role': user['role'], 'data': data, 'submissions': []}
    athlete = user['role'] == 'athlete'
    if not athlete:
        data['standards'] = standards_by_category(data)
    if athlete:
        programs = db.execute("SELECT id, data FROM users WHERE role = 'coach' ORDER BY id").fetchall()
        result['programs'] = []
        for row in programs:
            program = json.loads(row['data'])
            listed = program_for_category(program, data['category']) or program
            result['programs'].append({'id': row['id'], **{
                key: listed[key] for key in ('name', 'category', 'level', 'events', 'scores')
            }})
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
                item = {'id': row['id'], **project(profile)}
                fit = discovery_fit(profile, program)
                if fit is not None:
                    item['scores']['overall'] = fit
                result['athletes'].append(item)
        result['athletes'].sort(key=lambda item: item['scores'].get('overall', -1), reverse=True)
        rows = db.execute('SELECT s.*, u.data other FROM submissions s JOIN users u ON u.id = s.athlete '
                          'WHERE s.coach = ? ORDER BY s.created DESC', (user['id'],))
    for row in rows:
        other = json.loads(row['other'])
        profile, program = (data, other) if athlete else (other, data)
        matching_program = program_for_category(program, profile['category'])
        score, status = program_fit(profile, matching_program or program)
        item = {'id': row['coach' if athlete else 'athlete'], 'created': row['created'],
                'review': row['review'], 'status': status,
                'level': program['level']}
        if athlete:
            item['name'] = program['name']
        else:
            item.update(project(profile))
            item['scores']['overall'] = score
            if 'marks' in item['details'] and matching_program is not None:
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
                if self.path == '/api/save':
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
        if action == 'save':
            if role == 'athlete':
                saved = save_profile(data)
            else:
                saved = save_program(data)
                previous = json.loads(user['data'])
                standards = standards_by_category(previous)
                standards.update(standards_by_category(saved))
                default_category = previous['category']
                saved.update(standards[default_category], category=default_category, standards=standards)
            db.execute('UPDATE users SET data = ? WHERE id = ?', (json.dumps(saved), uid))
        elif action in ('submit', 'withdraw') and role == 'athlete':
            coach = data['id']
            if action == 'withdraw':
                db.execute('DELETE FROM submissions WHERE athlete = ? AND coach = ?', (uid, coach))
            else:
                cursor = db.execute("INSERT OR IGNORE INTO submissions(athlete, coach) "
                                    "SELECT ?, id FROM users WHERE id = ? AND role = 'coach'", (uid, coach))
                if cursor.rowcount == 0:
                    raise ValueError('Program unavailable or already submitted.')
        elif action in ('roster-add', 'roster-remove') and role == 'coach':
            season = optional(data['season'], 1900, 9999, integer=True)
            if season is None:
                raise ValueError('Enter a season year.')
            athlete = data['id']
            if action == 'roster-add':
                cursor = db.execute('INSERT OR IGNORE INTO roster(athlete, coach, season) '
                                    'SELECT athlete, coach, ? FROM submissions WHERE athlete = ? AND coach = ?',
                                    (season, athlete, uid))
                if not cursor.rowcount:
                    raise ValueError('Submission unavailable or already on the roster for that season.')
            else:
                db.execute('DELETE FROM roster WHERE athlete = ? AND coach = ? AND season = ?',
                           (athlete, uid, season))
        elif action == 'review' and role == 'coach':
            status = option(data['review'], ('Submitted', 'In review', 'Interested', 'Closed'))
            db.execute('UPDATE submissions SET review = ? WHERE athlete = ? AND coach = ?',
                       (status, data['id'], uid))
        else:
            raise PermissionError('This action is unavailable for your account.')
        return None


def seed():
    with closing(connect()) as db, db:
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
