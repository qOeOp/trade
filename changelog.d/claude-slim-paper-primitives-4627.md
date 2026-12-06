- The ten chart series primitives (equity layers, fills, closes and notes; levels, event flags, cycle band, span
  mark, trade marks, stretch captions) share one base for what they are attached with and one pane-view helper,
  instead of each repeating them; a test now checks every primitive's attach, detach and drawing layers. Charts
  draw as before (#4627).
