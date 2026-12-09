# Slide Rules

The owner's slide rules (2026-12-07), with the thresholds a grader applies and the fixes that satisfy each rule. `pptx-generation/SKILL.md` states the rules briefly and links here; this file holds the detail. Table styling is owned by `catalog/rules/documents/document-style.md` and slop patterns by `anti-slop-editing`; this file does not restate them.

## Type

| Rule | Detail |
|---|---|
| Allowed sizes | 16, 18, 20, 24, 28, 32, 36, 40, 44, 48, 54, 60, 66, 72, 80, 88, 96 (PowerPoint's drop-down values from 16 up) |
| Minimum | 16 pt for every visible run, template chrome included |
| Template chrome | Footers, slide numbers, dates, source lines, legal text, table cells, chart titles, axis labels, data labels, and text boxes placed on the layout or master |
| Effective size | The size the viewer sees: the run's own size, else the paragraph, shape, layout placeholder, master placeholder, master text style and presentation defaults, in that order; unsized chart text renders at 10 pt |
| Shrink-on-overflow | Never. It renders text below the size you set |
| One type scale | Each role uses one size on every slide |

Role defaults:

| Role | Size range |
|---|---|
| Title | 36 to 44 |
| Heading | 28 to 32 |
| Body | 20 to 24 |
| Caption, footer, source line | 16 to 18 |

## Layout

| Rule | Hard failure threshold |
|---|---|
| Text fits its box | Measured text extends more than 3 pt past its box |
| No overlapping text | The laid-out text of two shapes shares more than a quarter of the smaller block's area |
| No big shape with little text | A filled shape larger than 1.2 in by 1 in whose text fills less than 65 percent of its height and leaves more than 0.5 in free below |
| No large empty area | An empty band taller than 1.0 in between the lowest content and the footer line, on every slide except covers and section dividers (a title whose center sits below 30 percent of the slide height) |

The footer line is the top of the highest footer, date or slide-number shape, or of a short unfilled text line (at most 0.6 in tall) in the bottom fifth of the slide, such as a source line; without one it is 92 percent of the slide height. Content is measured by its laid-out text where the renderer measures it (PowerPoint), else by its shape box (LibreOffice), and a band found only from shape boxes is still a failure.

Warnings (reported, never blocking, until tuned on decks the owner approved and rejected):

| Rule | Warning threshold |
|---|---|
| Aligned | Sibling shapes whose left edges differ by more than 2 pt (and less than 12 pt) |
| Consistent spacing | Stacked gaps that differ from each other by more than 4 pt |
| No large empty area inside the slide | An empty gap taller than 1.5 in between content blocks |
| No large empty side | Content that leaves more than a third of the slide width empty on one side |

## Content

| Rule | Warning threshold |
|---|---|
| Short slides | More than 40 words on a content slide (titles excluded) |
| Handout for detail | A deck over the word limit with no one- or two-page handout (`.docx` or `.pdf`) beside it |
| No slop wording | Any pattern `anti-slop-editing`'s `detect_prose_cliches.py` reports on slide text |

## Worked Fixes

| Finding | Fix |
|---|---|
| Footer inherited at 12 or 14 pt | Set the footer placeholder to 16 pt on the master (fixes every slide) or on each slide; shorten the footer text if it no longer fits |
| Body text below 16 pt to make it fit | Cut the copy, widen the box, or split the slide; never shrink |
| Shrink-on-overflow enabled | Set the text box to "do not autofit" and resize the box to the text. Templates often turn it on in the master, so every title and body placeholder inherits it: python-pptx's default template does. Switch it off per shape with `text_frame.auto_size = MSO_AUTO_SIZE.NONE` (python-pptx) or `fit: 'none'` (PptxGenJS), or remove `normAutofit` from the master |
| Card mostly empty | Shrink the card to its text, or put more of the slide's content in it and remove another shape |
| Empty band above the footer | Move the content down or enlarge the main visual; do not stretch shapes without content |
| Two body sizes in one deck | Pick one body size from the defaults and apply it everywhere |
