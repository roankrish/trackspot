"""Accounts shared by the redesign tests."""
from contextlib import closing
import json

import app
from test_coach_verification import PASSWORD, TrackerTestCase


class RecruitingTestCase(TrackerTestCase):
    def add_coach(self, name, **program):
        email = name.lower().replace(' ', '-') + '@school.test'
        with closing(app.connect()) as db, db:
            data = {**app.save_program({'name': name, 'category': 'Women', 'level': 'NCAA DIII', 'events': {}, 'scores': {},
                                        **{key: program.pop(key) for key in ('events', 'scores', 'level', 'category') if key in program}}),
                    **program}
            coach = app.create_account(db, email, PASSWORD, 'coach', data)
            db.execute('UPDATE users SET coach_verified_at = 1 WHERE id = ?', (coach,))
        return coach, self.login(email, 'coach')

    def add_athlete(self, name, **profile):
        email = name.lower().replace(' ', '-') + '@school.test'
        with closing(app.connect()) as db, db:
            athlete = app.create_account(db, email, PASSWORD, 'athlete', app.save_profile(
                {'name': name, 'category': 'Women', 'level': 'NCAA DIII', 'marks': {}, **profile}))
        return athlete, self.login(email, 'athlete')

    def apply(self, athlete_session, coach):
        self.request('submit', {'id': coach, 'confirm_full_profile': True}, athlete_session)

    def stored(self, user):
        with closing(app.connect()) as db:
            return json.loads(db.execute('SELECT data FROM users WHERE id = ?', (user,)).fetchone()['data'])
