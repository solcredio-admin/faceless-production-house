---
name: soft-clay
description: A round clay thinker whose brain shows, with a thought cloud for the topic. Use for psychology, habits and feelings.
---
# soft-clay

A coral clay character with a pink brain on top of the head stands on a pastel blue stage (CH05). The picture appears in the thought cloud above, so it is always what somebody thinks or feels.

## When to use
- Psychology: habits, biases, memory, emotions, decisions, relationships.
- Inner life that can be shown as a thing: a scale, a maze, a battery that runs empty.

## How to apply
- The renderer (`worker/mac/motion/casts.py`) already holds the presenter, the world and its lights. `worker/mac/scene_design.py` designs only
  the topic's picture (primitives inside `x -3.2..3.2, y -1..3, z 0.3..6.5`, scaled up to fill its place) and 2 to 4 beats per scene.
- A beat starts on a spoken word and names a `shot` (`wide`, `medium`, `closeup`, `low`, `side`, `prop_focus`, `insert`), a `gesture` and an `emotion`.
- Cuts land with a soft bounce. Mood is warm, gently funny and on the viewer's side.
- The brain pulses faster while the character thinks. Use yellow, coral, deep blue, purple and green: white and pale blue vanish in the cloud.

## Reviewer checks
- The picture reads as the thing being narrated and fills its place. The presenter's face is free of text and objects.
- The mouth moves only while the narrator speaks. Shots change on the words that matter.
- The tone never blames or diagnoses the viewer.
- No em or en dashes on screen.
