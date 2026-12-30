"""Local Recruit Tracker server. Start with python3 app.py --demo."""
import argparse
from contextlib import closing
import csv
from datetime import date, timedelta
from getpass import getpass
import hashlib
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
from threading import Thread
import time
from urllib.parse import urlsplit

import athlete_signup
import championships
from fields import clean, option, optional
import finder
import headshots
import password_reset
import photos
import progression
from scoring import (
    CATEGORIES, DISCIPLINES, EVENTS, LEVELS, TRACK_SEASONS, academic_index, best_marks, disciplines, mark, number,
    program_fit, program_for_category, standards_by_category,
)
import timeline

ROOT = Path(__file__).resolve().parent
DB = ROOT / 'tracker.sqlite3'
DEMO = False
RESET_SMTP = None
PUBLIC_URL = 'http://127.0.0.1:8000'
FIELDS = ('marks', 'gpa', 'sat', 'act', 'contact', 'academic', 'overall', 'background', 'height_inches')
REVIEW_STATUSES = ('Submitted', 'Interested', 'Closed', 'Offered')
BACKGROUND_FIELDS = ('high_school', 'club_team', 'hometown', 'graduation_year')
SUPPORT_STATUSES = ('Open', 'In progress', 'Resolved')
ROSTER_LIMIT = 500
DEFAULT_RECRUITING_SCORES = {'athletic': True, 'overall': True}
ACADEMIC_DISPLAYS = ('index', 'eligibility')
ELIGIBLE_GPA = 2.3
COACH_CODE_LIFETIME = 7 * 86400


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
          role TEXT NOT NULL, data TEXT NOT NULL, coach_verified_at INTEGER, email_verified_at INTEGER
        );
        CREATE TABLE IF NOT EXISTS sessions (
          token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS submissions (
          athlete INTEGER REFERENCES users(id), coach INTEGER REFERENCES users(id),
          created TEXT DEFAULT CURRENT_TIMESTAMP, review TEXT DEFAULT 'Submitted',
          accepted_season INTEGER, needs_review INTEGER NOT NULL DEFAULT 1,
          full_profile INTEGER NOT NULL DEFAULT 0,
          PRIMARY KEY (athlete, coach)
        );
        CREATE TABLE IF NOT EXISTS roster (
          athlete INTEGER NOT NULL, coach INTEGER NOT NULL, season INTEGER NOT NULL,
          PRIMARY KEY (athlete, coach, season),
          FOREIGN KEY (athlete, coach) REFERENCES submissions(athlete, coach) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS coach_requests (
          id INTEGER PRIMARY KEY, email TEXT NOT NULL, name TEXT NOT NULL, school TEXT NOT NULL,
          created INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'Pending'
        );
        CREATE UNIQUE INDEX IF NOT EXISTS pending_coach_request
          ON coach_requests(email) WHERE status = 'Pending';
        CREATE TABLE IF NOT EXISTS coach_codes (
          id INTEGER PRIMARY KEY, digest TEXT UNIQUE NOT NULL, email TEXT NOT NULL,
          school TEXT NOT NULL, level TEXT NOT NULL, conference TEXT NOT NULL, region TEXT NOT NULL,
          category TEXT NOT NULL, created INTEGER NOT NULL, expires INTEGER NOT NULL,
          issued_by INTEGER NOT NULL REFERENCES users(id), used_at INTEGER, revoked_at INTEGER
        );
        CREATE INDEX IF NOT EXISTS coach_codes_email ON coach_codes(email);
        CREATE TABLE IF NOT EXISTS support_issues (
          id INTEGER PRIMARY KEY, reporter INTEGER REFERENCES users(id), email TEXT NOT NULL,
          subject TEXT NOT NULL, description TEXT NOT NULL, created INTEGER NOT NULL,
          updated INTEGER NOT NULL, status TEXT NOT NULL DEFAULT 'Open', reply TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS athlete_signup_links (
          digest TEXT PRIMARY KEY, email TEXT NOT NULL, address TEXT NOT NULL,
          created INTEGER NOT NULL, expires INTEGER NOT NULL
        );
        CREATE INDEX IF NOT EXISTS athlete_signup_email ON athlete_signup_links(email, created);
        CREATE INDEX IF NOT EXISTS athlete_signup_address ON athlete_signup_links(address, created);
        CREATE INDEX IF NOT EXISTS athlete_signup_expires ON athlete_signup_links(expires);
        CREATE TABLE IF NOT EXISTS athlete_headshots (
          athlete INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
          image BLOB NOT NULL, public_id TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS athlete_action_photos (
          athlete INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
          image BLOB NOT NULL, public_id TEXT UNIQUE NOT NULL
        );
        """)
        password_reset.initialize(db)
        championships.initialize(db)
        progression.initialize(db)
        timeline.initialize(db)
        db.execute('BEGIN IMMEDIATE')
        user_columns = {column['name'] for column in db.execute('PRAGMA table_info(users)')}
        for column in ('coach_verified_at', 'email_verified_at'):
            if column not in user_columns:
                db.execute(f'ALTER TABLE users ADD COLUMN {column} INTEGER')
        headshot_columns = {column['name'] for column in db.execute('PRAGMA table_info(athlete_headshots)')}
        if 'public_id' not in headshot_columns:
            db.execute('ALTER TABLE athlete_headshots ADD COLUMN public_id TEXT')
            photos = db.execute('SELECT athlete FROM athlete_headshots').fetchall()
            db.executemany('UPDATE athlete_headshots SET public_id = ? WHERE athlete = ?',
                           ((secrets.token_urlsafe(24), photo['athlete']) for photo in photos))
        db.execute('CREATE UNIQUE INDEX IF NOT EXISTS athlete_headshot_public_id ON athlete_headshots(public_id)')
        columns = {column['name'] for column in db.execute('PRAGMA table_info(submissions)')}
        if 'accepted_season' not in columns:
            db.execute('ALTER TABLE submissions ADD COLUMN accepted_season INTEGER')
        if 'needs_review' not in columns:
            db.execute('ALTER TABLE submissions ADD COLUMN needs_review INTEGER NOT NULL DEFAULT 1')
            db.execute("UPDATE submissions SET needs_review = 0 WHERE review <> 'Submitted' AND accepted_season IS NULL")
        if 'full_profile' not in columns:
            db.execute('ALTER TABLE submissions ADD COLUMN full_profile INTEGER NOT NULL DEFAULT 0')


def password_hash(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()


def validate_password(password):
    if not isinstance(password, str) or not 12 <= len(password) <= 128:
        raise ValueError('Use a password of 12 to 128 characters.')


def new_password_hash(password):
    salt = secrets.token_hex(16)
    return salt + ':' + password_hash(password, salt)


def shared_fields(profile, key):
    selected = profile.get(key, profile.get('visible', []))
    if not isinstance(selected, list):
        raise ValueError('Choose the information to share.')
    return [field for field in FIELDS if field in selected]


def save_marks(marks):
    return {option(event, EVENTS): mark(value, EVENTS[event]) for event, value in marks.items()}


def save_profile(data):
    seasonal = {option(season, TRACK_SEASONS): save_marks(marks)
                for season, marks in data.get('seasonal_marks', {}).items()}
    return {
        'name': clean(data['name'], 80, True),
        'category': option(data['category'], CATEGORIES),
        'level': option(data['level'], LEVELS),
        'marks': save_marks(data['marks']),
        'seasonal_marks': {season: marks for season, marks in seasonal.items() if marks},
        'gpa': optional(data.get('gpa'), 0, 4),
        'sat': optional(data.get('sat'), 400, 1600, True),
        'act': optional(data.get('act'), 1, 36, True),
        'contact': clean(data.get('contact', ''), 120),
        'phone': clean(data.get('phone', ''), 40),
        'high_school': clean(data.get('high_school', ''), 120),
        'club_team': clean(data.get('club_team', ''), 120),
        'hometown': clean(data.get('hometown', ''), 120),
        'height_inches': optional(data.get('height_inches'), 24, 119, True),
        'graduation_year': optional(data.get('graduation_year'), 1900, 9999, True),
        'discover': data.get('discover') is True,
        'search_visible': shared_fields(data, 'search_visible'),
    }


def save_program(data):
    return {
        'name': clean(data['name'], 100, True),
        'category': option(data['category'], CATEGORIES),
        'level': clean(data['level'], 100, True),
        'events': {option(event, EVENTS): mark(value, EVENTS[event])
                   for event, value in data['events'].items()},
        'scores': {option(key, ('academic', 'overall')): number(value, 0, 100)
                   for key, value in data['scores'].items() if value not in ('', None)},
        'margin': number(data.get('margin', 10), 0, 100),
    }


def recruiting_scores(program):
    return program.get('recruiting_scores', DEFAULT_RECRUITING_SCORES)


def save_recruiting_scores(data):
    switches = {key: value for key, value in data.items() if key != 'academic_display'}
    if switches.keys() != DEFAULT_RECRUITING_SCORES.keys() or not all(isinstance(value, bool) for value in switches.values()):
        raise ValueError('Choose whether to enable each recruiting score.')
    settings = {'recruiting_scores': switches}
    if 'academic_display' in data:
        settings['academic_display'] = option(data['academic_display'], ACADEMIC_DISPLAYS)
    return settings


def program_page(program):
    return {
        'name': program['name'],
        'level': program['level'],
        'conference': program.get('conference', ''),
        'region': program.get('region', ''),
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


def account_email(email):
    email = clean(email, 254, True).lower()
    if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+', email):
        raise ValueError('Enter an email address.')
    return email


def create_account(db, email, password, role, data):
    email = account_email(email)
    validate_password(password)
    try:
        cursor = db.execute('INSERT INTO users(email, hash, role, data) VALUES (?, ?, ?, ?)',
                            (email, new_password_hash(password), role, json.dumps(data)))
    except sqlite3.IntegrityError:
        raise ValueError('An account already uses this email.') from None
    return cursor.lastrowid


def start_session(db, previous, user_id):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.execute('DELETE FROM sessions WHERE token = ? OR expires <= ?', (previous, now))
    db.execute('INSERT INTO sessions VALUES (?, ?, ?)', (token, user_id, now + 86400))
    return 'session=' + token + '; Max-Age=86400'


def request_coach_code(db, data):
    email = account_email(data['email'])
    name = clean(data['name'], 80, True)
    school = clean(data['school'], 100, True)
    account = db.execute('SELECT role, coach_verified_at FROM users WHERE email = ?', (email,)).fetchone()
    if account is None or (account['role'] == 'coach' and account['coach_verified_at'] is None):
        db.execute('INSERT OR IGNORE INTO coach_requests (email, name, school, created) VALUES (?, ?, ?, ?)',
                   (email, name, school, int(time.time())))


def issue_coach_code(db, admin, data):
    email = account_email(data['email'])
    school = clean(data['school'], 100, True)
    level = clean(data['level'], 100, True)
    conference = clean(data['conference'], 100, True)
    region = clean(data['region'], 100, True)
    category = option(data['category'], CATEGORIES)
    account = db.execute('SELECT role, data, coach_verified_at FROM users WHERE email = ?', (email,)).fetchone()
    if account:
        if account['role'] != 'coach' or account['coach_verified_at'] is not None:
            raise ValueError('This email already belongs to an active account.')
        saved_school = json.loads(account['data'])['name']
        if saved_school.casefold().split() != school.casefold().split():
            raise ValueError(f'Use the school on the existing coach account ({saved_school}).')

    code = secrets.token_hex(16)
    now = int(time.time())
    db.execute('UPDATE coach_codes SET revoked_at = ? WHERE email = ? AND used_at IS NULL '
               'AND revoked_at IS NULL AND expires > ?', (now, email, now))
    db.execute('INSERT INTO coach_codes (digest, email, school, level, conference, region, category, '
               'created, expires, issued_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
               (hashlib.sha256(code.encode()).hexdigest(), email, school, level, conference, region, category,
                now, now + COACH_CODE_LIFETIME, admin))
    db.execute("UPDATE coach_requests SET status = 'Code issued' WHERE email = ? AND status = 'Pending'", (email,))
    return code


def verify_coach(db, data, user=None):
    email = user['email'] if user else account_email(data['email'])
    code = clean(data['code'], 64, True).lower()
    digest = hashlib.sha256(code.encode()).hexdigest()
    now = int(time.time())
    invite = db.execute('SELECT * FROM coach_codes WHERE digest = ? AND email = ? '
                        'AND expires > ? AND revoked_at IS NULL AND used_at IS NULL', (digest, email, now)).fetchone()
    if invite is None:
        raise ValueError('This code is unavailable for this email. Ask the administrator for a new code.')

    affiliation = {'name': invite['school'], **{key: invite[key] for key in ('level', 'conference', 'region')}}
    if user:
        program = {**json.loads(user['data']), **affiliation}
        coach_id = user['id']
    else:
        program = save_program({**affiliation, 'category': invite['category'], 'events': {}, 'scores': {}})
        program.update(conference=invite['conference'], region=invite['region'])
        coach_id = create_account(db, email, data['password'], 'coach', program)
    db.execute('UPDATE users SET data = ?, coach_verified_at = ? WHERE id = ?',
               (json.dumps(program), now, coach_id))
    db.execute('UPDATE coach_codes SET used_at = ? WHERE id = ?', (now, invite['id']))
    db.execute("UPDATE coach_requests SET status = 'Code issued' WHERE email = ? AND status = 'Pending'", (email,))
    return coach_id


def administrator_dashboard(db):
    now = int(time.time())
    requests = db.execute('SELECT * FROM coach_requests ORDER BY status <> ?, id DESC', ('Pending',))
    codes = db.execute("""SELECT id, email, school, level, conference, region, category, created, expires,
                          CASE WHEN used_at IS NOT NULL THEN 'Used' WHEN revoked_at IS NOT NULL THEN 'Revoked'
                               WHEN expires <= ? THEN 'Expired' ELSE 'Active' END AS status
                          FROM coach_codes ORDER BY id DESC""", (now,))
    issues = db.execute("SELECT id, email, subject, description, created, updated, status, reply, "
                        "reporter IS NOT NULL AS signed_in FROM support_issues "
                        "ORDER BY status = 'Resolved', updated DESC, id DESC")
    return {'requests': [dict(row) for row in requests], 'codes': [dict(row) for row in codes],
            'issues': [dict(row) for row in issues]}


def headshot_url(public_id):
    return '/api/headshot/' + public_id if public_id else None


def action_photo_url(public_id):
    return '/api/action-photo/' + public_id if public_id else None


def project(profile, allowed, photo_id, *, academic_display):
    details = {key: profile.get(key) for key in ('marks', 'gpa', 'sat', 'act', 'contact', 'height_inches') if key in allowed}
    if 'marks' in allowed and profile.get('seasonal_marks'):
        details['seasonal_marks'] = profile['seasonal_marks']
    if 'contact' in allowed:
        details['phone'] = profile.get('phone')
    if 'background' in allowed:
        details.update({key: profile.get(key) for key in BACKGROUND_FIELDS})
    scores = {}
    if academic_display == 'eligibility':
        if 'gpa' in allowed:
            gpa = profile.get('gpa')
            scores['eligible'] = None if gpa is None else gpa >= ELIGIBLE_GPA
    elif 'academic' in allowed:
        scores['academic'] = academic_index(profile)
    return {'name': profile['name'], 'category': profile['category'],
            'headshot_url': headshot_url(photo_id),
            'disciplines': disciplines(best_marks(profile)) if 'marks' in allowed else [],
            'details': details, 'scores': scores}


def can_share_program_evaluation(program, allowed):
    return ('overall' in allowed
            and (not program['events'] or 'marks' in allowed)
            and ('academic' not in program['scores'] or 'academic' in allowed))


def include_championship_score(item, history, profile, program, allowed):
    if 'marks' in allowed and program is not None and recruiting_scores(program)['athletic']:
        fit = history.fit(profile, program)
        item['scores']['athletic'] = fit['score'] if fit is not None else None
        if fit is not None:
            item['athletic_fit'] = fit


def dashboard(db, user):
    data = json.loads(user['data'])
    role = user['role']
    result = {'role': role, 'data': data}
    if role == 'administrator':
        return {**result, **administrator_dashboard(db)}
    result['issues'] = [dict(row) for row in db.execute(
        'SELECT id, subject, description, created, updated, status, reply FROM support_issues '
        'WHERE reporter = ? ORDER BY id DESC', (user['id'],))]
    if role == 'coach' and user['coach_verified_at'] is None:
        return {**result, 'data': {'name': data['name'], 'email': user['email']}, 'needs_verification': True}

    result['submissions'] = []
    athlete = role == 'athlete'
    history = championships.ChampionshipHistory(db)
    score_options = recruiting_scores(data)
    if not athlete:
        data['standards'] = standards_by_category(data)
        data['recruiting_scores'] = score_options
        data.setdefault('academic_display', 'index')
    if athlete:
        data['search_visible'] = shared_fields(data, 'search_visible')
        data.pop('visible', None)
        data.pop('application_visible', None)
        data.pop('expected_season', None)
        photo = db.execute('SELECT public_id FROM athlete_headshots WHERE athlete = ?', (user['id'],)).fetchone()
        result['headshot_url'] = headshot_url(photo['public_id']) if photo else None
        action = db.execute('SELECT public_id FROM athlete_action_photos WHERE athlete = ?', (user['id'],)).fetchone()
        result['action_photo_url'] = action_photo_url(action['public_id']) if action else None
        programs = db.execute("SELECT id, data FROM users WHERE role = 'coach' "
                              'AND coach_verified_at IS NOT NULL ORDER BY id')
        result['programs'] = []
        for row in programs:
            program = json.loads(row['data'])
            item = {'id': row['id'], **program_page(program), 'standards': finder.posted_standards(program, data['category'])}
            matching = program_for_category(program, data['category'])
            if matching is not None and recruiting_scores(program)['athletic']:
                item['athletic_fit'] = history.fit(data, matching)
            result['programs'].append(item)
        results = progression.load(db, user['id'])
        new_prs = progression.new_prs(results, data)
        result['results'] = [{**item, 'beats_pr': item['id'] in new_prs} for item in results]
        result['visits_waiting'] = sum(item['visit_waiting'] for item in timeline.athlete_threads(db, user['id']))
        rows = db.execute('SELECT s.*, u.data other, u.coach_verified_at FROM submissions s JOIN users u ON u.id = s.coach '
                          'WHERE s.athlete = ? ORDER BY s.created DESC', (user['id'],))
    else:
        result['athletes'] = []
        result['roster'] = {}
        for member in db.execute('SELECT athlete, season FROM roster WHERE coach = ? ORDER BY season',
                                 (user['id'],)):
            result['roster'].setdefault(member['athlete'], []).append(member['season'])
        for row in db.execute("SELECT u.id, u.data, photo.public_id FROM users u "
                              "LEFT JOIN athlete_headshots photo ON photo.athlete = u.id WHERE u.role = 'athlete'"):
            profile = json.loads(row['data'])
            program = program_for_category(data, profile['category'])
            if profile['discover'] and program is not None:
                allowed = shared_fields(profile, 'search_visible')
                item = {'id': row['id'], **project(profile, allowed, row['public_id'],
                                                   academic_display=data['academic_display'])}
                include_championship_score(item, history, profile, program, allowed)
                if score_options['overall'] and can_share_program_evaluation(program, allowed):
                    fit, _ = program_fit(profile, program)
                    if fit is not None:
                        item['scores']['overall'] = fit
                result['athletes'].append(item)
        primary_score = 'overall' if score_options['overall'] else 'athletic'
        if score_options[primary_score]:
            result['athletes'].sort(key=lambda item: (item['scores'].get(primary_score) is not None,
                                                     item['scores'].get(primary_score) or 0), reverse=True)
        result['visits_waiting'] = sum(item['visit_waiting'] for item in timeline.coach_threads(db, user['id']))
        rows = db.execute('SELECT s.*, u.data other, photo.public_id, action.public_id action_id FROM submissions s '
                          'JOIN users u ON u.id = s.athlete LEFT JOIN athlete_headshots photo ON photo.athlete = u.id '
                          'LEFT JOIN athlete_action_photos action ON action.athlete = u.id '
                          'WHERE s.coach = ? ORDER BY s.created DESC', (user['id'],))
    for row in rows:
        other = json.loads(row['other'])
        profile, program = (data, other) if athlete else (other, data)
        item = {'id': row['coach' if athlete else 'athlete'], 'created': row['created'],
                'review': row['review'], 'level': program['level'],
                'accepted_season': row['accepted_season'],
                'season': row['accepted_season'] or profile.get('graduation_year')}
        if athlete:
            item['name'] = program['name']
            item['coach_verified'] = row['coach_verified_at'] is not None
            item['full_profile'] = bool(row['full_profile'])
        else:
            matching_program = program_for_category(program, profile['category'])
            allowed = FIELDS if row['full_profile'] else shared_fields(profile, 'application_visible')
            item.update(project(profile, allowed, row['public_id'], academic_display=data['academic_display']))
            if row['full_profile']:
                item['details']['target_division'] = profile['level']
                item['action_photo_url'] = action_photo_url(row['action_id'])
            item['needs_review'] = bool(row['needs_review'])
            if matching_program is not None and can_share_program_evaluation(matching_program, allowed):
                score, status = program_fit(profile, matching_program, score_enabled=score_options['overall'])
                if score_options['overall']:
                    item['scores']['overall'] = score
                item['status'] = status
            include_championship_score(item, history, profile, matching_program, allowed)
        result['submissions'].append(item)
    return result


def coach_progression(db, coach, athlete):
    """Return dated results only when this coach can already see the athlete's event marks."""
    row = db.execute("SELECT u.data, s.full_profile FROM users u LEFT JOIN submissions s ON s.athlete = u.id AND s.coach = ? "
                     "WHERE u.id = ? AND u.role = 'athlete'", (coach['id'], athlete)).fetchone()
    if row is None:
        return None
    profile = json.loads(row['data'])
    visible = row['full_profile'] == 1 or (
        row['full_profile'] == 0 and 'marks' in shared_fields(profile, 'application_visible')) or (
        profile['discover'] and program_for_category(json.loads(coach['data']), profile['category']) is not None
        and 'marks' in shared_fields(profile, 'search_visible'))
    return progression.build(progression.load(db, athlete), profile) if visible else None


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
                  '/progression.js': ('progression.js', 'text/javascript'),
                  '/timeline.js': ('timeline.js', 'text/javascript'),
                  '/finder.js': ('finder.js', 'text/javascript'),
                  '/icon.svg': ('icon.svg', 'image/svg+xml'),
                  '/logo-light.png': ('logo-light.png', 'image/png'),
                  '/logo-dark.png': ('logo-dark.png', 'image/png'),
                  '/track-hero.jpg': ('track-hero.jpg', 'image/jpeg')}
        if self.path in assets:
            name, content = assets[self.path]
            self.reply(200, (ROOT / 'static' / name).read_bytes(), content)
        elif self.path == '/api/state':
            with closing(connect()) as db:
                db.execute('BEGIN')
                user, _ = self.identity(db)
                account = dashboard(db, user) if user else None
            self.reply(200, {'events': EVENTS, 'disciplines': DISCIPLINES,
                             'levels': LEVELS, 'categories': CATEGORIES,
                             'support_statuses': SUPPORT_STATUSES,
                             'headshot_size': headshots.SIZE,
                             'action_photo': {'edge': photos.MAX_EDGE, 'min_edge': photos.MIN_EDGE, 'bytes': photos.MAX_BYTES},
                             'athlete_signup': True,
                             'full_application_sharing': True,
                             'demo': DEMO,
                             'account': account})
        elif match := re.fullmatch(r'/api/headshot/([A-Za-z0-9_-]{32})', self.path):
            self.serve_headshot(match[1])
        elif match := re.fullmatch(r'/api/action-photo/([A-Za-z0-9_-]{32})', self.path):
            self.serve_action_photo(match[1])
        elif match := re.fullmatch(r'/api/(progression|timeline)(?:/([0-9]{1,15}))?', self.path):
            self.serve_history(match[1], match[2] and int(match[2]))
        else:
            self.reply(404, {'error': 'Page unavailable.'})

    def serve_headshot(self, public_id):
        with closing(connect()) as db:
            row = db.execute('SELECT image FROM athlete_headshots WHERE public_id = ?', (public_id,)).fetchone()
        if row:
            self.reply(200, row['image'], 'image/png')
        else:
            self.reply(404, {'error': 'Headshot unavailable.'})

    def serve_action_photo(self, public_id):
        with closing(connect()) as db:
            row = db.execute('SELECT image FROM athlete_action_photos WHERE public_id = ?', (public_id,)).fetchone()
        if row:
            self.reply(200, row['image'], 'image/jpeg')
        else:
            self.reply(404, {'error': 'Photo unavailable.'})

    def serve_history(self, kind, person):
        with closing(connect()) as db:
            db.execute('BEGIN')
            user, _ = self.identity(db)
            role = user['role'] if user else None
            if role not in ('coach', 'athlete') or (role == 'coach' and user['coach_verified_at'] is None):
                self.reply(403, {'error': 'Sign in to view this page.'})
                return
            if kind == 'timeline':
                if person is None:
                    listing = timeline.coach_threads if role == 'coach' else timeline.athlete_threads
                    result = {'threads': listing(db, user['id'])}
                else:
                    view = timeline.coach_timeline if role == 'coach' else timeline.athlete_timeline
                    result = view(db, user['id'], person)
            elif role == 'coach' and person is not None:
                series = coach_progression(db, user, person)
                result = None if series is None else {'series': series}
            else:
                result = None
        if result is None:
            self.reply(404, {'error': 'This history is unavailable.'})
        else:
            self.reply(200, result)

    def do_POST(self):
        if (self.headers.get_content_type() != 'application/json'
                or self.headers.get('Sec-Fetch-Site') not in (None, 'same-origin')):
            self.reply(403, {'error': 'Use the tracker to send this request.'})
            return
        try:
            length = int(self.headers.get('Content-Length', 0))
            maximum = 32768 + (headshots.ENCODED_BYTES + photos.ENCODED_BYTES if self.path == '/api/save' else 0)
            if not 0 < length <= maximum:
                raise ValueError('Invalid request size.')
            data = json.loads(self.rfile.read(length))
            if not isinstance(data, dict):
                raise ValueError('Check the information you entered.')
            if self.path in ('/api/request-password-reset', '/api/request-athlete-verification'):
                self.request_account_email(data, signup=self.path == '/api/request-athlete-verification')
                return
            with closing(connect()) as db, db:
                if self.path in ('/api/save', '/api/save-program-page', '/api/save-recruiting-scores',
                                 '/api/review', '/api/accept-offer', '/api/roster-add',
                                 '/api/request-coach-code', '/api/register-coach', '/api/verify-coach',
                                 '/api/issue-coach-code', '/api/revoke-coach-code', '/api/decline-coach-request',
                                 '/api/reset-password', '/api/register', '/api/save-roster-target',
                                 '/api/save-standards-sharing', '/api/use-result-as-pr', '/api/timeline-add'):
                    db.execute('BEGIN IMMEDIATE')
                user, token = self.identity(db)
                result, cookie = self.mutate(db, user, token, data)
            if 'error' in result:
                self.reply(400, result)
            else:
                self.reply(200, {'ok': True, **result}, cookie=cookie)
        except PermissionError as error:
            self.reply(403, {'error': str(error)})
        except ValueError as error:
            self.reply(400, {'error': str(error)})
        except (KeyError, AttributeError, TypeError, OverflowError):
            self.reply(400, {'error': 'Check the information you entered.'})

    def request_account_email(self, data, signup):
        email = account_email(data['email'])
        if signup and DEMO and not email.endswith('.test'):
            raise ValueError('Use a fictional .test email in demo mode.')
        purpose = 'athlete sign-up' if signup else 'password reset'
        with closing(connect()) as db, db:
            db.execute('BEGIN IMMEDIATE')
            user, _ = self.identity(db)
            if user:
                raise PermissionError(f'Sign out before requesting an email for {purpose}.')
            if not DEMO and RESET_SMTP is None:
                self.reply(503, {'error': 'Email delivery is unavailable. Use Get help to contact support.'})
                return
            value = None
            if signup:
                value = athlete_signup.issue(db, email, self.client_address[0], demo=DEMO)
            elif not DEMO or email.endswith('.test'):
                value = password_reset.issue(db, email, self.client_address[0])
        response = {'ok': True}
        if value is not None:
            if signup:
                fragment = '#verify-athlete/' + value
                value = PUBLIC_URL + '/' + fragment
                if DEMO:
                    response['demo_verification_link'] = fragment
            if DEMO:
                print(f'TrackSpot demo {purpose} for {email!r}: {value}', flush=True)
            else:
                send = RESET_SMTP.send_verification if signup else RESET_SMTP.send
                Thread(target=send, args=(email, value), daemon=True).start()
        self.reply(200, response)

    def mutate(self, db, user, token, data):
        action = self.path.removeprefix('/api/')
        if action == 'reset-password':
            if user:
                raise PermissionError('Sign out before resetting your password.')
            email = account_email(data['email'])
            code = clean(data['code'], 6, True)
            if not re.fullmatch(r'[0-9]{6}', code):
                raise ValueError('Enter the six-digit code.')
            password = data['password']
            validate_password(password)
            uid = password_reset.consume(db, email, code)
            if uid is None:
                # Commit failed code attempts before returning the error.
                return {'error': 'This code is invalid or expired. Request a new code if needed.'}, None
            db.execute('UPDATE users SET hash = ? WHERE id = ?', (new_password_hash(password), uid))
            db.execute('DELETE FROM sessions WHERE user_id = ?', (uid,))
            return {}, 'session=; Max-Age=0'
        if action in ('check-athlete-link', 'register'):
            if user:
                raise PermissionError('Sign out to finish creating an athlete account.')
            email = athlete_signup.verified_address(db, data.get('verification_token'))
            if action == 'check-athlete-link':
                return {'email': email}, None
            profile = save_profile({'name': data['name'], 'level': 'NCAA DIII',
                                    'category': data['category'], 'marks': {}})
            athlete = create_account(db, email, data['password'], 'athlete', profile)
            db.execute('UPDATE users SET email_verified_at = ? WHERE id = ?', (int(time.time()), athlete))
            db.execute('DELETE FROM athlete_signup_links WHERE email = ?', (email,))
            return {}, start_session(db, token, athlete)
        if action == 'request-coach-code':
            request_coach_code(db, data)
            return {}, None
        if action == 'register-coach':
            coach = verify_coach(db, data)
            return {}, start_session(db, token, coach)
        if action == 'login':
            email = clean(data['email'], 254).lower()
            password = data['password']
            if not isinstance(password, str) or not 12 <= len(password) <= 128:
                raise PermissionError('Check your email, password, and sign-in role.')
            account = db.execute('SELECT * FROM users WHERE email = ?', (email,)).fetchone()
            if account and account['role'] == data['role']:
                salt, expected = account['hash'].split(':')
                if secrets.compare_digest(password_hash(password, salt), expected):
                    db.execute('BEGIN IMMEDIATE')
                    current = db.execute('SELECT hash FROM users WHERE id = ?', (account['id'],)).fetchone()
                    if current and current['hash'] == account['hash']:
                        return {}, start_session(db, token, account['id'])
            raise PermissionError('Check your email, password, and sign-in role.')
        if action == 'report-issue':
            email = user['email'] if user else account_email(data['email'])
            subject = clean(data['subject'], 120, True)
            description = clean(data['description'], 3000, True)
            now = int(time.time())
            db.execute('INSERT INTO support_issues (reporter, email, subject, description, created, updated) '
                       'VALUES (?, ?, ?, ?, ?, ?)', (user['id'] if user else None, email, subject, description, now, now))
            return {}, None
        if user is None:
            raise PermissionError('Sign in to continue.')
        uid, role = user['id'], user['role']
        if action == 'logout':
            db.execute('DELETE FROM sessions WHERE token = ?', (token,))
            return {}, 'session=; Max-Age=0'
        if role == 'administrator':
            return self.administer(db, uid, action, data), None
        if role == 'coach' and user['coach_verified_at'] is None:
            if action == 'verify-coach':
                verify_coach(db, data, user)
                return {}, None
            raise PermissionError('Verify your coach account to access recruiting features.')
        if action in ('visit-respond', 'visit-cancel'):
            timeline.respond(db, uid, role, action, data)
        elif action in ('timeline-add', 'timeline-share', 'timeline-delete', 'note-add', 'note-delete') and role == 'coach':
            timeline.coach_action(db, uid, action, data)
        elif action == 'timeline-add' and role == 'athlete':
            option(data['kind'], ('visit',))
            if not db.execute('SELECT 1 FROM users WHERE id = ? AND coach_verified_at IS NOT NULL', (data['id'],)).fetchone():
                raise ValueError('This program is unavailable.')
            timeline.add_visit(db, data['id'], uid, 'athlete', data, date.today())
        elif action == 'find-programs' and role == 'athlete':
            return self.find_programs(db, user, data), None
        elif action in ('save-result', 'delete-result', 'use-result-as-pr') and role == 'athlete':
            self.change_results(db, user, action, data)
        elif action in ('save', 'save-program-page', 'save-recruiting-scores', 'save-roster-target',
                        'save-standards-sharing') and role == 'coach':
            saved = json.loads(user['data'])
            if action == 'save-program-page':
                saved['page'] = save_program_page(data)
            elif action == 'save-recruiting-scores':
                saved.update(save_recruiting_scores(data))
            elif action == 'save-roster-target':
                saved['roster_target'] = optional(data['target'], 1, ROSTER_LIMIT, integer=True)
            elif action == 'save-standards-sharing':
                if not isinstance(data['publish'], bool):
                    raise ValueError('Choose whether to show your standards.')
                saved['publish_standards'] = data['publish']
            else:
                updated = save_program({**data, 'name': saved['name'], 'level': saved['level']})
                standards = standards_by_category(saved)
                standards.update(standards_by_category(updated))
                saved.update(standards[saved['category']], standards=standards)
            db.execute('UPDATE users SET data = ? WHERE id = ?', (json.dumps(saved), uid))
        elif action == 'save' and role == 'athlete':
            previous = json.loads(user['data'])
            saved = save_profile({'seasonal_marks': previous.get('seasonal_marks', {}), **data})
            changed = saved != save_profile(previous)
            if changed:
                # Preserve the sharing choices already in effect for earlier submissions.
                legacy_fields = shared_fields(previous, 'application_visible')
                if legacy_fields:
                    saved['application_visible'] = legacy_fields
                db.execute('UPDATE users SET data = ? WHERE id = ?', (json.dumps(saved), uid))
            if 'headshot' in data:
                if data['headshot'] is None:
                    removed = db.execute('DELETE FROM athlete_headshots WHERE athlete = ?', (uid,))
                    changed = changed or bool(removed.rowcount)
                else:
                    updated = db.execute('INSERT INTO athlete_headshots (athlete, image, public_id) VALUES (?, ?, ?) '
                                         'ON CONFLICT (athlete) DO UPDATE SET image = excluded.image, public_id = excluded.public_id '
                                         'WHERE image <> excluded.image',
                                         (uid, headshots.encode(data['headshot']), secrets.token_urlsafe(24)))
                    changed = changed or bool(updated.rowcount)
            if 'action_photo' in data:
                if data['action_photo'] is None:
                    updated = db.execute('DELETE FROM athlete_action_photos WHERE athlete = ?', (uid,))
                else:
                    updated = db.execute('INSERT INTO athlete_action_photos (athlete, image, public_id) VALUES (?, ?, ?) '
                                         'ON CONFLICT (athlete) DO UPDATE SET image = excluded.image, public_id = excluded.public_id '
                                         'WHERE image <> excluded.image',
                                         (uid, photos.clean(data['action_photo']), secrets.token_urlsafe(24)))
                changed = changed or bool(updated.rowcount)
            if changed:
                db.execute('UPDATE submissions SET needs_review = 1 WHERE athlete = ?', (uid,))
        elif action in ('submit', 'confirm-application-sharing') and role == 'athlete':
            if data.get('confirm_full_profile') is not True:
                raise ValueError('Confirm full-profile sharing first.')
            if action == 'submit':
                cursor = db.execute("INSERT OR IGNORE INTO submissions(athlete, coach, full_profile) "
                                    "SELECT ?, id, 1 FROM users WHERE id = ? AND role = 'coach' "
                                    'AND coach_verified_at IS NOT NULL', (uid, data['id']))
            else:
                cursor = db.execute('UPDATE submissions SET full_profile = 1, needs_review = 1 '
                                    'WHERE athlete = ? AND coach = ? AND full_profile = 0 AND EXISTS '
                                    '(SELECT 1 FROM users WHERE id = submissions.coach AND coach_verified_at IS NOT NULL)',
                                    (uid, data['id']))
            if not cursor.rowcount:
                raise ValueError('This application is unavailable or has already been confirmed.')
        elif action == 'withdraw' and role == 'athlete':
            db.execute('DELETE FROM submissions WHERE athlete = ? AND coach = ?', (uid, data['id']))
        elif action == 'accept-offer' and role == 'athlete':
            season = json.loads(user['data']).get('graduation_year')
            if season is None:
                raise ValueError('Set your graduation year on your profile before accepting an offer.')
            cursor = db.execute("UPDATE submissions SET accepted_season = ?, needs_review = 1 WHERE athlete = ? AND coach = ? "
                                "AND review = 'Offered' AND accepted_season IS NULL AND EXISTS "
                                '(SELECT 1 FROM users WHERE id = submissions.coach AND coach_verified_at IS NOT NULL)',
                                (season, uid, data['id']))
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
        return {}, None

    def change_results(self, db, user, action, data):
        uid = user['id']
        if action == 'save-result':
            progression.save(db, uid, data)
        elif action == 'delete-result':
            progression.delete(db, uid, data['id'])
        else:
            results = progression.load(db, uid)
            profile = json.loads(user['data'])
            result = next((item for item in results if item['id'] == data['id']), None)
            if result is None or result['id'] not in progression.new_prs(results, profile):
                raise ValueError('This result is unavailable or no better than your listed PR.')
            profile.setdefault('seasonal_marks', {}).setdefault(result['season'], {})[result['event']] = result['mark']
            db.execute('UPDATE users SET data = ? WHERE id = ?', (json.dumps(profile), uid))
        db.execute('UPDATE submissions SET needs_review = 1 WHERE athlete = ?', (uid,))

    def find_programs(self, db, user, data):
        category = json.loads(user['data'])['category']
        answers = finder.read_answers(data)
        rows = db.execute("SELECT id, data FROM users WHERE role = 'coach' AND coach_verified_at IS NOT NULL ORDER BY id")
        return {'results': [{'id': row['id'], **finder.evaluate(json.loads(row['data']), category, answers)} for row in rows]}

    def administer(self, db, uid, action, data):
        if action == 'issue-coach-code':
            return {'code': issue_coach_code(db, uid, data)}
        now = int(time.time())
        if action == 'revoke-coach-code':
            cursor = db.execute('UPDATE coach_codes SET revoked_at = ? WHERE id = ? '
                                'AND used_at IS NULL AND revoked_at IS NULL AND expires > ?', (now, data['id'], now))
        elif action == 'decline-coach-request':
            cursor = db.execute("UPDATE coach_requests SET status = 'Declined' WHERE id = ? AND status = 'Pending'",
                                (data['id'],))
        elif action == 'update-issue':
            status = option(data['status'], SUPPORT_STATUSES)
            reply = clean(data.get('reply', ''), 3000)
            cursor = db.execute('UPDATE support_issues SET status = ?, reply = ?, updated = ? WHERE id = ?',
                                (status, reply, now, data['id']))
        else:
            raise PermissionError('This action is unavailable for your account.')
        if not cursor.rowcount:
            raise ValueError('This item is unavailable or has already been handled.')
        return {}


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
            submission_year = today.year - submission_year_offsets[index]
            athlete = create_account(db, email, secrets.token_urlsafe(24), 'athlete', save_profile({
                'name': f'{first_name} {last_name}', 'category': 'Women', 'level': 'NCAA DIII',
                'marks': marks, 'gpa': gpas[variant % len(gpas)],
                'sat': 1080 + 40 * (variant % 10) if variant % 3 == 0 else None,
                'act': 21 + variant % 10 if variant % 3 == 1 else None,
                'contact': email, 'discover': index % 3 != 1,
                'high_school': 'Example High School', 'club_team': 'Example Track Club',
                'hometown': 'Example City', 'graduation_year': submission_year,
                'search_visible': ['marks', 'academic', 'overall'],
            }))
            submitted_on = min(date(submission_year, group + 1, 2 * index + 1), today)
            created = f'{submitted_on} {index + 8:02d}:{group * 5:02d}:00'
            review = REVIEW_STATUSES[variant % len(REVIEW_STATUSES)]
            db.execute('INSERT INTO submissions (athlete, coach, created, review, needs_review, full_profile) VALUES (?, ?, ?, ?, ?, 1)',
                       (athlete, coach, created, review, review == 'Submitted'))
            seasons = [(athlete, coach, today.year - offset) for offset in roster_year_offsets.get(index, ())]
            db.executemany('INSERT INTO roster (athlete, coach, season) VALUES (?, ?, ?)', seasons)


def seed_demo_results(db):
    """Give fictional demo athletes two seasons of results that end at their listed marks."""
    if db.execute('SELECT 1 FROM athlete_results').fetchone():
        return
    today = date.today()
    last = today.year if today >= date(today.year, 6, 1) else today.year - 1
    # Percent away from the listed mark at each meet, oldest first.
    paths = ((5.2, 4.1, 4.6, 3.0, 2.6, .9, 1.4, 0), (3.8, 4.4, 2.1, 2.5, 2.9, 1.2, 0, .6), (2.4, 1.9, 2.2, 1.1, 0, .8, 1.5, 1.2))
    athletes = db.execute("SELECT id, data FROM users WHERE role = 'athlete' AND "
                          "(email = 'runner@example.test' OR email LIKE 'mock-athlete-%@example.test') ORDER BY id")
    for position, row in enumerate(athletes.fetchall()):
        profile = json.loads(row['data'])
        marks = [(event, value, 'outdoor') for event, value in profile['marks'].items()]
        marks += [(event, value, season) for season, entries in profile.get('seasonal_marks', {}).items()
                  for event, value in entries.items()]
        for offset, (event, best, season) in enumerate(marks):
            path = paths[(position + offset) % len(paths)]
            sign = 1 if EVENTS[event] == 'seconds' else -1
            for index, gap in enumerate(path):
                year, meet = last - 1 + index // 4, index % 4
                month = (1, 1, 2, 3)[meet] if season == 'indoor' else (3, 4, 4, 5)[meet]
                db.execute('INSERT INTO athlete_results (athlete, event, season, mark, date, meet) VALUES (?, ?, ?, ?, ?, ?)',
                           (row['id'], event, season, round(best * (1 + sign * gap / 100), 2),
                            date(year, month, (8, 24, 27, 16)[meet] - position % 5).isoformat(),
                            ('Example Opener', 'Example Invitational', 'Example Relays', 'Example Championships')[meet]))


def seed_demo_timeline(db, coach):
    if db.execute('SELECT 1 FROM contact_events').fetchone():
        return
    today, now = date.today(), int(time.time())
    applicants = db.execute("SELECT s.athlete FROM submissions s JOIN users u ON u.id = s.athlete WHERE s.coach = ? "
                            "AND u.email LIKE 'mock-athlete-%@example.test' ORDER BY s.athlete LIMIT 9", (coach,)).fetchall()
    history = (
        (('call', -1, 'Talked through training volume and class schedule.', 1), ('message', -9, 'Sent the program overview.', 1),
         ('meet', -30, 'Watched the final. Strong last 50 meters.', 0), ('visit', 12, 'Campus tour and practice.', 'athlete')),
        (('message', 0, 'Asked for a current transcript.', 1), ('visit', 20, 'Weekend visit with the team.', 'athlete')),
        (('call', -4, 'Introductory call with the family.', 1),),
        (('meet', -16, 'Scouted at Example Invitational.', 0), ('message', -20, 'Shared the travel schedule.', 1)),
        (('visit', 9, 'Junior day.', 'coach'), ('call', -12, 'Discussed event group fit.', 0)),
    )
    for row, entries in zip(applicants, history):
        for kind, days, summary, detail in entries:
            visit = kind == 'visit'
            db.execute('INSERT INTO contact_events (athlete, coach, kind, date, summary, shared, visit_status, proposed_by, created) '
                       'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
                       (row['athlete'], coach, kind, (today + timedelta(days=days)).isoformat(), summary, 1 if visit else detail,
                        'Proposed' if visit else None, detail if visit else None, now))
    if applicants:
        db.execute('INSERT INTO coach_notes (athlete, coach, body, created) VALUES (?, ?, ?, ?)',
                   (applicants[0]['athlete'], coach, 'Fictional note: compare with the current sprint group before an offer.', now))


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
            ('admin@example.test', 'administrator', {'name': 'Demo Administrator'}),
        ]
        for email, role, data in entries:
            if not db.execute('SELECT 1 FROM users WHERE email = ?', (email,)).fetchone():
                create_account(db, email, 'track-demo-2026', role, data)
        for email, conference, region in (('coach@example.test', 'Ridgeline Conference', 'Northeast'),
                                          ('harbor@example.test', 'Harbor Conference', 'Mid-Atlantic')):
            row = db.execute("SELECT id, data FROM users WHERE email = ? AND role = 'coach' "
                             'AND coach_verified_at IS NULL', (email,)).fetchone()
            if row:
                program = {**json.loads(row['data']), 'conference': conference, 'region': region}
                db.execute('UPDATE users SET data = ?, coach_verified_at = ? WHERE id = ?',
                           (json.dumps(program), int(time.time()), row['id']))
        coach = db.execute("SELECT id FROM users WHERE email = ? AND role = 'coach'",
                           ('coach@example.test',)).fetchone()
        if coach:
            seed_demo_recruits(db, coach['id'])
        seed_demo_results(db)
        if coach:
            seed_demo_timeline(db, coach['id'])


def main():
    global DB, DEMO, RESET_SMTP, PUBLIC_URL
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--db', type=Path)
    parser.add_argument('--demo', action='store_true')
    parser.add_argument('--add-admin', metavar='EMAIL', help='Create an administrator account and exit.')
    parser.add_argument('--import-championship-results', type=Path, metavar='CSV',
                        help='Import advancement results and exit.')
    parser.add_argument('--import-championship-affiliations', type=Path, metavar='CSV',
                        help='Import school conference and regional affiliations and exit.')
    args = parser.parse_args()
    importing = args.import_championship_results is not None or args.import_championship_affiliations is not None
    if importing and args.add_admin:
        parser.error('Run benchmark imports and administrator setup separately.')
    DEMO = args.demo
    DB = args.db or (ROOT / 'demo.sqlite3' if DEMO else DB)
    initialize()
    if importing:
        try:
            with closing(connect()) as db:
                benchmarks, affiliations = championships.import_files(
                    db, args.import_championship_results, args.import_championship_affiliations)
        except (OSError, ValueError, csv.Error, sqlite3.Error) as error:
            parser.error(str(error))
        print(f'Imported {benchmarks} championship benchmarks and {affiliations} program affiliations.')
        return
    if args.add_admin:
        try:
            data = {'name': clean(input('Administrator name: '), 80, True)}
            password = getpass('Administrator password: ')
            if password != getpass('Confirm password: '):
                raise ValueError('The passwords do not match.')
            with closing(connect()) as db, db:
                create_account(db, args.add_admin, password, 'administrator', data)
        except ValueError as error:
            parser.error(str(error))
        print('Administrator account created.')
        return
    if DEMO:
        seed()
    else:
        try:
            RESET_SMTP = password_reset.SMTPSettings.from_environment()
        except ValueError as error:
            parser.error(str(error))
    PUBLIC_URL = f'http://127.0.0.1:{args.port}'
    if not DEMO and os.environ.get('TRACKSPOT_PUBLIC_URL'):
        PUBLIC_URL = os.environ['TRACKSPOT_PUBLIC_URL'].strip().rstrip('/')
        try:
            url = urlsplit(PUBLIC_URL)
            valid = (url.hostname and url.username is None and url.path == '' and not url.query and not url.fragment
                     and not any(char.isspace() or ord(char) < 32 or char == '\\' for char in PUBLIC_URL)
                     and (url.scheme == 'https' or (url.scheme == 'http' and url.hostname in ('localhost', '127.0.0.1'))))
        except ValueError:
            valid = False
        if not valid:
            parser.error('Set TRACKSPOT_PUBLIC_URL to the site origin, such as https://trackspot.example.org.')
    with ThreadingHTTPServer(('127.0.0.1', args.port), Handler) as server:
        print(f'Recruit Tracker at http://127.0.0.1:{args.port}', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
