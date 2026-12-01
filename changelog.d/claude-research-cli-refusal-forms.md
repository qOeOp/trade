- Research CLI: refusals show the correct form. A usage error of a command that takes runner arguments ends with
  their shape after `--`; `registration add --retry-of` (or any other body field given as an option) says the field
  goes in the `--body` JSON; an empty `--subject` value is refused with the subject form. `candidate export`'s
  `PATH_EXISTS` names a free `--output` in `expected`, and `SOURCE_PRECHECK_REQUIRED` says the prechecks map takes the
  `source review` review_id, not the precheck's trial_id.
