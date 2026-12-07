- `research history` (the History page) holds less memory: the market's newest day is found by decoding only the bar
  file's two columns it reads, not the whole newest month file, and the participants' economic evidence is assessed
  20 runs at a time. The Web container admits one `research history` at a time, priced at the 767 MiB it was seen to
  hold (768 MiB), so two no longer run together and get OOM-killed (#4821).
