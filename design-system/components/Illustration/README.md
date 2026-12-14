# Illustration

Line drawings for page-sized empty states and, as PNG files, for the emails. One stroke weight, rounded ends and one accent spot per picture, drawn in the style of the Phosphor icons.

- Use it through `EmptyState`'s `illustration` on a page or a main card; popovers, pickers and small cards keep the icon tile.
- The colors are the theme tokens: lines in `foreground`, paper in `card`, the accent in `primary`, so dark mode and a site's accent color follow.
- It is decorative (`aria-hidden`): the title beside it says what is empty.
- Admin pictures: `content`, `results`, `media`, `notifications`, `backups`, `activity`, `email`, `unavailable`. Email pictures: `invite`, `password`, `two-factor`, `new-login`, `email-changed`, `test`, `digest`.
- A new picture is an .svg file in `frontend/src/components/illustrations` (viewBox 200x150, the color classes of `illustrations.css`), its name in `names.ts`, and for an email a PNG made with `npm run build:email-illustrations`.

The consumer provides the name and, if it needs another size, a class (`w-24 h-18`).
