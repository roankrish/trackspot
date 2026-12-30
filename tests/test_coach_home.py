import unittest

from helpers import RecruitingTestCase


class CoachHomeTest(RecruitingTestCase):
    def test_roster_target_is_validated_and_survives_other_saves(self):
        _, coach = self.add_coach('Example College')
        self.assertNotIn('roster_target', self.state(coach)['data'])
        for target in (0, 501, 2.5, 'many', True):
            self.request('save-roster-target', {'target': target}, coach, 400)
        self.request('save-roster-target', {'target': '40'}, coach)
        self.request('save', {'category': 'Women', 'events': {'800m': '2:20'}, 'scores': {}, 'margin': 10}, coach)
        self.request('save-program-page', {'location': 'Town'}, coach)
        self.assertEqual(self.state(coach)['data']['roster_target'], 40)
        self.request('save-roster-target', {'target': ''}, coach)
        self.assertIsNone(self.state(coach)['data']['roster_target'])

    def test_athletes_cannot_set_or_see_the_target(self):
        _, coach = self.add_coach('Example College')
        _, athlete = self.add_athlete('Example Runner')
        self.request('save-roster-target', {'target': 37}, coach)
        self.request('save-roster-target', {'target': 5}, athlete, 403)
        self.assertNotIn('roster_target', str(self.state(athlete)))

    def test_visits_waiting_counts_only_replies_the_coach_owes(self):
        coach_id, coach = self.add_coach('Example College')
        first, first_session = self.add_athlete('First Runner')
        second, second_session = self.add_athlete('Second Runner')
        for session in (first_session, second_session):
            self.apply(session, coach_id)
        day = self.future()
        self.request('timeline-add', {'id': coach_id, 'kind': 'visit', 'date': day}, first_session)
        self.request('timeline-add', {'id': second, 'kind': 'visit', 'date': day}, coach)
        self.assertEqual(self.state(coach)['visits_waiting'], 1)
        self.assertEqual(self.state(first_session)['visits_waiting'], 0)
        self.assertEqual(self.state(second_session)['visits_waiting'], 1)
        waiting = [item['id'] for item in self.request('timeline', session=coach)[1]['threads'] if item['visit_waiting']]
        self.assertEqual(waiting, [first])

    def future(self):
        from datetime import date, timedelta
        return (date.today() + timedelta(days=10)).isoformat()


if __name__ == '__main__':
    unittest.main()
