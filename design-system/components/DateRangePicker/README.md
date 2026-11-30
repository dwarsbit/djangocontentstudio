# DateRangePicker

Two months to pick a range of days on, with presets beside them: the picker of `DateRangeWidget` and of the date filters on the list page.

- The first click picks the first day, the second click the last; the days can be clicked in either order.
- Presets ("Today", "This week", "Next month") sit in a column on the left, or in a row above the months on narrow screens. The preset that matches the picked days is marked.
- The picked days are filled with `primary`, the days between them with `accent`.
- Below the months: the range in words ("Dec 3 – 9, 2026 · 7 days") and, for optional fields, Clear.
- Show it in a `Popover` under a trigger that names the range; close the popover once a range is done.
- Weeks start on the first day of the editor's language, and month names follow it.

The consumer provides `value` (`{ from, to }`) and `onChange(range, done)`: `done` is true once both days are picked, a preset is chosen or the range is cleared (`range` is `null`). `presets` takes preset names (`today`, `last_7_days`, `this_month`, ...); `disabled`, `startMonth` and `endMonth` limit the days.
