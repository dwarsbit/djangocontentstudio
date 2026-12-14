# EmptyState

What a list, a grid or a table shows instead of rows: an illustration (page-sized empty states) or an icon in a mist tile (compact spots such as popovers, pickers and small cards), a short title, one line of explanation and one action.

- A truly empty list invites creation ("Create", "Upload media"); a list that search or filters empty says nothing matches and offers "Clear all filters".
- `illustration` names a picture of the set (see Illustration): `content` for an empty list, `results` while search or filters hide everything, `unavailable` for a page that is off or failed to load. It takes the icon's place.
- `icon` is for compact spots; the tile stays in the mist family.
- `title` is optional: the list page uses the description alone, the media library a title and a description.
- The action is one button, `primary` for creation and `outline` for clearing.
- Give it `className` to add a frame, such as the media library's dashed drop zone.

The consumer provides the copy and the action; the component centers them with 64px of vertical padding.
