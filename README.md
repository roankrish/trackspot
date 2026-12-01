# Recruit Tracker

A local track and field recruiting prototype with separate athlete and coach dashboards. It uses Python's standard library, SQLite, and plain HTML, CSS, and JavaScript.

## Run the demo

From this folder, run `python3 app.py --demo` (Python 3.10 or newer), then open [localhost:8000](http://127.0.0.1:8000). Use **Use demo credentials** on either sign-in tab, then sign in. The sample athlete can submit to Ridgeline College and Harbor State to see different screening outcomes. The demo coach manages Ridgeline College.

Demo data lives in `demo.sqlite3`. A normal run uses `tracker.sqlite3`. Both files are ignored by Git. Use fictional information in demo mode.

## Try your own local setup

Run `python3 app.py --add-coach coach@example.org` to create a coach account and program. Then run `python3 app.py`. Athletes create their own accounts from the sign-in screen. A coach is scoped to one program. Athletes can withdraw submissions and turn off discovery. Coaches can search opted-in athletes in their competition category, sorted by shared recruit score. Discovery shows only selected fields and always includes the display name and competition category. Submission explicitly shares the three program-specific scores and checked raw fields. Changes to profiles, visibility, and standards apply to existing submissions. Coach review status is separate from automatic screening.

The app binds to loopback. A shared deployment would require HTTPS, institution verification, rate limiting, account recovery, and a review of consent and data retention for student profiles. The prototype accepts academic metrics directly and does not collect transcripts.

## Scoring model

- **Athletic (0–100).** An empirical percentile estimates the share of a reference cohort an athlete outperforms, counting ties as half. The app uses the strongest scored event. It compares only the same event, competition category, and intended division. An event without reference coverage contributes no percentile. Scores need a minimum of 20 reference marks per cohort.
- **Academic index (0–100).** The prototype uses two-thirds normalized unweighted GPA and one-third the stronger normalized SAT or ACT. Without a test, it uses normalized GPA alone. This is a starting formula implemented in `scoring.py`, and does not reproduce a school's internal Academic Index. The [Ivy League's prospective athlete guidance](https://ivyleague.com/sports/2017/7/28/information-psa-index.aspx) describes how coaches can request an academic pre-read.
- **Overall (0–100).** The default blend is 70% athletic and 30% academic. Both scores are required. The athletic number is a cohort percentile. The other two numbers are points on a scale. None of the three is an admissions probability.
- **Screening.** All configured standards apply. The default margin is 10 score points or 10% shortfall for an event mark. A known gap at or beyond the margin triggers **Not currently viable** for that program. Missing or borderline values yield **Needs review** unless another known gap triggers the label. **Meets standards** requires at least one cutoff and all cutoffs satisfied. A category mismatch goes to review. Coaches can still review all submissions.

### Reference data

The demo CSV contains synthetic marks. To use authorized reference results, supply a local CSV with headers `level,category,event,mark`, then start with `python3 app.py --benchmarks /path/to/benchmarks.csv`. The UI lists supported divisions, categories, and event names. Use seconds or minutes:seconds for running events, meters for field events, and points for combined events. Before import, select a consistent season, timing method, event specification, and meet context, and keep one comparable mark per athlete per cohort. The importer reads marks only.

[TFRRS performance lists](https://tf.tfrrs.org/outdoor_lists.html) are candidates for college reference cohorts. [MileSplit](https://www.milesplit.com/) and [Athletic.net](https://www.athletic.net/app/features/athletes.tpl.html) are candidates for high school cohorts. [World Athletics scoring tables](https://worldathletics.org/news/news/scoring-tables-2025) provide an established cross-event reference. Live ingestion and a trained recruiting-outcome model are future work. An outcome model would need actual recruiting outcomes and validation against seasons held out of training.

## GitHub

Create an empty GitHub repository, preferably private while iterating. From this folder, attach its URL and push:

```sh
git remote add origin https://github.com/YOUR-USERNAME/YOUR-REPO.git
git push -u origin main
```

GitHub may ask you to authenticate. Keep athlete records, local benchmark exports, database files, and credentials out of the repository.
