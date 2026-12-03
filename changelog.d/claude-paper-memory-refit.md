- A Paper runner now reserves 512 MiB plus 8 MiB a contract, not 256 MiB plus 16 MiB. Measured on pools of 209 and
  518 contracts, memory levels off at about 250 MiB plus 2.7 MiB a contract once the native cache holds its last
  10 000 marks and funding updates a contract. Up to 28 contracts a run reserves more than before, from 37 on less:
  518 contracts reserve 4 672 MiB instead of 8 576, which still needs a `TRADE_PAPER_MEMORY` above the default
  3.5 GiB (#4143).
