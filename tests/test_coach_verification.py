import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.cookies import SimpleCookie
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch

import app
import headshots
import password_reset


PASSWORD = 'local-test-password'
AFFILIATION = {'email': 'coach@school.test', 'school': 'Example College', 'level': 'NJCAA Division II',
               'conference': 'Example Conference', 'region': 'Northeast', 'category': 'Women'}


class LocalConnection:
    def __init__(self, request):
        self.request = BytesIO(request)
        self.response = bytearray()

    def makefile(self, mode, _):
        if mode != 'rb':
            raise AssertionError(f'Unexpected mode {mode}')
        return self.request

    def sendall(self, data):
        self.response.extend(data)


class QuietHandler(app.Handler):
    def log_message(self, *args):
        pass


class TrackerTestCase(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        database = patch.object(app, 'DB', Path(directory.name) / 'tracker.sqlite3')
        database.start()
        self.addCleanup(database.stop)
        with closing(sqlite3.connect(app.DB)) as db, db:
            db.execute('CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, '
                       'hash TEXT NOT NULL, role TEXT NOT NULL, data TEXT NOT NULL)')
        app.initialize()
        app.initialize()
        with closing(app.connect()) as db, db:
            app.create_account(db, 'admin@school.test', PASSWORD, 'administrator', {'name': 'Administrator'})
        self.admin = self.login('admin@school.test', 'administrator')

    def request(self, action, data=None, session='', status=200):
        method = 'GET' if data is None else 'POST'
        body = b'' if data is None else json.dumps(data).encode()
        request = (f'{method} /api/{action} HTTP/1.1\r\nHost: localhost\r\n'
                   f'Cookie: {session}\r\nContent-Type: application/json\r\n'
                   f'Content-Length: {len(body)}\r\n\r\n').encode() + body
        connection = LocalConnection(request)
        QuietHandler(connection, ('127.0.0.1', 0), None)
        headers, payload = bytes(connection.response).split(b'\r\n\r\n', 1)
        result = payload if b'Content-Type: image/png' in headers else json.loads(payload)
        code = int(headers.split(b' ', 2)[1])
        if status is not None:
            self.assertEqual(code, status, result)
        for header in headers.decode().splitlines():
            if header.startswith('Set-Cookie: '):
                cookies = SimpleCookie(header.removeprefix('Set-Cookie: '))
                result['session'] = 'session=' + cookies['session'].value
        return code, result

    def login(self, email, role):
        _, result = self.request('login', {'email': email, 'password': PASSWORD, 'role': role})
        return result['session']

    def athlete(self):
        with closing(app.connect()) as db, db:
            data = app.save_profile({'name': 'Example Athlete', 'category': 'Women', 'level': 'NCAA DIII', 'marks': {}})
            app.create_account(db, 'athlete@school.test', PASSWORD, 'athlete', data)
        return self.login('athlete@school.test', 'athlete')

    def state(self, session):
        return self.request('state', session=session)[1]['account']


class CoachVerificationTest(TrackerTestCase):
    def issue(self, **changes):
        return self.request('issue-coach-code', {**AFFILIATION, **changes}, self.admin)[1]['code']

    def test_code_lifecycle_and_permissions(self):
        athlete = self.athlete()
        coach_request = {**AFFILIATION, 'name': 'Example Coach'}
        self.request('request-coach-code', coach_request)
        self.request('request-coach-code', coach_request)
        self.request('issue-coach-code', AFFILIATION, athlete, 403)
        self.request('issue-coach-code', AFFILIATION, status=403)
        self.assertEqual(len(self.state(self.admin)['requests']), 1)
        self.assertNotIn('requests', self.state(athlete))

        first = self.issue()
        second = self.issue()
        admin = self.state(self.admin)
        self.assertEqual(admin['requests'][0]['status'], 'Code issued')
        self.assertNotIn('digest', json.dumps(admin))
        self.assertNotIn(second, json.dumps(admin))
        self.assertEqual([item['status'] for item in admin['codes']], ['Active', 'Revoked'])
        self.request('revoke-coach-code', {'id': admin['codes'][0]['id']}, self.admin)
        expired = self.issue()
        with closing(app.connect()) as db, db:
            db.execute('UPDATE coach_codes SET expires = ? WHERE revoked_at IS NULL', (int(time.time()),))
        code = self.issue()
        signup = {'email': AFFILIATION['email'], 'password': PASSWORD, 'code': code,
                  'school': 'Other College', 'level': 'NCAA DI'}
        for invalid in (first, second, expired):
            self.request('register-coach', {**signup, 'code': invalid}, status=400)
        self.request('register-coach', {**signup, 'email': 'other@school.test'}, status=400)
        self.request('register-coach', {**signup, 'password': 'short'}, status=400)
        self.assertEqual(self.state(athlete)['programs'], [])

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: self.request('register-coach', signup, status=None), range(2)))
        self.assertEqual(sorted(status for status, _ in results), [200, 400])
        coach = next(result['session'] for status, result in results if status == 200)
        self.request('save-program-page', {'name': 'Other College', 'level': 'NCAA DI', 'location': 'Campus'}, coach)
        self.request('save', {'category': 'Women', 'events': {'800m': 145}, 'scores': {}}, coach)
        self.request('issue-coach-code', AFFILIATION, coach, 403)
        self.request('issue-coach-code', AFFILIATION, self.admin, 400)
        program, = self.state(athlete)['programs']
        self.assertEqual(program['name'], AFFILIATION['school'])
        for key in ('level', 'conference', 'region'):
            self.assertEqual(program[key], AFFILIATION[key])
        self.assertEqual(program['location'], 'Campus')
        self.assertEqual(self.state(self.admin)['codes'][0]['status'], 'Used')

    def test_existing_coach_regains_saved_program_and_roster(self):
        athlete = self.athlete()
        program = app.save_program({'name': AFFILIATION['school'], 'level': 'NCAA DIII', 'category': 'Women',
                                    'events': {'800m': 145}, 'scores': {}})
        with closing(app.connect()) as db, db:
            coach_id = app.create_account(db, AFFILIATION['email'], PASSWORD, 'coach', program)
            athlete_id = db.execute("SELECT id FROM users WHERE role = 'athlete'").fetchone()['id']
            db.execute('INSERT INTO submissions (athlete, coach, review) VALUES (?, ?, ?)',
                       (athlete_id, coach_id, 'Offered'))
            db.execute('INSERT INTO roster VALUES (?, ?, ?)', (athlete_id, coach_id, 2027))
        coach = self.login(AFFILIATION['email'], 'coach')
        self.assertTrue(self.state(coach)['needs_verification'])
        self.assertNotIn('athletes', self.state(coach))
        self.assertNotIn('submissions', self.state(coach))
        self.request('review', {'id': athlete_id, 'review': 'Closed'}, coach, 403)
        self.request('save-program-page', {'location': 'Campus'}, coach, 403)
        self.assertEqual(self.state(athlete)['programs'], [])
        self.assertFalse(self.state(athlete)['submissions'][0]['coach_verified'])
        self.request('issue-coach-code', {**AFFILIATION, 'school': 'Other College'}, self.admin, 400)
        code = self.issue()
        self.request('register-coach', {'email': AFFILIATION['email'], 'password': PASSWORD, 'code': code}, status=400)
        self.request('verify-coach', {'code': code}, athlete, 403)
        self.request('verify-coach', {'code': code.upper()}, coach)
        account = self.state(coach)
        self.assertEqual(account['data']['standards']['Women']['events'], {'800m': 145})
        self.assertEqual(account['submissions'][0]['review'], 'Offered')
        self.assertEqual(account['roster'][str(athlete_id)], [2027])
        self.assertTrue(self.state(athlete)['submissions'][0]['coach_verified'])

    def test_technical_issues_are_scoped_to_reporter_and_administrator(self):
        athlete = self.athlete()
        issue = {'subject': 'Page did not load', 'description': 'The page displayed an error.'}
        self.request('report-issue', {**issue, 'email': 'athlete@school.test'})
        self.request('report-issue', {**issue, 'email': 'other@school.test'}, athlete)
        mine, = self.state(athlete)['issues']
        signed_in, guest = self.state(self.admin)['issues']
        self.assertEqual(signed_in['id'], mine['id'])
        self.assertEqual(signed_in['email'], 'athlete@school.test')
        self.assertTrue(signed_in['signed_in'])
        self.assertFalse(guest['signed_in'])
        change = {'id': mine['id'], 'status': 'Resolved', 'reply': 'Please try again.'}
        self.request('update-issue', change, athlete, 403)
        self.request('update-issue', change, self.admin)
        updated, = self.state(athlete)['issues']
        self.assertEqual(updated['status'], change['status'])
        self.assertEqual(updated['reply'], change['reply'])


