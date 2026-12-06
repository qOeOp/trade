- Minor fixes from the 2026-12-06 audit (#4706): a Paper stream resumed before the run wrote its journal no longer
  ends after `resumed`; a superscript digit in an egress CONNECT port, an IDE trial or comparison query or a CLI count
  or `--subject` ID is refused instead of raising; `write_metrics` refuses rows out of time order like the other
  writers; the Paper trade strip says "1 trade"; About shows a market import's refusal message beside its code; the
  remote Caddyfile is in `caddy fmt` form (no start-up warning) and CI keeps it so; the IDE image's fresh install
  picks the replay runtime by the same base as `runtime-image`.
