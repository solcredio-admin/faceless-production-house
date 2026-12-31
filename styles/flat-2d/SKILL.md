---
name: flat-2d
description: A papercraft analyst in a green and gold city of cut card. Use for business, money, products and step by step stories.
---
# flat-2d

A papercraft analyst with gold glasses presents beside two giant paper coins (CH02). Three card skylines, coin stacks, clouds and a paper plane move behind. Everything is matte.

## When to use
- Business and finance: companies, prices, products, decisions.
- Stories with gains and losses that can pop up like a paper model.

## How to apply
- The renderer (`worker/mac/motion/casts.py`) already holds the presenter, the world and its lights. `worker/mac/scene_design.py` designs only
  the topic's picture (primitives inside `x -3.2..3.2, y -1..3, z 0.3..6.5`, scaled up to fill its place) and 2 to 4 beats per scene.
- A beat starts on a spoken word and names a `shot` (`wide`, `medium`, `closeup`, `low`, `side`, `prop_focus`, `insert`), a `gesture` and an `emotion`.
- The camera only slides sideways past the layers; the lens is long, so it stays flat like a rostrum shot.
- Round shapes are drawn as folded, many-sided paper. Use cream, gold, red, orange, sky blue and white: mid green vanishes in the city.

## Reviewer checks
- The picture reads as the thing being narrated and fills its place. The presenter's face is free of text and objects.
- The mouth moves only while the narrator speaks. Shots change on the words that matter.
- Money and amounts on screen match the narration.
- No em or en dashes on screen.
