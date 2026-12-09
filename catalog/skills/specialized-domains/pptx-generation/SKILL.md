---
name: pptx-generation
description: PowerPoint presentation generation expertise for creating, editing, and designing professional slide decks programmatically. Use when building presentation generators, automating report decks, or creating slide templates with consistent branding. Also use whenever the user says "slide rules", "check my deck", "grade the slides", or asks why a deck's fonts, footers or empty space look wrong.
summary_l0: "Generate professional PowerPoint presentations with slide design, charts, and multi-library support"
overview_l1: "This skill provides comprehensive expertise in programmatic PowerPoint presentation generation across multiple languages and libraries. Use it when building automated slide deck generators, creating report presentations from data, designing reusable slide templates with consistent branding, adding charts and data visualizations to slides, populating existing templates with dynamic content, or batch-generating presentations from datasets. Key capabilities include library selection (python-pptx, PptxGenJS, Apache POI, LibreOffice), slide layout design patterns, chart and data visualization integration (bar, line, pie, scatter, combo charts), master slide and theme management for brand consistency, template-based generation with placeholder population, batch deck generation from structured data, speaker notes and animation configuration, and testing strategies for slide content verification. The expected output is production-ready PowerPoint files with professional layouts, consistent branding, accurate data visualizations, and optimized file sizes. Trigger phrases: pptx generation, PowerPoint automation, slide deck generator, presentation builder, python-pptx, PptxGenJS, slide template, chart slides, batch presentations, master slides."
---

# PPTX Generation

Structured guidance for building systems that generate professional PowerPoint presentations programmatically. Covers library selection, slide layout design, chart integration, master slide management, template-based generation, batch processing, and quality assurance strategies for automated presentation pipelines.

## When to Use This Skill

Use this skill for:

- Building automated presentation generators from structured data
- Creating report decks (financial summaries, analytics dashboards, project status updates)
- Designing reusable slide templates with consistent corporate branding
- Adding charts, tables, and data visualizations to slides programmatically
- Populating existing PowerPoint templates with dynamic content
- Batch-generating personalized slide decks from datasets (mail merge pattern)
- Integrating presentation generation into CI/CD pipelines or reporting workflows
- Converting Markdown, JSON, or database records into formatted slide decks

**Trigger phrases**: "pptx", "PowerPoint generation", "slide deck", "presentation builder", "python-pptx", "PptxGenJS", "slide template", "chart slides", "automated reports", "batch presentations", "slide layouts", "master slides", "branding deck", "report generator", "slide automation"

## What This Skill Does

Provides presentation generation patterns including:

- **Library Selection**: Decision matrix for python-pptx, PptxGenJS, Apache POI, and LibreOffice approaches
- **Slide Design**: Layout patterns for title, content, two-column, section divider, and closing slides
- **Charts and Data**: Bar, line, pie, scatter, and combo charts with data-driven generation
- **Master Slides**: Theme management, color schemes, font families, and brand consistency
- **Templates**: Loading existing .pptx templates, populating placeholders, and extending layouts
- **Batch Generation**: Mail merge patterns, data-driven deck creation, and parallel processing
- **Quality Assurance**: Slide count verification, content extraction, visual validation, and file size optimization

## Instructions

For handbook, presentation or cross-format document work, apply `[[hallmark-design]]` and its `references/cross-format-patterns.md` to the composition, and `[[anti-slop-editing]]` to prose. These are the existing design/prose owners; format-specific rendering and verification remain here. Do not transfer app-specific layout bans into every document format.

For an explicitly requested retained-handbook export, follow [retained-handbook-export.md](references/retained-handbook-export.md): shared storyboard/figures, native effects, source budget, aspect fit, actual playback and standalone package verification. HTML documentation refresh alone does not request this export.

When that storyboard requires automatic builds, use the existing native template or the bounded [native fade recipe](references/native-motion.md) and [native_motion.py](scripts/native_motion.py) from the retained exporter. A slide crossfade does not animate process steps or plotted chart series. Missing native playback is a review gap; omitting required effects is an implementation failure.

### Step 1: Library Selection

Full walkthrough: [step-1-library-selection.md](references/step-1-library-selection.md) (load this step when you reach it).

### Step 2: Python python-pptx Fundamentals

Full walkthrough: [step-2-python-python-pptx-fundamentals.md](references/step-2-python-python-pptx-fundamentals.md) (load this step when you reach it).

### Step 3: JavaScript PptxGenJS

Full walkthrough: [step-3-javascript-pptxgenjs.md](references/step-3-javascript-pptxgenjs.md) (load this step when you reach it).

### Step 4: Slide Design Patterns

Full walkthrough: [step-4-slide-design-patterns.md](references/step-4-slide-design-patterns.md) (load this step when you reach it).

### Step 5: Charts and Data Visualization

