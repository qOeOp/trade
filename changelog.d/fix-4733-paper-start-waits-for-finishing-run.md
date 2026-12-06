- Paper actions that could only wait on the lifecycle lock and be refused are no longer offered: while a run is stopping
  and sealing, ended and being sealed or resumed, being resumed, or another version is being started, Run paper's
  Start and the "Delete run?" dialog's Delete are disabled and name that operation, and a run's Run again, Resume and
  Delete (on its tile and in its right-click menu) are off; each comes back by itself once the operation is done. A
  start from the Live page meanwhile is refused at once (`PAPER_LIFECYCLE_BUSY`) instead of waiting up to two minutes
  on the lock (#4733, #4738, #4753).
