# Recruit Tracker

A local track and field recruiting prototype with separate athlete and coach dashboards. It uses Python's standard library, SQLite, and plain HTML, CSS, and JavaScript.

## Run the demo

From this folder, run `python3 app.py --demo` (Python 3.10 or newer), then open [localhost:8000](http://127.0.0.1:8000). Use **Use demo credentials** on either sign-in tab, then sign in. The sample athlete can submit to Ridgeline College and Harbor State to see different screening outcomes. The demo coach manages Ridgeline College.

Ridgeline comes with 96 fictional applicants and 56 team members across three seasons. Open **Submissions** or **My Team** to try the season, discipline, and sort controls. Demo restarts preserve review updates and roster edits.

To try the offer flow, set the demo athlete's expected team season and submit to Ridgeline. Sign in as the demo coach, open the application, and set its status to **Offered**. After the athlete accepts in **Submissions**, the coach can add them to the roster for the accepted season.

Demo data lives in `demo.sqlite3`. A normal run uses `tracker.sqlite3`. Both files are ignored by Git. Use fictional information in demo mode.

## Try your own local setup

Run `python3 app.py --add-coach coach@example.org` to create a coach account and program. Then run `python3 app.py`. Athletes create their own accounts from the sign-in screen. A coach is scoped to one program. Athletes can withdraw submissions and turn off discovery. Coaches can search opted-in athletes in their competition category. Coaches can open athlete profiles from search results or submissions. Discipline tags come from shared event marks and are searchable. Search results are ranked by program recruit score when the athlete has opted to share that score and the metrics needed to calculate it. Athletes choose separate sets of details for coach search and submitted applications. Program recruit scores require sharing the underlying metrics used by the program. Only the receiving program can see application details. Athletes see their submission and review status. Coaches see raw profile details that the athlete chooses to share. Changes to profiles, visibility, and standards apply to existing submissions. Coach review status is separate from automatic screening.

The app binds to loopback. A shared deployment would require HTTPS, institution verification, rate limiting, account recovery, and a review of consent and data retention for student profiles. The prototype accepts academic metrics directly and does not collect transcripts.

## Program recruiting scores

- **Program recruit score (0–100).** Starts at 100 and subtracts the larger of the athlete's best matching event shortfall and their academic shortfall, when those requirements are set. Event shortfalls are percentages of the cutoff, and academic shortfalls are index points. A 5% best-event shortfall and a 3-point academic shortfall yield 95. If a program sets event minimums, at least one submitted mark must match an event to calculate a score. Program standards can cover any number of supported events.
- **Academic index (0–100).** Uses two-thirds normalized unweighted GPA and one-third the higher normalized SAT or ACT score. Without a test, it uses normalized GPA. This is the app's prototype index. [Ivy League prospective athlete guidance](https://ivyleague.com/sports/2017/7/28/information-psa-index.aspx) describes the academic pre-read process.
- **Screening.** The best matching event cutoff, academic cutoff, and optional minimum program recruit score apply. The default margin is 10 points or 10% event shortfall. A known shortfall at or beyond the margin triggers **Not currently viable**. Borderline gaps, missing data, and category mismatches can yield **Needs review**. Coaches can still review flagged submissions.
- **Existing programs.** Saved event and academic minimums still apply. An existing overall cutoff now applies to the program recruit score. Old benchmark-based athletic minimums are inactive.

### Reference scoring for future use

`scoring.py` keeps the benchmark CSV loader and percentile-based athletic and recruit calculations. The running app does not use them for current scoring, and the former server `--benchmarks` option is inactive. The loader accepts `level,category,event,mark` and uses cohorts with at least 20 marks. The demo reference CSV contains synthetic marks. [TFRRS](https://tf.tfrrs.org/outdoor_lists.html), [MileSplit](https://www.milesplit.com/), and [Athletic.net](https://www.athletic.net/app/features/athletes.tpl.html) remain candidate data sources for this feature.

## GitHub

Create an empty GitHub repository, preferably private while iterating. From this folder, attach its URL and push:

```sh
git remote add origin https://github.com/YOUR-USERNAME/YOUR-REPO.git
git push -u origin main
```

GitHub may ask you to authenticate. Keep athlete records, local benchmark exports, database files, and credentials out of the repository.
