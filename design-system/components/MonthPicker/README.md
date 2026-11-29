# MonthPicker

A grid of months with a year stepper, the picker of `MonthField` (`MonthWidget`), the month range filter and month table cells.

- The arrows step a year; the year itself opens a grid of twelve years for larger jumps, such as birth years.
- The picked month is filled with `primary`, the current month with `accent`.
- `startMonth` and `endMonth` offer only the months with a day between them; the arrows stop there.
- Show it in a `Popover` under a trigger that names the month in full ("March 2026"), with This month and, for optional fields, Clear below it.
- Month names follow the editor's language.

The consumer provides `selected` (any day of the month) and `onSelect`, which gets the month's first day.
