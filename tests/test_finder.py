import unittest

from helpers import RecruitingTestCase


class FinderTest(RecruitingTestCase):
    def setUp(self):
        super().setUp()
        self.open_id, self.open_coach = self.add_coach('Open College', events={'800m': 145, 'Long Jump': 5.5},
                                                       scores={'academic': 80, 'overall': 91}, region='Northeast')
        self.quiet_id, self.quiet_coach = self.add_coach('Quiet College', events={'800m': 121.5}, scores={'academic': 97},
                                                         level='NAIA')
        _, self.runner = self.add_athlete('Example Runner')
        self.request('save-standards-sharing', {'publish': True}, self.open_coach)

    def find(self, status=200, **answers):
        _, response = self.request('find-programs', {'blank': 1, **answers}, self.runner, status)
        return response if status != 200 else {item['id']: item for item in response['results']}

    def texts(self, item):
        return [reason['text'] for reason in item['reasons']]

    def test_standards_are_private_until_a_coach_publishes_them(self):
        programs = {item['id']: item for item in self.state(self.runner)['programs']}
        self.assertEqual(programs[self.open_id]['standards'], {'events': {'800m': 145, 'Long Jump': 5.5}, 'academic': 80})
        self.assertIsNone(programs[self.quiet_id]['standards'])
        self.assertNotIn('91', str(programs))
        self.assertNotIn('121.5', str(self.state(self.runner)))
        quiet = self.find(marks={'800m': 300}, events=['800m'], gpa=1)[self.quiet_id]
        self.assertTrue(quiet['match'])
        self.assertEqual(quiet['reasons'], [{'question': 'standards', 'matches': None, 'text': 'Standards not published'}])

        self.request('save-standards-sharing', {'publish': False}, self.open_coach)
        self.assertIsNone(self.state(self.runner)['programs'][0]['standards'])
        self.request('save-standards-sharing', {'publish': 'yes'}, self.open_coach, 400)
        self.request('save-standards-sharing', {'publish': True}, self.runner, 403)
        self.request('find-programs', {'blank': 1}, self.open_coach, 403)

    def test_skipped_questions_match_everything(self):
        self.assertEqual({key: item['match'] for key, item in self.find().items()}, {self.open_id: True, self.quiet_id: True})
        self.assertEqual(self.find()[self.open_id]['reasons'], [])

    def test_marks_respect_event_direction_and_reach(self):
        for marks, reach, match in (({'800m': '2:24'}, 0, True), ({'800m': '2:28'}, 0, False), ({'800m': '2:28'}, 5, True),
                                    ({'Long Jump': 5.6}, 0, True), ({'Long Jump': 5.3}, 0, False), ({'Long Jump': 5.3}, 5, True),
                                    ({'800m': '2:40', 'Long Jump': 5.6}, 0, True), ({'Discus': 30}, 0, True)):
            with self.subTest(marks=marks, reach=reach):
                self.assertEqual(self.find(marks=marks, reach=reach)[self.open_id]['match'], match)
        self.assertIn('Your 800m mark of 2:24.00 meets the 2:25.00 cutoff', self.texts(self.find(marks={'800m': '2:24'})[self.open_id]))

    def test_events_division_region_and_academics_narrow_the_list(self):
        self.assertFalse(self.find(events=['Discus'])[self.open_id]['match'])
        self.assertTrue(self.find(events=['Discus', '800m'])[self.open_id]['match'])
        self.assertEqual([self.find(divisions=['NAIA'])[key]['match'] for key in (self.open_id, self.quiet_id)], [False, True])
        region = self.find(regions=['Northeast'])
        self.assertTrue(region[self.open_id]['match'])
        self.assertIsNone(region[self.quiet_id]['reasons'][0]['matches'])
        self.assertFalse(self.find(gpa=3)[self.open_id]['match'])
        self.assertTrue(self.find(gpa=3.2)[self.open_id]['match'])

    def test_invalid_answers_are_rejected(self):
        for answers in ({'events': ['Skipping']}, {'events': '800m'}, {'marks': {'800m': 'fast'}}, {'marks': [1]},
                        {'reach': 50}, {'gpa': 5}, {'divisions': [4]}):
            with self.subTest(answers=answers):
                self.find(400, **answers)


if __name__ == '__main__':
    unittest.main()
