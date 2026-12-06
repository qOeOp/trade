- In the dark theme, a highlighted row in a menu, picker or other popup now selects with a deeper blue of the same hue,
  so its faint and muted text (a menu hint, the research-line picker's dates) holds WCAG AA 4.5:1 (#4736).
- Text actions (`--link`) are a step darker in light and lighter in dark, so they hold 4.5:1 on the frame too, and
  `npm run check` now computes the text tokens' contrast on their surfaces from `tokens.css`.
