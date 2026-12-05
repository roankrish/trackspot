import csv
from datetime import date
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

import championships


SOURCE = 'https://results.example.test/championship'


class ChampionshipTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        championships.initialize(self.db)
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)

    def write(self, name, columns, rows):
        path = self.directory / name
        with path.open('w', newline='', encoding='utf-8') as file:
            writer = csv.writer(file)
            writer.writerow(columns)
            writer.writerows(rows)
        return path

    def results(self, rows):
        return self.write('results.csv', championships.RESULT_COLUMNS, rows)

    def test_import_uses_official_advancers_and_keeps_the_time_cutoff(self):
        regional = (2025, 'outdoor', 'NCAA DI', 'regional', 'east', 'Men', '800m', 'east25', 'Quarterfinals', SOURCE)
        field = (2025, 'outdoor', 'NCAA DI', 'conference', 'league', 'Men', 'Long Jump', 'league25', 'Prelims', SOURCE)
        straight_final = (*regional[:6], '5000m', *regional[7:])
        rows = [(*regional, '1:46.62', 'time'), (*regional, '1:47.29', 'place'),
                (*regional, '1:47.00', 'eliminated'), (*regional, '', 'eliminated'),
                (*field, '7.65', 'advanced'), (*field, '7.80', 'advanced'), (*field, '7.50', 'eliminated'),
                (*straight_final, '', 'unavailable')]
        for _ in range(2):
            self.assertEqual(championships.import_files(self.db, self.results(rows)), (3, 0))
        results = {event: (cutoff, time) for event, cutoff, time in self.db.execute(
            'SELECT event, qualifying_mark, time_qualifier FROM championship_benchmarks')}
        self.assertEqual(results['5000m'], (None, None))
        self.assertAlmostEqual(results['800m'][0], 107.29)
        self.assertAlmostEqual(results['800m'][1], 106.62)
        self.assertEqual(results['Long Jump'], (7.65, None))

        championships.import_files(self.db, self.results([(*regional, '', 'unavailable')]))
        self.assertEqual(self.db.execute("SELECT qualifying_mark, time_qualifier FROM championship_benchmarks "
                                         "WHERE event = '800m'").fetchone(), (None, None))

    def test_weights_use_matching_seasons_and_verified_affiliations(self):
        rows = []
        schools = []
        for year in range(2021, 2028):
            conference = 'old-league' if year < 2024 else 'new-league'
            schools.append((year, 'outdoor', 'NCAA DI', 'Example College', 'Women', conference, 'east', SOURCE))
            for tier, group, time in [('conference', conference, 110), ('regional', 'east', 100),
                                      ('regional', 'west', 130), ('division', '', 100)]:
                if year in (2021, 2027):
                    time = 70
                rows.append((year, 'outdoor', 'NCAA DI', tier, group, 'Women', '800m', f'{tier}-{group}-{year}',
                             'Advancement round', SOURCE, time, 'time'))
            rows.append((year, 'indoor', 'NCAA DI', 'division', '', 'Women', '800m', f'indoor-{year}',
                         'Preliminaries', SOURCE, 105, 'time'))
        aff = self.write('affiliations.csv', championships.AFFILIATION_COLUMNS, schools)
        championships.import_files(self.db, self.results(rows), aff)
        program = {'name': '  Example  COLLEGE ', 'level': 'NCAA DI', 'category': 'Women', 'region': 'West'}
        profile = {'category': 'Women', 'marks': {'800m': 99}, 'seasonal_marks': {'outdoor': {'800m': 110}}}

        history = championships.ChampionshipHistory(self.db, date(2026, 12, 4))
        fit = history.fit(profile, program)
        self.assertEqual(fit['score'], 64)
        self.assertEqual([(tier['tier'], tier['mark'], tier['weight'], [season['year'] for season in tier['seasons']])
                          for tier in fit['benchmarks']],
                         [('conference', 110, 60, list(range(2022, 2027))),
                          ('regional', 100, 15, list(range(2022, 2027))),
                          ('division', 100, 25, list(range(2022, 2027)))])

        profile['seasonal_marks']['indoor'] = {'800m': 105}
        fit = history.fit(profile, program)
        self.assertEqual((fit['season'], fit['score'], fit['benchmarks'][0]['weight']), ('indoor', 80, 100))
        self.assertIsNone(history.fit({**profile, 'seasonal_marks': {}}, program))
        self.assertIsNone(history.fit(profile, {**program, 'category': 'Men'}))

        spring = championships.ChampionshipHistory(self.db, date(2026, 5, 1))
        self.assertEqual(list(spring.years['outdoor']), list(range(2021, 2026)))
        self.assertEqual(list(spring.years['indoor']), list(range(2022, 2027)))

    def test_sparse_benchmarks_and_invalid_refreshes(self):
        rows = [(year, 'outdoor', 'NCAA DI', 'division', '', 'Women', '800m', f'meet{year}',
                 'Semifinals', SOURCE, 125, 'time') for year in (2024, 2025)]
        championships.import_files(self.db, self.results(rows))
        bad_affiliation = self.write('affiliations.csv', championships.AFFILIATION_COLUMNS,
                                     [(2026, 'outdoor', 'NCAA DI', 'Example College', 'Women', 'Bad ID', '', SOURCE)])
        with self.assertRaisesRegex(ValueError, 'Group IDs'):
            championships.import_files(self.db, self.results([(*rows[0][:-2], 120, 'time')]), bad_affiliation)
        marks = self.db.execute('SELECT qualifying_mark FROM championship_benchmarks').fetchall()
        self.assertEqual(marks, [(125,), (125,)])

        with self.assertRaisesRegex(ValueError, 'no advancing results'):
            championships.import_files(self.db, self.results([(*rows[0][:-1], 'eliminated')]))
        history = championships.ChampionshipHistory(self.db, date(2026, 12, 4))
        profile = {'category': 'Women', 'seasonal_marks': {'outdoor': {'800m': 125}}}
        program = {'name': 'Example College', 'level': 'NCAA DI', 'category': 'Women'}
        self.assertIsNone(history.fit(profile, program))
