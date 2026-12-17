# dialogue-3d

Two stylized low-poly 3D characters converse across a cozy lamp-lit studio or minimalist gallery stage while custom 3D educational props animate on the center table between them.

## When to use

- Conversational educational explainers (AI, tech, psychology, business, science misconceptions) where a curious host asks sharp questions and a companion breaks down how things really work.
- Topics that benefit from rapid shot/reverse-shot dialogue cuts (`two_shot`, `ots_a`, `ots_b`, `closeup_a`, `closeup_b`, `prop_focus`) to hold viewer retention.

## How to apply

- The Mac renderer uses `worker/mac/scene_design.py` (Claude Pro primary, `agy` CLI automatic failover) to choose the video `setting` (`cozy_room` or `clean_studio`) and per-scene `speaker`, `shot`, `emotion`, and center-table 3D educational props.
- Keep topic props inside `x -1.6..1.6, y -0.3..1.4, z 1.5..4.8` so they frame cleanly between Speaker A and Speaker B above the caption zone.
- Alternate speakers and camera angles across consecutive scenes rather than holding one wide shot.

## Reviewer checklist

- Opening scene establishes the two characters and a clear hook prop cleanly above the bottom captions.
- Camera alternates cleanly between wide two-shots, over-the-shoulder close-ups with shallow depth of field, and focused prop beats.
- Active speaker mouth and arm gestures match the spoken rhythm and settle cleanly during pauses.
