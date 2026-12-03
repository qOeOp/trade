- product-doctor: `doctor.py run` and `probe` also note which JavaScript and TypeScript files had a function run in a
  Node process (its V8 coverage, outside test runs), and `report` and `scan`'s `never_ran` name those files too: the
  IDE and other non-Python objects no longer read as reached while no audit opened them (#4144).
