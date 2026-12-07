# Regulation Watch (`compliance/regulation_watch`)

This skill compares two saved snapshots of a regulation page and turns the
effective dates an operator enters into a calendar. It decides "changed or not"
on normalised text, the same way every time, so a cycle with no change costs no
reading; when something changed, it returns the hunks of changed paragraphs,
side by side (above 1,000 paragraph insertions and deletions, one hunk that can
also hold unchanged paragraphs), and a change report ready for
`office/docx_renderer`. The skill makes no
model call, reads no file and writes none, and makes no legal interpretation:
whether a change matters, or whether a rule applies, stays with you and the
operator.

## When to use it

- The repeated check of a watched regulation: the host fetches the page and
  saves it; on the next cycle it passes the saved previous and current text.
- Keeping effective dates in a calendar and a list ordered by days to go.

## When not to use it

Not for fetching pages, reading PDF or other binary files (convert them to text
first), or reading a single page once. Not for legal advice.

## The request

Every request has `action` and `as_of` (`YYYY-MM-DD`, from the caller; the skill
reads no clock).

- `diff`: `item` (`{"id", "title", "jurisdiction"}`), `previous_snapshot` and
  `current_snapshot`.
- `calendar`: `watchlist`, and optionally `dtstamp` (`YYYY-MM-DDTHH:MM:SSZ`;
  default `as_of` at `00:00:00Z`).
- `validate`: any of `watchlist`, `item`, `previous_snapshot`,
  `current_snapshot`, at least one.

A watchlist holds 1 to 500 items `{"id", "title", "jurisdiction",
"effective_dates"}`: `id` matches `[a-z0-9][a-z0-9_.-]{0,63}` (ASCII) and is
unique; `title` has 1 to 200 characters once U+0020 spaces are trimmed from both
ends; `jurisdiction` has 1 to 100 characters; `effective_dates` holds 0 to 50
entries `{"date", "label"}` (`label` 1 to 200 characters), no two with the same
date and label. An `item` of `diff` or `validate` has no `effective_dates`.
Titles, jurisdictions and labels may hold no control character (U+0000 to
U+001F, U+007F).

A snapshot is `{"text", "media_type", "label"}`: `media_type` `text/html` or
`text/plain`; `text` at most 2,000,000 characters with none of U+0000 to U+0008,
U+000B, U+000C and U+000E to U+001F (the mark of a binary file read as text);
`label` optional, 1 to 100 characters, used in the report (default `previous` or
`current`). After normalisation a snapshot has at most 5,000 paragraphs. Every
string that reaches the report or the calendar may hold only characters that
XML 1.0 allows; a lone surrogate is refused anywhere in the request.

## How snapshots are normalised

CR LF and a lone CR become a line feed. In `text/plain`, paragraphs are runs of
lines separated by lines that hold only spaces, tabs, form feeds, vertical tabs
or U+00A0. In `text/html`, steps 3 to 5 of the catalog page's normalisation give
the paragraphs. In every paragraph
each run of spaces, tabs, line feeds, form feeds, vertical tabs, carriage
returns and U+00A0 becomes one space, the ends are trimmed, and empty paragraphs
are dropped.

## Reading the result

- `diff`: `changed`; the four hashes (raw and normalised); `hunks`, each
  `added`, `removed` or `replaced`, with the paragraph ranges and the paragraphs
  `before` and `after`; `counts`; and `report`. Pass `report` as the `document`
  of `office/docx_renderer` to get a Word file. The common first and last
  paragraphs (the longest common prefix and suffix of the two paragraph lists)
  stay outside every hunk. When the shortest edit script would need more than
  1,000 paragraph insertions and deletions, everything between them is one
  hunk and `DIFF_COARSENED` fires.
- `calendar`: `ics`, the iCalendar text, to save as an `.ics` file; `upcoming`
  and `past_due`, each entry with `days_until`.
- `validate`: `checks` and `counts`; a count whose input was not given is
  `null`, and `items` and `effective_dates` count the watchlist only.
- `checks` has one entry per finding that fired, in this order:
  `SNAPSHOT_EMPTY_AFTER_NORMALIZATION`, `EFFECTIVE_DATE_PASSED`,
  `DIFF_COARSENED` — warnings — then `NO_EFFECTIVE_DATES`, `LARGE_DIFF` (fewer
  than half of the longer snapshot's paragraphs outside every hunk) and
  `DUPLICATE_ITEM_TITLE`, which are informational. `fired_any` is true for
  `validate` when a warning fired, for `diff` when `changed` is true or a
  warning fired, and for `calendar` when `upcoming` is not empty or a warning
  fired.

## Errors

An error result is `{"status": "error", "error": {"code", "detail"}}` and
nothing else. The checks run in a fixed order, and the first that fails gives
the code: `INVALID_REQUEST`, `MISSING_AS_OF`, `INVALID_DATE`,
`INVALID_WATCHLIST`, `DUPLICATE_ITEM_ID`, `INVALID_DATE` or `INVALID_WATCHLIST`
for the effective dates, `SNAPSHOT_TOO_LARGE`, `SNAPSHOT_UNREADABLE`,
`ILLEGAL_XML_CHARS` and `SNAPSHOT_TOO_LARGE` again for the paragraph count; the
catalog page gives each check. The detail has a fixed `reason` and, where it
helps, a `path` such as `watchlist[1].id` or the `snapshot` (`previous` or
`current`). An unexpected internal fault returns the code `INTERNAL_ERROR` with
`{"reason": "internal_error", "exception": <class name>}`. No detail repeats
text from the request.
