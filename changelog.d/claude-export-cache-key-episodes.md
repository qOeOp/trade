- A cached market export is keyed by the lifecycle episodes it was asked for as well as their files, so an export of
  other episodes over the same window is no longer served the cached one (only a direct `market.export_catalogs`
  call could ask for that; registrations always pass episodes with their files). Cached lifecycle exports are made
  again once (#4261).