class PasswordResetTest(TrackerTestCase):
    email = 'athlete@school.test'
    new_password = 'replacement-test-password'

    def test_mail_delivery_and_single_use_reset(self):
        session = self.athlete()
        second_session = self.login(self.email, 'athlete')
        self.request('request-password-reset', {'email': self.email}, status=503)
        settings = password_reset.SMTPSettings('smtp.example.test', 587, 'sender@example.test', 'sender', 'fake')
        with patch.object(app, 'RESET_SMTP', settings), patch.object(app, 'Thread') as thread, \
                patch.object(password_reset.secrets, 'randbelow', return_value=4217):
            self.request('request-password-reset', {'email': self.email}, session, 403)
            _, known = self.request('request-password-reset', {'email': self.email.upper()})
            _, unknown = self.request('request-password-reset', {'email': 'unknown@school.test'})
            self.assertEqual(known, unknown)
            self.assertEqual(known, {'ok': True})
            self.request('request-password-reset', {'email': self.email})
            thread.assert_called_once()
            thread.return_value.start.assert_called_once()
            delivery = thread.call_args.kwargs
        with patch.object(password_reset.smtplib, 'SMTP') as smtp_factory:
            delivery['target'](*delivery['args'])
            smtp = smtp_factory.return_value.__enter__.return_value
            smtp.starttls.assert_called_once()
            smtp.login.assert_called_once_with('sender', 'fake')
            message, = smtp.send_message.call_args.args
            self.assertEqual(smtp.send_message.call_args.kwargs['to_addrs'], [self.email])
            self.assertIn('004217', message.get_content())

        reset = {'email': self.email, 'code': '004217', 'password': self.new_password}
        self.request('reset-password', reset, session, 403)
        self.request('reset-password', {**reset, 'email': 'unknown@school.test'}, status=400)
        self.request('reset-password', {**reset, 'password': 'short'}, status=400)
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: self.request('reset-password', reset, status=None), range(2)))
        self.assertEqual(sorted(status for status, _ in results), [200, 400])
        self.assertIsNone(self.state(session))
        self.assertIsNone(self.state(second_session))
        self.assertEqual(self.state(self.admin)['role'], 'administrator')
        self.request('login', {'email': self.email, 'password': PASSWORD, 'role': 'athlete'}, status=403)
        _, login = self.request('login', {'email': self.email, 'password': self.new_password, 'role': 'athlete'})
        self.assertEqual(self.state(login['session'])['data']['name'], 'Example Athlete')

    def test_resend_expiration_and_failed_attempt_limit(self):
        output = StringIO()
        with patch.object(app, 'DEMO', True), patch('sys.stdout', output), \
                patch.object(password_reset.secrets, 'randbelow', side_effect=(111111, 222222, 333333)):
            def issue_again():
                with closing(app.connect()) as db, db:
                    db.execute('UPDATE password_reset_requests SET created = ?', (int(time.time()) - 61,))
                self.request('request-password-reset', {'email': self.email})

            self.athlete()
            self.request('request-password-reset', {'email': self.email})
            self.assertIn('111111', output.getvalue())
            issue_again()
            self.assertIn('222222', output.getvalue())
            reset = {'email': self.email, 'password': self.new_password}
            self.request('reset-password', {**reset, 'code': '111111'}, status=400)
            for _ in range(password_reset.MAX_ATTEMPTS - 1):
                self.request('reset-password', {**reset, 'code': '000000'}, status=400)
            self.request('reset-password', {**reset, 'code': '222222'}, status=400)
            issue_again()
            with closing(app.connect()) as db, db:
                db.execute('UPDATE password_resets SET expires = ?', (int(time.time()),))
            self.request('reset-password', {**reset, 'code': '333333'}, status=400)
            self.login(self.email, 'athlete')


