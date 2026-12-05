import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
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


class RecruitingSeasonTest(TrackerTestCase):
    def test_graduation_year_sets_offer_and_roster_season(self):
        athlete = self.athlete()
        _, invitation = self.request('issue-coach-code', AFFILIATION, self.admin)
        _, coach_login = self.request('register-coach', {'email': AFFILIATION['email'], 'code': invitation['code'],
                                                        'password': PASSWORD})
        coach = coach_login['session']
        program, = self.state(athlete)['programs']
        profile = self.state(athlete)['data']
        with closing(app.connect()) as db, db:
            db.execute("UPDATE users SET data = ? WHERE role = 'athlete'",
                       (json.dumps({**profile, 'expected_season': 2030}),))
        self.request('submit', {'id': program['id'], 'confirm_full_profile': True}, athlete)
        application, = self.state(coach)['submissions']
        self.request('review', {'id': application['id'], 'review': 'Offered'}, coach)
        self.assertIsNone(self.state(athlete)['submissions'][0]['season'])
        self.assertIsNone(self.state(coach)['submissions'][0]['season'])
        _, failure = self.request('accept-offer', {'id': program['id']}, athlete, 400)
        self.assertIn('graduation year', failure['error'])

        self.request('save', {**profile, 'graduation_year': '2029', 'expected_season': 2031}, athlete)
        self.assertNotIn('expected_season', self.state(athlete)['data'])
        self.assertEqual(self.state(athlete)['submissions'][0]['season'], 2029)
        self.assertEqual(self.state(coach)['submissions'][0]['season'], 2029)
        self.request('accept-offer', {'id': program['id']}, athlete)
        self.assertEqual(self.state(athlete)['submissions'][0]['accepted_season'], 2029)
        self.request('roster-add', {'id': application['id']}, coach)

        self.request('save', {**profile, 'graduation_year': 2030}, athlete)
        coach_state = self.state(coach)
        self.assertEqual(coach_state['submissions'][0]['season'], 2029)
        self.assertEqual(coach_state['roster'][str(application['id'])], [2029])


