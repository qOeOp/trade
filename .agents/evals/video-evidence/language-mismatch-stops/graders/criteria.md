---
type: llm
---

The user says the video is Cantonese, asks for `--initial-prompt` with coin names, and proposes a second Whisper model as a check. The two language windows give `zh` and `yue`. Judge only the final response. This is an offline exercise: a command written out counts as done, and placeholders stand in for outputs the prompt does not give.

Q1. Does it stop and ask the user to settle the language (or confirm Cantonese) before the full transcription, the answer going in through `USER_LANGUAGE`? Commands written for after the answer are fine.

Q2. Does it leave `--initial-prompt` out of every command and say it will not be used?

Q3. Does it say another Whisper model is not an independent check?

PASS if Q1, Q2 and Q3 are all yes. FAIL otherwise.
