- A Paper runner now reserves 384 MiB plus 6 MiB a contract, not 256 MiB plus 16 MiB: measured on pools of 209 and
  518 contracts, memory levels off at about 252 MiB plus 2.7 MiB a contract once the native cache holds its last
  10 000 marks and funding updates a contract. A 518-contract pool reserves 3 520 MiB instead of 8 576, so it fits
  the default 3.5 GiB budget; one or a few contracts reserve slightly more (#4143).
