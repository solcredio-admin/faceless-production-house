# dialogue-3d

Two stylized low-poly 3D characters converse in a lamp-lit night room: the Host in an armchair and Agy, a hovering dark screen with the glowing four-colour arch. The topic's picture floats between them as a hologram.

## When to use

- Conversational educational explainers (AI, tech, psychology, business, science misconceptions) where a curious host asks sharp questions and a companion breaks down how things really work.
- Topics that benefit from rapid shot/reverse-shot dialogue cuts (`two_shot`, `ots_a`, `ots_b`, `closeup_a`, `closeup_b`, `low_b`, `prop_focus`, `insert`) to hold viewer retention.

## How to apply

- The Mac renderer uses `worker/mac/scene_design.py` (Claude Pro primary, `agy` CLI automatic failover) to write a beat storyboard: per scene a `mood` (`warm`, `tense`, `dread`) and 2 to 4 `beats`. Each beat starts on a spoken word and names the `shot`, the Host's `emotion`, the speaker's `gesture` and the listener's `reaction`. Topic objects can also appear on a spoken word.
- The characters need a two-voice script. A one-voice video in this style shows the topic picture full frame, without characters.
- Topic props are designed inside `x -3.2..3.2, y -1..5, z 0.5..6.8` and shown at 42% as the hologram; anything outside is pulled in.
- Alternate speakers and camera angles across consecutive scenes rather than holding one wide shot.

## Reviewer checklist

- Opening scene establishes the two characters and a clear hook prop cleanly above the bottom captions.
- Camera alternates cleanly between wide two-shots, over-the-shoulder close-ups with shallow depth of field, and focused prop beats.
- Active speaker mouth and arm gestures match the spoken rhythm and settle cleanly during pauses.
