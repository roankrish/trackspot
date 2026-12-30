from datetime import date, timedelta
import json
import unittest

from helpers import RecruitingTestCase


TODAY = date.today()
NOTE = 'PRIVATE-NOTE-PHRASE'
HIDDEN = 'HIDDEN-ENTRY-PHRASE'


def day(offset):
    return (TODAY + timedelta(days=offset)).isoformat()


class TimelineTest(RecruitingTestCase):
    def setUp(self):
        super().setUp()
        self.coach_id, self.coach = self.add_coach('Example College')
        self.other_id, self.other_coach = self.add_coach('Other College')
        self.athlete_id, self.runner = self.add_athlete('Example Runner', discover=True, search_visible=['marks'])
        _, self.stranger = self.add_athlete('Other Runner')
        self.apply(self.runner, self.coach_id)

    def coach_view(self):
        return self.request(f'timeline/{self.athlete_id}', session=self.coach)[1]

    def athlete_view(self):
        return self.request(f'timeline/{self.coach_id}', session=self.runner)[1]

    def add(self, kind='call', offset=0, session=None, status=200, **values):
        return self.request('timeline-add', {'id': self.athlete_id, 'kind': kind, 'date': day(offset), 'summary': 'Text', **values},
                            session or self.coach, status)

    def test_private_notes_and_entries_never_reach_an_athlete(self):
        self.request('note-add', {'id': self.athlete_id, 'body': NOTE}, self.coach)
        self.add(summary=HIDDEN)
        self.add('meet', -3, summary=HIDDEN, shared='yes')
        self.add('message', -1, summary='Shared text', shared=True)
        self.assertIn(NOTE, json.dumps(self.coach_view()))
        self.assertIn(HIDDEN, json.dumps(self.coach_view()))

        note, = self.coach_view()['notes']
        hidden = [entry for entry in self.coach_view()['entries'] if entry['summary'] == HIDDEN]
        self.assertEqual([entry['shared'] for entry in hidden], [0, 0])
        for session in (self.runner, self.stranger):
            responses = [self.request(path, session=session, status=None)[1] for path in (
                'state', 'timeline', f'timeline/{self.coach_id}', f'timeline/{self.other_id}', f'timeline/{self.athlete_id}',
                f'progression/{self.athlete_id}')]
            responses.append(self.request('find-programs', {'events': ['200m']}, session)[1])
            for action, data in (('note-add', {'id': self.athlete_id, 'body': 'x'}), ('note-delete', {'entry': note['id']}),
                                 ('timeline-share', {'entry': hidden[0]['id'], 'shared': True}),
                                 ('timeline-delete', {'entry': hidden[0]['id']}),
                                 ('visit-respond', {'entry': hidden[0]['id'], 'response': 'Confirmed'}),
                                 ('visit-cancel', {'entry': hidden[0]['id']})):
                code, response = self.request(action, data, session, None)
                self.assertIn(code, (400, 403), action)
                responses.append(response)
            text = json.dumps(responses)
            self.assertNotIn(NOTE, text)
            self.assertNotIn(HIDDEN, text)
            self.assertNotIn('"notes"', text)
        self.assertEqual(len(self.coach_view()['notes']), 1)

        athlete = self.athlete_view()
        self.assertEqual([(entry['kind'], entry['summary']) for entry in athlete['entries']],
                         [('application', ''), ('message', 'Shared text')])
        self.assertNotIn('shared', athlete['entries'][1])
        thread, = self.request('timeline', session=self.runner)[1]['threads']
        self.assertEqual(thread['count'], 2)

    def test_other_coaches_cannot_read_or_change_a_timeline(self):
        self.request('note-add', {'id': self.athlete_id, 'body': NOTE}, self.coach)
        self.add(summary=HIDDEN)
        note, entry = self.coach_view()['notes'][0]['id'], self.coach_view()['entries'][0]['id']
        self.request(f'timeline/{self.athlete_id}', session=self.other_coach, status=404)
        self.assertEqual(self.request('timeline', session=self.other_coach)[1]['threads'], [])
        self.add(session=self.other_coach, status=400)
        self.request('note-add', {'id': self.athlete_id, 'body': 'x'}, self.other_coach, 400)
        self.request('note-delete', {'entry': note}, self.other_coach, 400)
        self.request('timeline-delete', {'entry': entry}, self.other_coach, 400)
        self.request('timeline-share', {'entry': entry, 'shared': True}, self.other_coach, 400)
        self.request('timeline', status=403)
        self.request('timeline', session=self.admin, status=403)

        self.apply(self.runner, self.other_id)
        self.assertNotIn(NOTE, json.dumps(self.request(f'timeline/{self.athlete_id}', session=self.other_coach)[1]))

    def test_sharing_can_be_changed_and_entries_deleted(self):
        self.add(summary='Later shared')
        entry = next(item for item in self.coach_view()['entries'] if item['kind'] == 'call')
        self.request('timeline-share', {'entry': entry['id'], 'shared': True}, self.coach)
        self.assertIn('Later shared', json.dumps(self.athlete_view()))
        self.request('timeline-share', {'entry': entry['id'], 'shared': False}, self.coach)
        self.assertNotIn('Later shared', json.dumps(self.athlete_view()))
        self.request('timeline-delete', {'entry': entry['id']}, self.coach)
        self.assertEqual(len(self.coach_view()['entries']), 1)

    def test_visits_need_the_other_side_to_confirm(self):
        self.add('visit', 5, session=self.coach)
        visit = next(item for item in self.athlete_view()['entries'] if item['kind'] == 'visit')
        self.assertTrue(visit['can_respond'])
        self.request('visit-respond', {'entry': visit['id'], 'response': 'Confirmed'}, self.coach, 400)
        self.request('visit-respond', {'entry': visit['id'], 'response': 'Maybe'}, self.runner, 400)
        self.request('visit-respond', {'entry': visit['id'], 'response': 'Confirmed'}, self.stranger, 400)
        self.add('visit', 6, status=400)
        self.request('visit-respond', {'entry': visit['id'], 'response': 'Confirmed'}, self.runner)
        self.request('visit-respond', {'entry': visit['id'], 'response': 'Declined'}, self.runner, 400)
        self.request('timeline-delete', {'entry': visit['id']}, self.coach, 400)
        self.request('visit-cancel', {'entry': visit['id']}, self.coach)
        self.assertEqual({item['visit_status'] for item in self.athlete_view()['entries']}, {None, 'Canceled'})

        self.request('timeline-add', {'id': self.coach_id, 'kind': 'visit', 'date': day(3)}, self.runner)
        self.request('timeline-add', {'id': self.other_id, 'kind': 'visit', 'date': day(3)}, self.runner, 400)
        self.request('timeline-add', {'id': self.coach_id, 'kind': 'call', 'date': day(0), 'summary': 'x'}, self.runner, 400)
        self.assertEqual(self.state(self.coach)['visits_waiting'], 1)

    def test_dates_and_text_are_validated(self):
        self.add('call', 1, status=400)
        self.add('visit', -1, status=400)
        self.add('meet', 5)
        self.add('fax', status=400)
        self.add(summary='  ', status=400)
        self.add(summary='x' * 1001, status=400)
        self.request('note-add', {'id': self.athlete_id, 'body': ''}, self.coach, 400)

    def test_withdrawing_hides_history_and_reapplying_restores_it(self):
        self.request('note-add', {'id': self.athlete_id, 'body': NOTE}, self.coach)
        self.request('withdraw', {'id': self.coach_id}, self.runner)
        self.request(f'timeline/{self.athlete_id}', session=self.coach, status=404)
        self.request(f'timeline/{self.coach_id}', session=self.runner, status=404)
        self.add(status=400)
        self.apply(self.runner, self.coach_id)
        self.assertEqual(self.coach_view()['notes'][0]['body'], NOTE)


if __name__ == '__main__':
    unittest.main()
