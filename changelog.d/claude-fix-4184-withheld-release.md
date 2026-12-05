- The release workflow now releases a version whose commit main-ready withheld while its builds ran and then moved past:
  once every push run of that commit has ended, it decides about the commit itself from the same checks and tested
  artifacts main-ready uses, instead of waiting until it gives up (#4184).
