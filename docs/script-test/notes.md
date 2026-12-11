## Notes from reading the output (2026-12-11)

**There is no local column yet.** The first local request failed with HTTP 500, "Context size has been exceeded".
The model server has one 8192-token context shared by everything running at once, and this step's request did not fit
beside the other requests in flight. Raise `-c` on the llm service, or give the local model fewer facts, before
turning `script_revision` on with `script_llm: writer`.

Claude ran through Claude Code on a Pro login, not through the API call in `llm.py`. Same prompt, model and JSON
schema. It passed all three topics, FTX on the second attempt (the first cited a line without the claim's number).

Passing the checks does not mean every sentence is supported. Read by hand:

- FTX: "The real risk sat inside the family." has no claim behind it. "One token helped undo 32 billion dollars."
  is a conclusion; the cited line only gives the valuation.
- FTX: the user count and third-place rank are for July 2021, and the script drops the date.
- Voyager 1: "distance has a price ... So in 2017" suggests the thrusters were fired because of signal delay and
  fading power. The sheet does not say that. "173.02 AU" will also sound odd when read aloud.
- Antikythera: no unsupported statement found.
- The fact sheet splits "John J. Ray III" into two lines (existing sentence splitter).
