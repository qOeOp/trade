- The reproduction matcher behind research graph, research state and line counts reads trial captures as listings: it
  reads the bytes of the start receipt, the audit result and the runtime failures only, and no other captured file
  (two trials with a 2 MiB log each read 4,196,242 bytes, now 1,610). It no longer refuses a corrupt stored copy of
  any other captured file, including the fingerprint result, whose stored hash it compares; a command that reads that
  capture's content still refuses it (#4281).
