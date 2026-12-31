---
name: blender-3d
description: A workshop robot shows how things work in a neon-blue maker lab. Use for applied AI, software, devices and machines.
---
# blender-3d

A small white and orange robot with a glowing face presents beside a round projector pad (CH01). Gears turn, screens show live bars, a crane arm works overhead.

## When to use
- Applied AI and technology: tools, chips, networks, machines and how they work.
- A process that can be shown as a working model.

## How to apply
- The renderer (`worker/mac/motion/casts.py`) already holds the presenter, the world and its lights. `worker/mac/scene_design.py` designs only
  the topic's picture (primitives inside `x -3.2..3.2, y -1..3, z 0.3..6.5`, scaled up to fill its place) and 2 to 4 beats per scene.
- A beat starts on a spoken word and names a `shot` (`wide`, `medium`, `closeup`, `low`, `side`, `prop_focus`, `insert`), a `gesture` and an `emotion`.
- The camera moves in smooth arcs that close in. Mood is bright and playful.
- Give the picture white, orange, pink, cyan and yellow parts: dark navy vanishes in the lab.

## Reviewer checks
- The picture reads as the thing being narrated and fills its place. The presenter's face is free of text and objects.
- The mouth moves only while the narrator speaks. Shots change on the words that matter.
- The model works: something switches on, turns or assembles.
- No em or en dashes on screen.