class AthleteSignupTest(TrackerTestCase):
    email = 'new-athlete@school.test'
    details = {'email': 'spoof@school.test', 'name': 'Verified Athlete', 'password': PASSWORD, 'category': 'Women'}

    def test_emailed_link_is_required_and_consumed_once(self):
        self.request('register', self.details, status=400)
        self.request('request-athlete-verification', {'email': self.email}, status=503)
        settings = password_reset.SMTPSettings('smtp.example.test', 587, 'sender@example.test', '', '')
        with patch.object(app, 'RESET_SMTP', settings), patch.object(app, 'Thread') as thread, \
                patch.object(app, 'PUBLIC_URL', 'https://trackspot.example.test'):
            _, response = self.request('request-athlete-verification', {'email': self.email.upper()})
            self.assertEqual(response, {'ok': True})
            self.request('request-athlete-verification', {'email': self.email})
            thread.assert_called_once()
            delivery = thread.call_args.kwargs
        with patch.object(password_reset.smtplib, 'SMTP') as smtp_factory:
            delivery['target'](*delivery['args'])
            smtp = smtp_factory.return_value.__enter__.return_value
            message, = smtp.send_message.call_args.args
            self.assertEqual(smtp.send_message.call_args.kwargs['to_addrs'], [self.email])
            verification = re.search(r'https://trackspot\.example\.test/#verify-athlete/([\w-]{43})', message.get_content())
            self.assertIsNotNone(verification)
            token = verification[1]

        self.request('login', {'email': self.email, 'password': PASSWORD, 'role': 'athlete'}, status=403)
        proof = {'verification_token': token}
        self.assertEqual(self.request('check-athlete-link', proof)[1]['email'], self.email)
        self.assertEqual(self.request('check-athlete-link', proof)[1]['email'], self.email)
        with closing(app.connect()) as db:
            self.assertNotEqual(db.execute('SELECT digest FROM athlete_signup_links').fetchone()['digest'], token)
            self.assertIsNone(db.execute('SELECT id FROM users WHERE email = ?', (self.email,)).fetchone())

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(lambda _: self.request('register', {**self.details, **proof}, status=None), range(2)))
        self.assertEqual(sorted(status for status, _ in results), [200, 400])
        session = next(result['session'] for status, result in results if status == 200)
        self.assertEqual(self.state(session)['data']['name'], 'Verified Athlete')
        self.request('check-athlete-link', proof, status=400)
        self.request('login', {'email': self.details['email'], 'password': PASSWORD, 'role': 'athlete'}, status=403)
        with closing(app.connect()) as db:
            self.assertIsNotNone(db.execute('SELECT email_verified_at FROM users WHERE email = ?', (self.email,)).fetchone()[0])

    def test_expired_link_and_demo_delivery(self):
        output = StringIO()
        with patch.object(app, 'DEMO', True), patch('sys.stdout', output):
            self.request('request-athlete-verification', {'email': 'athlete@example.org'}, status=400)
            self.athlete()
            _, existing = self.request('request-athlete-verification', {'email': 'athlete@school.test'}, status=400)
            self.assertIn('already has an account', existing['error'])
            _, first = self.request('request-athlete-verification', {'email': self.email})
            _, second = self.request('request-athlete-verification', {'email': self.email})
        direct_link = first['demo_verification_link']
        self.assertIn(app.PUBLIC_URL + '/' + direct_link, output.getvalue())
        self.assertIn(app.PUBLIC_URL + '/' + second['demo_verification_link'], output.getvalue())
        self.assertNotEqual(direct_link, second['demo_verification_link'])
        token = direct_link.removeprefix('#verify-athlete/')
        self.assertEqual(self.request('check-athlete-link', {'verification_token': token})[1]['email'], self.email)
        with closing(app.connect()) as db, db:
            db.execute('UPDATE athlete_signup_links SET expires = ?', (int(time.time()),))
        self.request('register', {**self.details, 'verification_token': token}, status=400)

    def test_headshot_is_public_and_height_follows_sharing_preferences(self):
        athlete = self.athlete()
        _, invitation = self.request('issue-coach-code', AFFILIATION, self.admin)
        _, coach = self.request('register-coach', {'email': AFFILIATION['email'], 'code': invitation['code'], 'password': PASSWORD})
        coach = coach['session']
        program, = self.state(athlete)['programs']
        pixels = base64.b64encode(bytes((50, 75, 100, 255)) * headshots.SIZE ** 2).decode()
        profile = {**self.state(athlete)['data'], 'marks': {'800m': '2:20.5'}, 'height_inches': 70,
                   'discover': True, 'search_visible': ['marks'], 'application_visible': ['height_inches']}
        self.request('save', {**profile, 'height_inches': 999}, athlete, 400)
        self.request('save', {**profile, 'headshot': 'invalid image'}, athlete, 400)
        self.request('save', {**profile, 'headshot': pixels}, athlete)
        url = self.state(athlete)['headshot_url']
        path = url.removeprefix('/api/')
        _, image = self.request(path)
        self.assertEqual(image[:8], b'\x89PNG\r\n\x1a\n')
        self.assertNotIn(b'eXIf', image)
        self.assertIsNone(self.state(''))

        search, = self.state(coach)['athletes']
        self.assertEqual(search['details']['marks'], {'800m': 140.5})
        self.assertNotIn('height_inches', search['details'])
        self.assertEqual(search['headshot_url'], url)
        self.request('submit', {'id': program['id']}, athlete)
        submission, = self.state(coach)['submissions']
        self.assertEqual(submission['details']['height_inches'], 70)
        self.assertEqual(submission['headshot_url'], url)

        self.request('withdraw', {'id': program['id']}, athlete)
        profile.update(discover=False, search_visible=['headshot'])
        self.request('save', profile, athlete)
        self.assertEqual(self.state(athlete)['data']['search_visible'], [])
        self.assertEqual(self.state(coach)['athletes'], [])
        self.assertEqual(self.state(coach)['submissions'], [])
        self.assertEqual(self.request(path)[1], image)

        replacement = base64.b64encode(bytes((70, 60, 50, 255)) * headshots.SIZE ** 2).decode()
        self.request('save', {**profile, 'headshot': replacement}, athlete)
        new_url = self.state(athlete)['headshot_url']
        self.assertNotEqual(new_url, url)
        self.request(path, status=404)
        new_path = new_url.removeprefix('/api/')
        self.assertNotEqual(self.request(new_path)[1], image)
        self.request('save', {**profile, 'headshot': None}, athlete)
        self.assertIsNone(self.state(athlete)['headshot_url'])
        self.request(new_path, status=404)

    def test_existing_headshot_gets_a_stable_public_link(self):
        athlete = self.athlete()
        pixels = base64.b64encode(bytes((50, 75, 100, 255)) * headshots.SIZE ** 2).decode()
        image = headshots.encode(pixels)
        with closing(app.connect()) as db, db:
            db.execute('DROP TABLE athlete_headshots')
            db.execute('CREATE TABLE athlete_headshots (athlete INTEGER PRIMARY KEY REFERENCES users(id), image BLOB NOT NULL)')
            db.execute("INSERT INTO athlete_headshots SELECT id, ? FROM users WHERE role = 'athlete'", (image,))
        app.initialize()
        url = self.state(athlete)['headshot_url']
        self.assertEqual(self.request(url.removeprefix('/api/'))[1], image)
        app.initialize()
        self.assertEqual(self.state(athlete)['headshot_url'], url)