Full walkthrough: [step-5-charts-and-data-visualization.md](references/step-5-charts-and-data-visualization.md) (load this step when you reach it).

### Step 6: Advanced Features

Full walkthrough: [step-6-advanced-features.md](references/step-6-advanced-features.md) (load this step when you reach it).

### Step 7: Template-Based Generation

Full walkthrough: [step-7-template-based-generation.md](references/step-7-template-based-generation.md) (load this step when you reach it).

### Step 8: Testing and Quality Assurance

Full walkthrough: [step-8-testing-and-quality-assurance.md](references/step-8-testing-and-quality-assurance.md) (load this step when you reach it).

## Document Style

Slide tables, lead-ins, and enumerations follow the owning rule `catalog/rules/documents/document-style.md`. The table samples in Steps 2 and 3 already use its neutral header and alternating rows; keep those defaults when a theme supplies its own colors.

## Font Sizes

This skill owns the slide rules (owner, 2026-12-07). Other skills reference them and do not restate them. The full table, thresholds and worked fixes are in [slide-rules.md](references/slide-rules.md).

1. Pick every font size from this list: 16, 18, 20, 24, 28, 32, 36, 40, 44, 48, 54, 60, 66, 72, 80, 88, 96.
2. Never go below 16 pt. This includes template chrome: footers, slide numbers, dates, source lines, table cells, chart labels, and text boxes placed on the slide layout or master. Use a smaller size only when the user explicitly asks for it.
3. The rule applies to the size a viewer actually sees, including a size the slide inherits from its layout, master or presentation defaults. A template that sets a 12 pt footer breaks the rule even when the slide XML names no size.
4. Never turn on "shrink text on overflow" (`normAutofit`, `fit: 'shrink'`, `MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE`). It renders text below the size you set. If text does not fit, shorten it, widen the box or split the slide.
5. Use one type scale per deck: each role (title, heading, body, caption, footer) uses one size on every slide. Defaults: title 36 to 44, heading 28 to 32, body 20 to 24, caption and footer 16 to 18.
6. `scripts/check_font_sizes.py <deck.pptx>` checks every effective size, chrome and shrink-on-overflow (exit 0 clean, 1 violation, 2 unverified or unreadable). The Render-and-Grade Loop below runs it for you; a size the user explicitly asked for is passed with `--allow <pt>`.

## Render-and-Grade Loop

After every build or edit of a deck, and before you report it as done:

1. Run the installed verifier: `python ~/.nexus-hub/skills/specialized-domains/pptx-generation/scripts/verify_deck.py <deck.pptx>`. It checks every font size, renders each slide to PNG (PowerPoint on Windows, LibreOffice elsewhere), grades layout and content against [slide-rules.md](references/slide-rules.md), and records the grade for this exact file.
2. Fix every `FAIL` line, then run it again. Repeat until it exits 0.
3. Open every PNG it lists and describe what each slide shows in your report. Treat `WARN` lines as review items.
4. Exit 2 means unverified (for example no renderer, or no measured text bounds off Windows): report the deck as unverified and name the checks that did not run. Never call an unverified deck done.

Under the hood `verify_deck.py` runs `scripts/check_font_sizes.py`, then `scripts/render_powerpoint.ps1` or `scripts/render_libreoffice.py` (both write the [audit-schema.json](references/audit-schema.json) shape), then `scripts/grade_deck.py`.

Build and grade the deck inside the workspace; copy it elsewhere only after it passes. On Claude Code, Codex and Cursor a turn-end hook re-checks every deck changed in the session and sends you back once when a deck has no passing grade. Codex runs it only after the user trusts the `deck-gate` hook through `/hooks`.

## Slide Layout

- Size every shape to its text. A large shape holding a little text is a defect.
- Leave no large empty area on a slide, including a band between the content and the footer.
- Align the edges of sibling shapes and keep the gaps between them consistent.

## Slide Content

- Keep slides simple and short. Detail goes into a one- or two-page handout built with [[docx-generation]] or [[pdf-document-generation]], not onto the slide.
- Slide prose follows [[anti-slop-editing]], which owns the patterns to avoid.
- Build and grade decks inside the workspace; copy a deck elsewhere (OneDrive, a shared drive) only after it is graded.

## Rule Ownership

| Concern | Owner |
|---|---|
| Slide sizes, layout and content rules; the slide checker and verifier | `pptx-generation` (this skill) |
| Render-and-look principle; 1500 px capture cap | `catalog/rules/html/visual-self-verification.md` |
| Table header, row banding, lead-ins, enumerations | `catalog/rules/documents/document-style.md` |
| Slop patterns | [[anti-slop-editing]] |
| Editing a deck the agent did not create | [[user-edit-preservation]] |
| When the slide-deck gate applies and its severity | [[quality-gate-definitions]] |

