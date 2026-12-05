- The IDE page is built as `index.html` plus hashed files under `/assets/`, which `ide.py serve` sends with
  `Cache-Control: private, max-age=31536000, immutable`; a service restart or token change re-sends only the
  360-byte page instead of the whole 1.1 MB self-contained one. The remote Caddyfile's `script-src` drops
  `'unsafe-inline'` and allows by its hash only the inline script of OAuth2 Proxy's error page. Fonts stay inside the
  stylesheet as before (#4253).
