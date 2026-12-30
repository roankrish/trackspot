from contextlib import closing
from datetime import date, timedelta
import unittest

import app
from helpers import RecruitingTestCase
import progression


TODAY = date(2026, 6, 1)


def result(day, mark, event='200m', season='outdoor', meet='', position=0):
    return {'id': position, 'event': event, 'season': season, 'mark': mark, 'date': day, 'meet': meet}


def build(*results, **profile):
    return progression.build([{**item, 'id': index} for index, item in enumerate(results)], profile, TODAY)


class SummaryTest(unittest.TestCase):
    def test_lower_times_are_improvements(self):
        series, = build(result('2026-03-01', 22.8), result('2026-04-01', 22.9), result('2026-05-01', 22.5))
        self.assertTrue(series['lower_is_better'])
        self.assertEqual(series['summary']['headline'], 'Dropped 0.3s in the 200m this season')
        self.assertEqual([point['pr'] for point in series['points']], [False, False, True])
        self.assertLess(series['points'][1]['change'], 0)
        self.assertGreater(series['points'][2]['change'], 0)

    def test_higher_field_marks_are_improvements(self):
        for event, word in (('Long Jump', 'farther'), ('High Jump', 'higher'), ('Shot Put', 'farther')):
            series, = build(result('2025-04-01', 1.5, event), result('2026-03-01', 1.6, event), result('2026-05-01', 1.75, event))
            self.assertFalse(series['lower_is_better'])
            self.assertEqual(series['summary']['headline'], f'Added 0.15 m in the {event.lower()} this season')
            self.assertIn(f'Season best is 0.25 m {word} than in 2025.', [item['text'] for item in series['summary']['details']])
            self.assertTrue(series['points'][-1]['pr'])

    def test_combined_events_use_points(self):
        series, = build(result('2026-03-01', 4000, 'Heptathlon'), result('2026-05-01', 4120, 'Heptathlon'))
        self.assertEqual(series['summary']['headline'], 'Added 120 points in the heptathlon this season')

    def test_declines_and_short_histories_are_plain(self):
        worse, = build(result('2026-03-01', 22.5), result('2026-05-01', 23.5))
        self.assertEqual(worse['summary']['headline'], 'No improvement on the 22.50 s opener in the 200m this season')
        self.assertIn({'kind': 'down', 'text': 'Biggest change: 4.4% slower on May 1, 2026.'}, worse['summary']['details'])
        single, = build(result('2026-03-01', 22.5))
        self.assertEqual(single['summary']['headline'], 'Not enough results for a trend')
        older, = build(result('2024-03-01', 23), result('2024-05-01', 22.5))
        self.assertEqual(older['summary']['headline'], 'Dropped 0.5s in the 200m in the 2024 outdoor season')

    def test_seasons_stay_separate_and_fall_meets_join_the_next_indoor_season(self):
        series = build(result('2025-12-10', 7.5, '60m', 'indoor'), result('2026-02-01', 7.4, '60m', 'indoor'),
                       result('2026-04-01', 7.0, '60m', 'outdoor'))
        self.assertEqual([(item['season'], len(item['points'])) for item in series], [('indoor', 2), ('outdoor', 1)])
        self.assertEqual(series[0]['summary']['headline'], 'Dropped 0.1s in the 60m this season')

    def test_notable_change_threshold_and_undated_pr(self):
        series, = build(result('2026-03-01', 100, '400m'), result('2026-04-01', 98, '400m'), result('2026-05-01', 96.1, '400m'),
                        seasonal_marks={'outdoor': {'400m': 95}})
        self.assertEqual([point['notable'] for point in series['points']], [False, True, False])
        self.assertIn('The listed PR of 1:35.00 has no dated result.', [item['text'] for item in series['summary']['details']])

    def test_only_the_best_result_that_beats_the_listed_pr_is_offered(self):
        results = [{**item, 'id': number} for number, item in enumerate((
            result('2026-03-01', 22.5), result('2026-04-01', 22.3), result('2026-05-01', 22.4)))]
        self.assertEqual(progression.new_prs(results, {}), {1})
        self.assertEqual(progression.new_prs(results, {'marks': {'200m': 22.35}}), {1})
        self.assertEqual(progression.new_prs(results, {'marks': {'200m': 22.3}}), set())
        self.assertEqual(progression.new_prs(results, {'seasonal_marks': {'outdoor': {'200m': 22.2}}}), set())

    def test_marks_near_a_minute_round_cleanly(self):
        self.assertEqual(progression.format_mark('400m', 59.996), '1:00.00')
        self.assertEqual(progression.format_mark('800m', 138.2), '2:18.20')


class ResultsTest(RecruitingTestCase):
    entry = {'event': '200m', 'season': 'outdoor', 'mark': '22.50', 'date': '2026-04-01', 'meet': 'Example Open'}

    def test_athlete_manages_results_and_chooses_when_to_update_a_pr(self):
        athlete, session = self.add_athlete('Example Runner', seasonal_marks={'outdoor': {'200m': 22.8}})
        for change in ({'event': 'Skipping'}, {'season': 'spring'}, {'mark': 'fast'}, {'date': 'yesterday'},
                       {'date': (date.today() + timedelta(days=1)).isoformat()}, {'meet': 'x' * 121}):
            self.request('save-result', {**self.entry, **change}, session, 400)
        self.request('save-result', self.entry, session)
        saved, = self.state(session)['results']
        self.assertTrue(saved['beats_pr'])
        self.assertEqual(self.stored(athlete)['seasonal_marks'], {'outdoor': {'200m': 22.8}})
        self.request('use-result-as-pr', {'id': saved['id']}, session)
        self.assertEqual(self.stored(athlete)['seasonal_marks'], {'outdoor': {'200m': 22.5}})
        self.request('use-result-as-pr', {'id': saved['id']}, session, 400)

        self.request('save-result', {**self.entry, 'id': saved['id'], 'mark': '22.90'}, session)
        self.assertEqual(self.state(session)['results'][0]['mark'], 22.9)
        _, other = self.add_athlete('Other Runner')
        self.request('save-result', {**self.entry, 'id': saved['id']}, other, 400)
        self.request('delete-result', {'id': saved['id']}, other, 400)
        self.request('delete-result', {'id': saved['id']}, session)
        self.assertEqual(self.state(session)['results'], [])

    def test_coaches_see_results_only_with_shared_marks(self):
        coach_id, coach = self.add_coach('Example College')
        athlete, session = self.add_athlete('Example Runner')
        self.request('save-result', self.entry, session)
        path = f'progression/{athlete}'
        self.request(path, session=coach, status=404)
        profile = self.state(session)['data']
        self.request('save', {**profile, 'discover': True, 'search_visible': ['gpa']}, session)
        self.request(path, session=coach, status=404)
        self.request('save', {**profile, 'discover': True, 'search_visible': ['marks']}, session)
        self.assertEqual(self.request(path, session=coach)[1]['series'][0]['points'][0]['mark'], 22.5)
        self.request('save', {**profile, 'discover': False}, session)
        self.request(path, session=coach, status=404)
        self.apply(session, coach_id)
        self.assertEqual(len(self.request(path, session=coach)[1]['series']), 1)
        with closing(app.connect()) as db, db:
            db.execute('UPDATE submissions SET full_profile = 0')
        self.request(path, session=coach, status=404)
        _, other = self.add_coach('Other College')
        self.request(path, session=other, status=404)
        self.request(path, session=session, status=404)
        self.request(path, status=403)


if __name__ == '__main__':
    unittest.main()
