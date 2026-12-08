- Research (fix): `judgment add` refuses `SUBJECT_UNKNOWN` for a trial or registration of another line (a trial of no
  line, such as an explore or precheck, stays a subject of any line's judgment), and `INTERPRETATION_REQUIRED` counts
  only the line's own interpretations, so a judgment filed on one line no longer lifts another line's gate (#4982).
