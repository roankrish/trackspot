# TrackSpot

A local track and field recruiting prototype with athlete, coach, and administrator dashboards. It uses Python's standard library, SQLite, and plain HTML, CSS, and JavaScript.

## Run the demo

From this folder, run `python3 app.py --demo` (Python 3.10 or newer), then open [localhost:8000](http://127.0.0.1:8000). Use **Use demo credentials** on either sign-in tab, then sign in. The sample athlete can submit to Ridgeline College and Harbor State to see different screening outcomes. The demo coach manages Ridgeline College.

To try code issuance and the support queue, open **Get help** in the top bar, then choose **Administrator sign in** below the support form. Use the demo credentials there. Issue a code for a new fictional school email, sign out, and use **Coach sign-up** to redeem it.

To try athlete registration, choose **Athlete sign-up** and enter a new fictional `.test` email address. Click **Open demo verification link** on the signup page or use the link printed in the Terminal window running TrackSpot. After creating your account, add PRs, an optional headshot, and your height on **Profile**. To try **Forgot password?**, sign out and request a code for the same address. Read the six-digit code in Terminal.

Ridgeline comes with 96 fictional applicants and 56 team members across three seasons. Open **Submissions** or **My Team** to try the season, discipline, and sort controls. Demo restarts preserve review updates and roster edits.

To try the offer flow, set the demo athlete's graduation year and submit to Ridgeline. Sign in as the demo coach, open the application, and set its status to **Offered**. The athlete can accept in **Submissions** for the fall of their graduation year. The coach can then add them to the roster for that season.

Demo data lives in `demo.sqlite3`. A normal run uses `tracker.sqlite3`. Both files are ignored by Git. Use fictional information in demo mode.

## Try your own local setup

Run `python3 app.py --add-admin your-email@example.org` and enter your name and password. Then run `python3 app.py` and open **Get help → Administrator sign in**. If you start the server with `--db`, use the same `--db` path when creating the administrator.

1. Coaches can email you directly or use **Coach sign-up → Request a verification code**. In-app requests appear under **Coach verification** in the administrator dashboard.
2. Confirm the coach's role with the school. Enter their email, school, division, conference, region, and starting competition category. Copy the generated code and email it yourself. A code lasts seven days, works once for its assigned email, and appears in full only when issued. You can revoke an unused code or issue a replacement.
3. The coach enters the matching email and code in **Coach sign-up** and creates a password. TrackSpot uses the administrator's affiliation details for the program. Coaches with an existing account sign in first and redeem their code for the same school. Their saved standards, applications, and roster become accessible after verification.

**Get help** in the top bar and **Support** in the signed-in account menu accept technical issue reports. In **Technical issues**, administrators can update a report's status and add a reply. Signed-in reporters can read replies in TrackSpot. Reply to guest reporters separately by email.

New athletes verify their email before creating an account. The link is valid for 24 hours and is used up once the account is created. Athletes can add personal records, an optional headshot, and an optional height in feet and inches from their profile. A saved headshot appears wherever the athlete's profile is displayed. Anyone with the image link can view it. Replacing or removing the headshot retires its old link. Existing athlete accounts can still sign in and edit their profiles.

Athletes review a sharing notice before submitting an application. The receiving program can see all recruiting profile details the athlete has entered, including later edits while the application is active. Athletes can withdraw from **Submissions**. Applications sent under the earlier sharing settings include a **Share full profile** action so the athlete can confirm full sharing and keep the same application and review status.

A coach is scoped to one program. Coaches can search opted-in athletes in their competition category and can open profiles from search results or submissions. Athletes choose which details are visible in search, and can turn off discovery. Discipline tags come from shared event marks and are searchable. Search results are ranked by program recruit score when the athlete has opted to share that score and the metrics needed to calculate it. Athletes see their submission and review status. Profile edits and recruiting standards updates apply to active applications. Coach review status is separate from automatic screening.

The app binds to loopback. A shared deployment would require HTTPS, broader rate limiting, and a review of consent and data retention for student profiles. The prototype accepts academic metrics directly and does not collect transcripts.

### Enable signup verification and password reset emails

Set these environment variables in the shell that starts `python3 app.py`.

| Variable | Value |
| --- | --- |
| `TRACKSPOT_SMTP_HOST` | Your email provider's SMTP server |
| `TRACKSPOT_SMTP_FROM` | A sender email authorized by your provider |
| `TRACKSPOT_SMTP_PORT` | Defaults to `587` with STARTTLS. Use `465` for TLS from connection start. |
| `TRACKSPOT_SMTP_USERNAME` and `TRACKSPOT_SMTP_PASSWORD` | SMTP credentials if your provider requires authentication |
| `TRACKSPOT_PUBLIC_URL` | Site origin used in athlete signup links. Defaults to `http://127.0.0.1` with the server port. For a shared site, set its HTTPS origin. |

Set the SMTP password in your shell or deployment environment and keep it out of Git. TrackSpot sends the code to the email on the account. The code works once and expires after 10 minutes or a server restart. After a successful reset, all existing sessions for the account end.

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
