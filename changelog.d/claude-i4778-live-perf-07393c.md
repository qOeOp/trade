- The Live control's 10 s passes no longer grow with the runs it keeps: an ended run whose resources are removed is
  read without asking Docker until its lifecycle journal gains a row, and its stop reason is read again only when its
  journal grows (#4778). The Telegram notifier writes `notify/state.json` only when it changed, and a run that never
  ends keeps only the sent keys of the fills among its latest 200 order rows (#4779). A Live runner's held and warm-up
  timers and an entry's account comparison read the open-order indexes instead of building every order the run ever
  sent (#4780). The Paper reconciliation probes each image's replay code once, whatever contracts are asked (#4781).
