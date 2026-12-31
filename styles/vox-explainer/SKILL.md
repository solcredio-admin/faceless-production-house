---
name: vox-explainer
description: An old archivist solves history at the table of a candlelit map room. Use for history, mysteries and places.
---
# vox-explainer

An archivist with a wide hat, white moustache and red scarf stands behind a table (CH04). A route draws itself on the great map, the globe turns, candles flicker.

## When to use
- History: people, ships, battles, inventions, lost places.
- A question whose evidence can be laid on a table.

## How to apply
- The renderer (`worker/mac/motion/casts.py`) already holds the presenter, the world and its lights. `worker/mac/scene_design.py` designs only
  the topic's picture (primitives inside `x -3.2..3.2, y -1..3, z 0.3..6.5`, scaled up to fill its place) and 2 to 4 beats per scene.
- A beat starts on a spoken word and names a `shot` (`wide`, `medium`, `closeup`, `low`, `side`, `prop_focus`, `insert`), a `gesture` and an `emotion`.
- The camera pushes in slowly like a documentary. Use the `tense` and `dread` moods for the danger.
- The picture is a museum model in the period's materials: brass, ivory, red, sea blue, stone grey, copper. Dark brown vanishes.

## Reviewer checks
- The picture reads as the thing being narrated and fills its place. The presenter's face is free of text and objects.
- The mouth moves only while the narrator speaks. Shots change on the words that matter.
- Nothing in the picture is younger than the story.
- Nothing imitates a real publisher's logo, font or frame.
- No em or en dashes on screen.
