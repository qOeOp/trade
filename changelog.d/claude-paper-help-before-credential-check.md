- `python -m engine.paper --help` answers in a shell that holds a variable named like a credential (a research data
  key such as `FRED_API_KEY`). The runner reads its arguments first, so a malformed command line now gets argparse's
  usage error before the credential check; every run is still refused with one in its environment
  (`PAPER_CREDENTIALS_PRESENT`) (#4177 item 2).
