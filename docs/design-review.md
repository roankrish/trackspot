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
