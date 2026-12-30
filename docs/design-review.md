# Design review log

Screenshots are taken at 850, 1440, and 390px in a real browser and are kept out of the repository.
Scores run from 1 to 5.

## Phase 1: Shared styles

No single reference applies, so these scores judge existing screens for consistency only.

### Pass 1

| Layout | Hierarchy | Spacing | Detail | Fit |
|---|---|---|---|---|
| 4 | 4 | 3 | 3 | 4 |

Differences found, largest first:

1. Coach list rows were about 88px tall because score labels and tags wrapped.
2. An "Unknown" eligibility value pushed the score columns out of line.
3. The signed-in coach header wrapped to two lines on phones.
4. Headline letters were too tight, and the landing headline left one word on its own line.
5. The More Info button stretched into an oversized pill.

Changed: one-line labels and tags, fixed score columns, a tighter phone header, looser headline tracking with balanced
wrapping, and a normal-height button.

### Pass 2

| Layout | Hierarchy | Spacing | Detail | Fit |
|---|---|---|---|---|
| 5 | 5 | 4 | 4 | 4 |

Rows are now about 70px (109px before the redesign). Remaining polish: the theme toggle was slightly oval on phones, and
Edit standards sat too close to the field below it. Both were fixed.

Checks: no console errors, horizontal overflow (also tested at 320px), or text contrast failures on solid backgrounds.
Text over gradients and photos is not covered by the automatic contrast check.
Known limit: the signed-out phone header still uses two rows, as it did before.

## Phase 2: Athlete profile header

Reference: `01_athlete_profile_hero_superpower.jpg`

| Pass | Layout | Hierarchy | Spacing | Detail | Fit |
|---|---|---|---|---|---|
| 1 | 4 | 3 | 4 | 4 | 4 |
| 2 | 4 | 4 | 4 | 4 | 5 |
| 3, independent reviewer | 4.5 | 4 | 4.5 | 4 | not scored |
| 4 | 5 | 5 | 5 | 4 | 5 |

- **Pass 1:** the phone rules were overridden, so a name split mid-word. The headline filled about a third of the panel,
  against nearly two thirds in the reference. Fact labels wrapped unevenly. Changed: names are sized from their longest
  word, and the phone layout has its own gradient and facts grid.
- **Pass 2:** the headline was still small, and "200m outdoor / PR" broke badly on phones. Changed: larger headline and
  "200m PR, outdoor".
- **Pass 3:** visible gradient seams over bright photos, GPA alone on a second row on phones, a headline taller than the
  reference, and facts slightly too heavy. All four were changed.
- **Pass 4:** no new meaningful gap found. The reviewer has not scored this version again.

Checks: lowest measured text contrast is 6.17 to 1 over white, busy, and default photos at 850, 1440, 390, and 320px. No
clipped or split names, including a 52-character name.

Remaining, low priority: a faint hairline at the top corner over a pure white photo (one attempt did not remove it), very
long names lose impact, and the phone navigation is tight beside the account menu.
Not verified: a real action photo. Tests used generated images.

## Phases 3 to 6: Coach home, recruit view, contact timeline, program finder

References: `04` (coach home), `05` (recruit), `06` (timeline), `02` and `03` (finder). "Reviewer" is an independent
reviewer who judged images only and had not seen the work. It scored each screen twice.

| Screen | Pass | Layout | Hierarchy | Spacing | Detail | Fit |
|---|---|---|---|---|---|---|
| Coach home | Reviewer 1 | 4 | 5 | 4 | 4 | 5 |
| Coach home | Reviewer 2 | 5 | 5 | 4 | 4 | 5 |
| Recruit view | Reviewer 1 | 4 | 4 | 4 | 4 | 5 |
| Recruit view | Reviewer 2 | 4 | 5 | 4 | 4 | 5 |
| Recruit view | Own, after the last fix | 5 | 5 | 4 | 4 | 5 |
| Timeline | Reviewer 1 | 5 | 5 | 4 | 4 | 5 |
| Timeline | Reviewer 2 | 5 | 5 | 4 | 5 | 5 |
| Finder start | Reviewer 1 | 3 | 4 | 4 | 3 | 4 |
| Finder start | Reviewer 2 | 5 | 5 | 5 | 4 | 5 |
| Finder question | Reviewer 1 | 4 | 4 | 3 | 4 | 4 |
| Finder question | Reviewer 2 | 5 | 5 | 4 | 4 | 5 |

Changed, by screen:

- **Coach home:** the target form showed when it should have been hidden, and the roster card had no icon.
- **Recruit view:** the callout covered neighboring points, then sat too far from its own. It now avoids points, has a
  connector, and has headroom above medium-width charts. On phones it sits below the chart.
- **Timeline:** Confirm and Decline now share a row on phones.
- **Finder start:** shapes were cut off inside the window, the title sat low, and outline shapes looked like placeholders.
- **Finder question:** the grid went from four to six columns at 850px, repeated "Not ruled out" links are gone, filtered
  results are centered, and the phone panel is docked to the bottom edge.

Checks at 850, 1440, and 390px: no console errors, horizontal overflow, or text contrast failures. The full set also passed
in dark mode at 850px. Browser flows cover both roles, keyboard use, reduced motion, and loading errors with retry. The
finder grid was tested with 28 temporary programs in a scratch database.

Remaining, low priority: the roster card is wide for its content, the summary panel has empty space beside a tall chart,
timeline entries are looser than the reference, and on phones Timeline, Results, and Find your program are in the account
menu, so the visit count isn't visible in the header.
Not checked: the reviewer did not rescore the last recruit view and finder fixes, or see phone content below the first screen.
