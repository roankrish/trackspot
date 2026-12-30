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

New athletes verify their email before creating an account. The link is valid for 24 hours and is used up once the account is created. In **Profile**, athletes can save separate indoor and outdoor personal records for the same event, an optional headshot, and an optional height in feet and inches. Older records display **Season unassigned** until the athlete labels them. A saved headshot appears wherever the athlete's profile is displayed. Anyone with the image link can view it. Replacing or removing the headshot retires its old link.

The athlete's **Profile** opens with a header showing their event group, name, top PRs, graduation year, and GPA. Athletes can add an **Action photo** to fill it. Without one, the header uses TrackSpot's track photo. The browser resizes the photo to at most 1600 pixels on its longest side, and the server removes embedded metadata such as location. The header displays the photo, and so does the coach's page for an athlete who applied with their full profile. Anyone with its link can view it. Replacing or removing the photo retires its old link.

Athletes review a sharing notice before submitting an application. The receiving program can see all recruiting profile details the athlete has entered, including later edits while the application is active. Athletes can withdraw from **Submissions**. Applications sent under the earlier sharing settings include a **Share full profile** action so the athlete can confirm full sharing and keep the same application and review status.

A coach is scoped to one program. Coaches can search opted-in athletes in their competition category and can open profiles from search results or submissions. Athletes choose which details are visible in search, and can turn off discovery. Discipline tags come from shared event marks and are searchable. Search ranks athletes by the shared Program recruit score when enabled and by shared Scoring when it is the only enabled recruiting score. When both scores are enabled, Scoring breaks Program recruit score ties when every athlete in the tied group has a Scoring result. Athletes see their submission and review status. Profile edits and recruiting standards updates apply to active applications. Coach review status is separate from automatic screening.

Athletes add dated marks in **Results**. TrackSpot never changes a listed PR on its own: a result that beats it offers **Update PR**. Coaches who can see an athlete's event marks also see a progression chart and a summary calculated from those results. Lower is better for times, and higher is better for distances, heights, and points. Indoor and outdoor results stay separate.

The coach **Dashboard** shows recruits who meet the program's standards, applications to review, accepted offers to add, visits to confirm, and roster size. Each card opens the matching list. Coaches can set a roster target to track how many spots are filled.

**Timeline** keeps a dated history for each application. Coaches log calls, messages, and meets, which stay private unless shared. Either side can propose a visit, and the other confirms or declines it. The timeline is a record only and doesn't send messages. Coaches can also save private notes. The server never sends notes or unshared entries to athletes.

**Find your program** asks athletes about events, marks, division, location, and academics, and explains why each registered program matches or is ruled out. Coaches choose in **Standards** whether to publish event cutoffs and the academic minimum. This is off by default, and unpublished standards never rule a program out.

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

Coaches can turn **Scoring** and **Program recruit score** on or off independently under **Standards → Recruiting scores**. Both start enabled. Switching off a score removes it from program views and sorting across all competition categories. Saved standards remain available for direct event and academic screening. The optional Program recruit score minimum applies only while that score is enabled.

In the same settings, **Academic display** switches between **Academic index** and **Eligibility** on coach-facing recruit views. Eligibility shows a green checkmark for an unweighted GPA of **2.3 or higher**, a red X for a lower GPA, and **Unknown** when a GPA is unavailable. Athlete search uses the athlete's GPA sharing choice for eligibility and their Academic index sharing choice for the index. Athletes can edit their GPA and test scores from Profile. Academic screening continues to use the program's saved standards.

- **Program recruit score (0–100).** Starts at 100 and subtracts the larger of the athlete's best matching event shortfall and their academic shortfall, when those requirements are set. Event shortfalls are percentages of the cutoff, and academic shortfalls are index points. A 5% best-event shortfall and a 3-point academic shortfall yield 95. Event standards use the athlete's best PR across indoor, outdoor, and unassigned records. If the program sets event minimums, at least one mark must match.
- **Academic index (0–100).** Uses two-thirds normalized unweighted GPA and one-third the higher normalized SAT or ACT score. Without a test, it uses normalized GPA. This is the app's prototype index. [Ivy League prospective athlete guidance](https://ivyleague.com/sports/2017/7/28/information-psa-index.aspx) describes the academic pre-read process.
- **Screening.** The best matching event cutoff, academic cutoff, and optional minimum program recruit score apply. The default margin is 10 points or 10% event shortfall. A known shortfall at or beyond the margin triggers **Not currently viable**. Borderline gaps, missing data, and category mismatches can yield **Needs review**. Coaches can still review flagged submissions.
- **Existing programs.** Saved event and academic minimums still apply. An existing overall cutoff now applies to the program recruit score. Old benchmark-based athletic minimums are inactive.

