---
name: stick-figure
description: A glowing stick-figure astronaut on an observatory deck in violet space. Use for science, engineering and how it works.
---
# stick-figure

A white, glowing stick figure with a pink helmet ring floats beside two gyroscope rings that hold the picture (CH03). Behind the window: stars, a ringed planet, its moon.

## When to use
- Science and engineering: space, physics, energy, engines, scale.
- Abstract ideas and cause and effect that need one clear object.

## How to apply
- The renderer (`worker/mac/motion/casts.py`) already holds the presenter, the world and its lights. `worker/mac/scene_design.py` designs only
  the topic's picture (primitives inside `x -3.2..3.2, y -1..3, z 0.3..6.5`, scaled up to fill its place) and 2 to 4 beats per scene.
- A beat starts on a spoken word and names a `shot` (`wide`, `medium`, `closeup`, `low`, `side`, `prop_focus`, `insert`), a `gesture` and an `emotion`.
- The camera drifts, turns and rolls a little, as if weightless. Mood is wonder first, then the exact mechanism.
- Let only the part that matters glow. Use white, pink, cyan, amber and light grey: black and dark purple vanish.

## Reviewer checks
- The picture reads as the thing being narrated and fills its place. The presenter's face is free of text and objects.
- The mouth moves only while the narrator speaks. Shots change on the words that matter.
- Parts and order of the mechanism are right.
- No em or en dashes on screen.