## Existing-Deliverable Revision

Once a deliverable exists, the user may have edited it, so revising it follows `user-edit-preservation`, which owns this procedure:

1. Before changing the file, run `edit_guard.py check <file>` from that skill. On any exit other than 0, do not write: run `diff` (with no record, exit 4, run `diff <file> --against <your own generated copy>`, for example `out/deck.pptx`), and end your turn with that skill's three-part reply (what the user changed, suggestions on their edits or "None", and your plan ending in a question). Write only after the user says yes.
2. Edit the current file: open it with the library and change only the targeted slides. Do not rerun the generator over it.
3. If a rebuild is unavoidable, save to a working path (for example `deck.revised.pptx`), merge the user's edits in from `edit_guard.py diff`, show the result, and ask before replacing the original.
4. Never save or copy directly onto a file the user can open (their folder, OneDrive, SharePoint, or a shared drive).
5. After every save, run `edit_guard.py record <file> --from write`.

Every example under `references/` that saves over a file which may already exist calls `guard_existing()` first and `record_saved()` after:

```python
import subprocess
import sys
from pathlib import Path

# The installed user-edit-preservation skill folder (for example ~/.claude/skills/ on Claude Code).
EDIT_GUARD = Path("~/.claude/skills/user-edit-preservation/scripts/edit_guard.py").expanduser()


def guard_existing(path) -> None:
    """Refuse to overwrite a file the user changed since it was last recorded (or never recorded)."""
    if Path(path).exists() and subprocess.run([sys.executable, str(EDIT_GUARD), "check", str(path)]).returncode:
        raise SystemExit(f"{path} changed or cannot be verified: follow user-edit-preservation before saving")


def record_saved(path) -> None:
    """Record what the agent just wrote, so a later user edit is detectable."""
    subprocess.run([sys.executable, str(EDIT_GUARD), "record", str(path), "--from", "write"], check=False)
```

## Common Rationalizations

| Rationalization | Reality |
|---|---|
| "I'll position every shape with absolute coordinates, layouts are fiddly" | Hard-coded coordinates break the moment the template theme or slide size changes, and brand consistency drifts slide to slide. Using master-slide placeholders is what keeps a 40-slide deck on-brand. |
| "The deck looks right when I open it, no need to assert content" | Visual inspection misses the slide whose data field silently rendered empty because the placeholder name changed. Extracting and asserting text content is the only check that scales past a handful of slides. |
| "Embedding full-resolution images is fine" | Unoptimized images balloon a deck to tens of megabytes that will not email or upload; resizing before embedding keeps the file within budget. |
| "The chart shows numbers, so the data is correct" | A chart can render with the wrong series mapped to the wrong axis and still look plausible. Re-reading the chart XML and asserting the series values is what catches a swapped column. |
| "14 pt fits the footer better" | Text below 16 pt is hard to read when projected or shared on a call, and the owner's rule names footers explicitly. Shorten the footer or drop it. |
| "Shrink-on-overflow keeps the text inside the box" | It keeps the text inside the box by rendering it below the size you set, so the deck breaks the size rule while the XML looks compliant. Shorten the text, widen the box or split the slide. |
| "The template set that size, not me" | The viewer sees the inherited size either way. Inherited layout and master sizes count; override them on the slide or fix the template. |
| "The deck has fade transitions, so the required motion is covered" | A transition can reveal a fully drawn static chart and process. Verify the planned native shape/series effects and automatic triggers, then inspect timed native playback. |

## Verification

- [ ] The generated file opens normally in the target presentation application without repair; ZIP/XML parsing is recorded separately as package validation
- [ ] Slide count matches the expected number of data items
- [ ] A content-extraction test asserts the expected text appears on each slide (not visual inspection)
- [ ] Table dimensions (rows, columns) match the input data
- [ ] Speaker notes are populated where expected and hyperlinks resolve to valid URLs
- [ ] `verify_deck.py <deck.pptx>` from the installed copy exits 0 (or the deck is reported as unverified with the checks that did not run), and every slide PNG it listed was viewed and described
- [ ] Output file size stays within budget (images optimized before embedding)
- [ ] A LibreOffice headless conversion runs in CI for visual regression
- [ ] When retained motion is required, its process/comparison and chart-series effects exist with automatic triggers, and native timed playback confirms the intended sequence; unavailable playback remains explicitly unverified

## Related Skills

- [[docx-generation]] -- the Word-document counterpart sharing the same library-selection approach
- [[pdf-document-generation]] -- export the deck to fixed-layout PDF for distribution
- [[xlsx-generation]] -- generate the source spreadsheets that feed the chart data
- [[python-expert]] -- Python language patterns for presentation generation backends
- [[creative-generation]] -- slide content ideation and structured deck direction upstream of generation