## Championship benchmarks and Scoring

Scoring compares a program's championship benchmarks with season-labeled PRs in the same event and competition category. It uses the median cutoff for each tier across the last five completed seasons, with at least three verified cutoffs per tier. The rolling window adds the current year on April 1 for indoor and July 1 for outdoor. Conference and regional benchmarks follow the school's verified affiliation for each year within the program's listed division. Division benchmarks use the program's listed division directly.

A PR that matches a tier's benchmark earns 80 points for that tier. Every 1% better adds four points and every 1% worse subtracts four, with each tier score bounded between 0 and 100. The weights are 60% conference, 15% regional, and 25% division. The app rescales those weights when coverage is incomplete and uses the highest-scoring event and season. Athletes see the comparison on the program page. Coaches see it with shared marks in search and applications. Expand **Annual qualifying marks** to view the individual cutoffs and official sources.

### Import a results refresh

Use the same database path as the server. Either input can be refreshed independently. A combined import validates both files and commits them together. Reimporting a year, meet tier, group, category, and event updates that benchmark. Use the complete official advancement results for each benchmark you refresh.

```sh
python3 app.py --db tracker.sqlite3 \
  --import-championship-results results.csv \
  --import-championship-affiliations affiliations.csv
```

The results CSV uses these columns. The following row is fictional.

```csv
year,season,division,tier,group_id,category,event,meet_id,round,source_url,mark,advancement
2026,outdoor,NCAA DIII,conference,ridgeline,Women,800m,example-2026,Preliminaries,https://results.example.test/2026,2:17.80,time
```

- Use `indoor` or `outdoor`, `Women` or `Men`, an event name from the app, and the program's verified division name. Use seconds or `mm:ss` for times, meters for field marks, and points for combined events.
- At the `conference` tier, import the round that advances athletes to the conference final. At the `regional` tier, import the round that advances athletes to the national meet. At the `division` tier, import the round that advances athletes to the national event final. Use stable lower-case `group_id` values for conferences and regions and a blank `group_id` for division rows. Give all rows for one benchmark the same official meet ID, round, and source URL.
- Use `place` for automatic qualifiers, `time` for qualifiers on time, `advanced` for confirmed qualifiers with no published method, and `eliminated` for the rest. Leave the mark blank for an eliminated athlete with no valid mark. The importer stores the least competitive qualifying mark and, when published, the last time qualifier. Record a straight final or a canceled advancement round with a single `unavailable` row and a blank mark.

The affiliation CSV maps stable group IDs to the school name used for coach verification. A blank region covers seasons with no applicable regional round. Use a blank group when its affiliation cannot be confirmed. The following row is fictional.

```csv
year,season,division,school,category,conference_id,region_id,source_url
2026,outdoor,NCAA DIII,Ridgeline College,Women,ridgeline,,https://results.example.test/2026-membership
```

### Request automated TFRRS access

Email `info@directathletics.com` for written permission and ask for an approved read-only API, data feed, or scheduled export. Describe TrackSpot's recruiting use and request the 2022–2026 championship backfill, ongoing results and corrections, round IDs, official marks, and advancement status. Ask to store and display derived benchmarks and use them in Scoring. Request a sample, update schedule, attribution terms, and any access limits. TrackSpot imports authorized data through the CSV interface above. A direct connector depends on the approved delivery format. [TFRRS Terms of Use](https://www.tfrrs.org/tos.html)

## GitHub

Create an empty GitHub repository, preferably private while iterating. From this folder, attach its URL and push:

```sh
git remote add origin https://github.com/YOUR-USERNAME/YOUR-REPO.git
git push -u origin main
```

GitHub may ask you to authenticate. Keep athlete records, local benchmark exports, database files, and credentials out of the repository.