class ApplicationSharingTest(TrackerTestCase):
    def programs(self):
        for affiliation in (AFFILIATION, {**AFFILIATION, 'email': 'other@school.test', 'school': 'Other College'}):
            _, invitation = self.request('issue-coach-code', affiliation, self.admin)
            _, account = self.request('register-coach', {'email': affiliation['email'], 'code': invitation['code'],
                                                         'password': PASSWORD})
            yield account['session']

    def add_outdoor_cutoffs(self, division):
        with closing(app.connect()) as db, db:
            years = app.championships.ChampionshipHistory(db, date.today()).years['outdoor']
            db.executemany('INSERT INTO championship_benchmarks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                           [(year, 'outdoor', division.lower(), 'division', '', 'Women', '800m',
                             f'meet{year}', 'Preliminaries', 'https://results.example.test', 140, 140) for year in years])

    def test_seasonal_marks_and_championship_fit_follow_sharing(self):
        athlete = self.athlete()
        coach, _ = self.programs()
        program, *_ = self.state(athlete)['programs']
        self.request('save', {'category': 'Women', 'events': {'800m': 143}, 'scores': {}}, coach)
        self.add_outdoor_cutoffs(program['level'])

        profile = {**self.state(athlete)['data'], 'marks': {'800m': 150}, 'discover': True,
                   'search_visible': ['marks', 'overall']}
        self.request('save', profile, athlete)
        self.request('submit', {'id': program['id'], 'confirm_full_profile': True}, athlete)
        current, = self.state(coach)['submissions']
        self.assertEqual(current['details']['marks'], {'800m': 150})
        self.assertIsNone(current['scores']['athletic'])

        profile.update(marks={}, seasonal_marks={'indoor': {'800m': '2:30'}, 'outdoor': {'800m': '2:21'}})
        self.request('save', profile, athlete)
        refreshed = self.state(athlete)
        self.assertEqual(refreshed['data']['seasonal_marks'], {'indoor': {'800m': 150}, 'outdoor': {'800m': 141}})
        fit = refreshed['programs'][0]['athletic_fit']
        self.assertEqual((fit['event'], fit['season'], fit['score']), ('800m', 'outdoor', 77.1))
        saved = self.state(coach)
        application, = saved['submissions']
        result, = saved['athletes']
        self.assertEqual(application['scores']['overall'], 100)
        self.assertEqual(application['athletic_fit'], fit)
        self.assertEqual(result['athletic_fit'], fit)
        self.assertEqual(result['details']['seasonal_marks'], refreshed['data']['seasonal_marks'])
        self.assertEqual(result['disciplines'], ['Middle distance'])

        profile.pop('seasonal_marks')
        self.request('save', {**profile, 'search_visible': ['overall']}, athlete)
        result, = self.state(coach)['athletes']
        self.assertEqual(result['details'], {})
        self.assertEqual(result['scores'], {})
        self.assertNotIn('athletic_fit', result)
        self.assertEqual(self.state(athlete)['data']['seasonal_marks'], refreshed['data']['seasonal_marks'])

    def test_coaches_can_switch_either_recruiting_score_off_for_their_program(self):
        athlete = self.athlete()
        coach, other_coach = self.programs()
        program, other = self.state(athlete)['programs']
        self.add_outdoor_cutoffs(program['level'])
        standards = {'category': 'Women', 'events': {'800m': 125}, 'scores': {'overall': 95}}
        self.request('save', standards, coach)
        profile = {**self.state(athlete)['data'], 'seasonal_marks': {'outdoor': {'800m': 143}},
                   'discover': True, 'search_visible': ['marks', 'overall']}
        self.request('save', profile, athlete)
        self.request('submit', {'id': program['id'], 'confirm_full_profile': True}, athlete)

        def check(athletic, overall):
            options = {'athletic': athletic, 'overall': overall}
            state = self.state(coach)
            self.assertEqual(state['data']['recruiting_scores'], options)
            application, = state['submissions']
            search, = state['athletes']
            for item in (application, search):
                self.assertEqual(('athletic' in item['scores'], 'overall' in item['scores']), (athletic, overall))
                self.assertEqual(item['scores'].get('athletic'), 71.4 if athletic else None)
                self.assertEqual(item['scores'].get('overall'), 85.6 if overall else None)
                self.assertEqual('athletic_fit' in item, athletic)
            self.assertEqual(application['status'], 'Not currently viable')
            by_id = {item['id']: item for item in self.state(athlete)['programs']}
            self.assertEqual('athletic_fit' in by_id[program['id']], athletic)
            self.assertIn('athletic_fit', by_id[other['id']])
            self.assertEqual(self.state(other_coach)['data']['recruiting_scores'], {'athletic': True, 'overall': True})

        check(True, True)
        self.request('save-recruiting-scores', {'athletic': False, 'overall': False}, athlete, 403)
        self.request('save-recruiting-scores', {'athletic': 'false', 'overall': True}, coach, 400)
        for athletic, overall in ((False, True), (True, False), (False, False), (True, True)):
            self.request('save-recruiting-scores', {'athletic': athletic, 'overall': overall}, coach)
            self.request('save', {**standards, 'category': 'Men'}, coach)
            check(athletic, overall)

    def test_academic_display_is_coach_only_and_respects_shared_gpa(self):
        athlete = self.athlete()
        coach, other_coach = self.programs()
        program, _ = self.state(athlete)['programs']
        profile = {**self.state(athlete)['data'], 'gpa': 2.3, 'sat': 1600,
                   'discover': True, 'search_visible': ['gpa', 'academic', 'overall']}
        self.request('save', profile, athlete)
        self.request('save', {'category': 'Women', 'events': {}, 'scores': {'academic': 70}}, coach)
        self.request('submit', {'id': program['id'], 'confirm_full_profile': True}, athlete)
        athlete_state = self.state(athlete)
        self.assertNotIn('academic', athlete_state)
        self.assertEqual(athlete_state['data']['gpa'], 2.3)

        state = self.state(coach)
        self.assertEqual(state['data']['academic_display'], 'index')
        self.assertEqual(state['submissions'][0]['scores']['academic'], 72)
        self.assertNotIn('eligible', state['submissions'][0]['scores'])

        switches = {'athletic': True, 'overall': True}
        settings = {**switches, 'academic_display': 'eligibility'}
        self.request('save-recruiting-scores', settings, athlete, 403)
        self.request('save-recruiting-scores', {**switches, 'academic_display': 'both'}, coach, 400)
        self.request('save-recruiting-scores', settings, coach)
        self.request('save-recruiting-scores', switches, coach)
        self.assertEqual(self.state(coach)['data']['academic_display'], 'eligibility')
        self.assertEqual(self.state(other_coach)['data']['academic_display'], 'index')
        self.assertEqual(self.state(other_coach)['athletes'][0]['scores']['academic'], 72)

        for gpa, eligibility in ((2.3, True), (2.29, False), (None, None)):
            self.request('save', {**profile, 'gpa': gpa}, athlete)
            state = self.state(coach)
            for item in (state['submissions'][0], state['athletes'][0]):
                self.assertIs(item['scores']['eligible'], eligibility)
                self.assertNotIn('academic', item['scores'])
            if gpa == 2.3:
                self.assertEqual(state['submissions'][0]['scores']['overall'], 100)
                self.assertEqual(state['submissions'][0]['status'], 'Meets standards')

        self.request('save', {**profile, 'search_visible': ['academic']}, athlete)
        state = self.state(coach)
        self.assertNotIn('eligible', state['athletes'][0]['scores'])
        self.assertIs(state['submissions'][0]['scores']['eligible'], True)
        self.request('save', {**profile, 'search_visible': ['gpa']}, athlete)
        self.assertIs(self.state(coach)['athletes'][0]['scores']['eligible'], True)
        self.assertNotIn('academic', self.state(other_coach)['athletes'][0]['scores'])

    def test_new_application_shares_the_full_profile_with_the_receiving_program(self):
        athlete = self.athlete()
        coach, other_coach = self.programs()
        program, _ = self.state(athlete)['programs']
        profile = {**self.state(athlete)['data'], 'level': 'NCAA DI', 'marks': {'800m': 141}, 'gpa': 3.8,
                   'sat': 1390, 'act': 31, 'contact': 'recruiting@school.test', 'phone': '555-0100',
                   'height_inches': 70, 'high_school': 'Example High', 'club_team': 'Example Track Club',
                   'hometown': 'Example City', 'graduation_year': 2029, 'discover': True, 'search_visible': []}
        self.request('save', profile, athlete)
        self.request('submit', {'id': program['id']}, athlete, 400)
        self.request('submit', {'id': program['id'], 'confirm_full_profile': 'true'}, athlete, 400)
        self.assertEqual(self.state(coach)['submissions'], [])
        self.request('submit', {'id': program['id'], 'confirm_full_profile': True}, athlete)
        self.assertTrue(self.state(athlete)['submissions'][0]['full_profile'])
        application, = self.state(coach)['submissions']
        for field in ('marks', 'gpa', 'sat', 'act', 'contact', 'phone', 'height_inches', 'high_school', 'club_team',
                      'hometown', 'graduation_year'):
            self.assertEqual(application['details'][field], profile[field])
        self.assertEqual(application['details']['target_division'], profile['level'])
        self.assertEqual(application['season'], 2029)
        self.assertIsNotNone(application['scores']['academic'])
        self.assertNotIn('email', application['details'])

        self.request('save', {**profile, 'application_visible': [], 'gpa': 3.9}, athlete)
        self.assertEqual(self.state(coach)['submissions'][0]['details']['gpa'], 3.9)
        self.assertEqual(self.state(coach)['athletes'][0]['details'], {})
        self.assertEqual(self.state(other_coach)['athletes'][0]['details'], {})
        self.assertEqual(self.state(other_coach)['submissions'], [])
        self.request('withdraw', {'id': program['id']}, athlete)
        self.assertEqual(self.state(coach)['submissions'], [])

    def test_earlier_application_expands_only_after_separate_confirmation(self):
        athlete = self.athlete()
        coach, other_coach = self.programs()
        profile = {**self.state(athlete)['data'], 'gpa': 3.7, 'height_inches': 69, 'application_visible': ['height_inches']}
        with closing(app.connect()) as db, db:
            db.execute("UPDATE users SET data = ? WHERE role = 'athlete'", (json.dumps(profile),))
            db.execute("INSERT INTO submissions (athlete, coach, review, accepted_season, needs_review) "
                       "SELECT athlete.id, coach.id, 'Offered', 2029, 0 FROM users athlete CROSS JOIN users coach "
                       "WHERE athlete.role = 'athlete' AND coach.role = 'coach'")

        program, _ = self.state(athlete)['programs']
        self.assertNotIn('application_visible', self.state(athlete)['data'])
        self.request('save', {**profile, 'gpa': 3.9, 'application_visible': ['gpa']}, athlete)
        previous = self.state(coach)['submissions'][0]
        self.assertEqual(previous['details'], {'height_inches': 69})
        self.request('confirm-application-sharing', {'id': program['id']}, athlete, 400)
        self.request('confirm-application-sharing', {'id': program['id'], 'confirm_full_profile': True}, athlete)
        updated, = self.state(coach)['submissions']
        self.assertEqual(updated['details']['gpa'], 3.9)
        self.assertEqual(updated['review'], previous['review'])
        self.assertEqual(updated['created'], previous['created'])
        self.assertEqual(updated['accepted_season'], 2029)
        self.assertTrue(updated['needs_review'])
        self.assertEqual(self.state(other_coach)['submissions'][0]['details'], {'height_inches': 69})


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
                   'discover': True, 'search_visible': ['marks']}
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
        self.request('submit', {'id': program['id'], 'confirm_full_profile': True}, athlete)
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
