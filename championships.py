"""Import official advancement results and compare PRs with five years of cutoffs."""
import csv
from collections import defaultdict
from datetime import date
import re
from statistics import median
from urllib.parse import urlsplit

from scoring import CATEGORIES, EVENTS, TRACK_SEASONS, mark


WEIGHTS = {'conference': 60, 'regional': 15, 'division': 25}
ADVANCEMENT = ('place', 'time', 'advanced', 'eliminated', 'unavailable')
RESULT_COLUMNS = ('year', 'season', 'division', 'tier', 'group_id', 'category', 'event', 'meet_id',
                  'round', 'source_url', 'mark', 'advancement')
AFFILIATION_COLUMNS = ('year', 'season', 'division', 'school', 'category', 'conference_id',
                       'region_id', 'source_url')


def initialize(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS championship_benchmarks (
          year INTEGER NOT NULL, season TEXT NOT NULL, division TEXT NOT NULL,
          tier TEXT NOT NULL, group_id TEXT NOT NULL, category TEXT NOT NULL, event TEXT NOT NULL,
          meet_id TEXT NOT NULL, meet_round TEXT NOT NULL, source_url TEXT NOT NULL,
          qualifying_mark REAL, time_qualifier REAL,
          PRIMARY KEY (year, season, division, tier, group_id, category, event)
        );
        CREATE TABLE IF NOT EXISTS championship_affiliations (
          year INTEGER NOT NULL, season TEXT NOT NULL, division TEXT NOT NULL,
          school TEXT NOT NULL, category TEXT NOT NULL, conference_id TEXT NOT NULL,
          region_id TEXT NOT NULL, source_url TEXT NOT NULL,
          PRIMARY KEY (year, season, school, category)
        );
        CREATE INDEX IF NOT EXISTS championship_school_affiliations
          ON championship_affiliations(school, category, season, division, year);
    """)


def name_key(value):
    return ' '.join(value.casefold().split())


def group_id(value):
    if value and not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', value):
        raise ValueError('Group IDs must use lowercase letters, digits, and hyphens.')
    return value


def csv_rows(path, columns):
    with open(path, newline='', encoding='utf-8-sig') as file:
        reader = csv.DictReader(file, strict=True)
        if sorted(reader.fieldnames or []) != sorted(columns):
            raise ValueError(f'{path}: expected columns {", ".join(columns)}.')
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f'{path}:{reader.line_num}: wrong number of fields.')
            yield reader.line_num, {field: value.strip() for field, value in row.items()}


def season_fields(row):
    year = int(row['year'])
    season, category = row['season'], row['category']
    division = name_key(row['division'])
    if not 1900 <= year <= 9999 or season not in TRACK_SEASONS or category not in CATEGORIES or not division:
        raise ValueError('Enter a valid year, season, division, and competition category.')
    url = row['source_url']
    source = urlsplit(url)
    if (source.scheme not in ('http', 'https') or not source.hostname or source.username is not None
            or any(char.isspace() or ord(char) < 32 or char == '\\' for char in url)):
        raise ValueError('Enter a full HTTP or HTTPS source URL.')
    return year, season, division, category


def read_results(path):
    groups = {}
    for line, row in csv_rows(path, RESULT_COLUMNS):
        try:
            year, season, division, category = season_fields(row)
            tier, event, advancement = row['tier'], row['event'], row['advancement']
            group = group_id(row['group_id'])
            if tier not in WEIGHTS or event not in EVENTS or advancement not in ADVANCEMENT:
                raise ValueError('Enter a valid tier, event, and advancement status.')
            if bool(group) != (tier != 'division'):
                raise ValueError('Conference and regional rows require a group ID. Leave it blank for division rows.')
            if not row['meet_id'] or not row['round']:
                raise ValueError('Enter a meet ID and a round.')
            if advancement == 'time' and EVENTS[event] != 'seconds':
                raise ValueError('Time qualification applies only to timed events.')
            value = mark(row['mark'], EVENTS[event]) if row['mark'] else None
            if advancement not in ('eliminated', 'unavailable') and value is None:
                raise ValueError('An advancing result requires a valid mark.')
            if advancement == 'unavailable' and value is not None:
                raise ValueError('Leave the mark blank when the advancement round is unavailable.')
            key = (year, season, division, tier, group, category, event)
            source = (row['meet_id'], row['round'], row['source_url'])
            stored_source, results, _ = groups.setdefault(key, (source, [], line))
            if stored_source != source:
                raise ValueError('Use one official meet, round, and source per benchmark.')
            results.append((advancement, value))
        except ValueError as error:
            raise ValueError(f'{path}:{line}: {error}') from error

    benchmarks = []
    for key, (source, results, line) in groups.items():
        if results == [('unavailable', None)]:
            benchmarks.append((*key, *source, None, None))
            continue
        if any(status == 'unavailable' for status, _ in results):
            raise ValueError(f'{path}:{line}: use a single unavailable row for a benchmark with no advancement round.')
        advancing = [value for status, value in results if status != 'eliminated']
        if not advancing:
            raise ValueError(f'{path}:{line}: no advancing results. Verify the round or mark it unavailable.')
        worst = max if EVENTS[key[-1]] == 'seconds' else min
        time_cutoff = max((value for status, value in results if status == 'time'), default=None)
        benchmarks.append((*key, *source, worst(advancing), time_cutoff))
    return benchmarks


def read_affiliations(path):
    affiliations = {}
    for line, row in csv_rows(path, AFFILIATION_COLUMNS):
        try:
            year, season, division, category = season_fields(row)
            school = name_key(row['school'])
            if not school:
                raise ValueError('Enter a program’s verified school name.')
            key = (year, season, school, category)
            value = (division, group_id(row['conference_id']), group_id(row['region_id']), row['source_url'])
            if key in affiliations and affiliations[key] != value:
                raise ValueError('Conflicting affiliations for one school, year, season, and category.')
            affiliations[key] = value
        except ValueError as error:
            raise ValueError(f'{path}:{line}: {error}') from error
    return [(*key, *value) for key, value in affiliations.items()]


def import_files(db, results_path=None, affiliations_path=None):
    benchmarks = read_results(results_path) if results_path is not None else []
    affiliations = read_affiliations(affiliations_path) if affiliations_path is not None else []
    with db:
        db.executemany("""
            INSERT INTO championship_benchmarks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (year, season, division, tier, group_id, category, event) DO UPDATE SET
              meet_id = excluded.meet_id, meet_round = excluded.meet_round, source_url = excluded.source_url,
              qualifying_mark = excluded.qualifying_mark, time_qualifier = excluded.time_qualifier
        """, benchmarks)
        db.executemany("""
            INSERT INTO championship_affiliations
              (year, season, school, category, division, conference_id, region_id, source_url)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (year, season, school, category) DO UPDATE SET
              division = excluded.division, conference_id = excluded.conference_id,
              region_id = excluded.region_id, source_url = excluded.source_url
        """, affiliations)
    return len(benchmarks), len(affiliations)


class ChampionshipHistory:
    def __init__(self, db, today=None):
        self.db = db
        self.by_program = {}
        today = today or date.today()
        self.years = {}
        for season, month in (('indoor', 4), ('outdoor', 7)):
            last = today.year - (today.month < month)
            self.years[season] = range(last - 4, last + 1)

    def load_program_benchmarks(self, season, school, division, category):
        years = self.years[season]
        params = dict(season=season, school=school, division=division, category=category,
                      first=years.start, last=years.stop - 1)
        rows = self.db.execute("""
            WITH RECURSIVE years(year) AS (
              SELECT :first UNION ALL SELECT year + 1 FROM years WHERE year < :last
            ), affiliations AS (
              SELECT year, conference_id, region_id FROM championship_affiliations
              WHERE school = :school AND category = :category AND season = :season AND division = :division
                AND year BETWEEN :first AND :last
            ), groups(year, tier, group_id) AS (
              SELECT year, 'division', '' FROM years
              UNION ALL SELECT year, 'conference', conference_id FROM affiliations WHERE conference_id <> ''
              UNION ALL SELECT year, 'regional', region_id FROM affiliations WHERE region_id <> ''
            )
            SELECT b.event, b.tier, b.year, b.qualifying_mark, b.time_qualifier, b.source_url
            FROM groups AS g JOIN championship_benchmarks AS b USING (year, tier, group_id)
            WHERE b.season = :season AND b.division = :division AND b.category = :category
              AND b.qualifying_mark IS NOT NULL
            ORDER BY b.year
        """, params)
        marks = defaultdict(lambda: defaultdict(list))
        for event, tier, year, cutoff, time_qualifier, source in rows:
            marks[event][tier].append({'year': year, 'mark': cutoff, 'time_qualifier': time_qualifier, 'source': source})
        return {event: [{'tier': tier, 'mark': median(season['mark'] for season in by_tier[tier]),
                         'seasons': by_tier[tier]} for tier in WEIGHTS if len(by_tier[tier]) >= 3]
                for event, by_tier in marks.items()}

    def fit(self, profile, program):
        category = profile['category']
        if category != program['category']:
            return None
        school, division = name_key(program['name']), name_key(program['level'])
        candidates = []
        for season, records in profile.get('seasonal_marks', {}).items():
            key = (season, school, division, category)
            if key not in self.by_program:
                self.by_program[key] = self.load_program_benchmarks(*key)
            for event, value in records.items():
                benchmarks = self.by_program[key].get(event, [])
                if not benchmarks:
                    continue
                weight_total = sum(WEIGHTS[benchmark['tier']] for benchmark in benchmarks)
                score = 0
                details = []
                for benchmark in benchmarks:
                    cutoff = benchmark['mark']
                    gap = (value - cutoff) if EVENTS[event] == 'seconds' else (cutoff - value)
                    percent = 100 * gap / cutoff
                    weight = WEIGHTS[benchmark['tier']] / weight_total
                    score += weight * min(100, max(0, 80 - 4 * percent))
                    details.append({**benchmark, 'gap': round(gap, 9), 'weight': round(100 * weight, 1)})
                candidates.append({'score': score, 'event': event, 'season': season, 'mark': value,
                                   'benchmarks': details})
        best = max(candidates, default=None, key=lambda item: (
            round(item['score'], 9), len(item['benchmarks']), sum(len(b['seasons']) for b in item['benchmarks'])))
        return {**best, 'score': round(best['score'], 1)} if best else None
