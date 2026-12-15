# Worker island (3D)

The landing page (`/`) renders the Worker Town as a React Three Fiber voxel island. It is a view of real worker data; it changes no workflow.

- Code: `dashboard/app/world/`. `Office.jsx` fetches `/api/workers` every 4 s, feeds `store.js`, and shows `World3D` unless WebGL is missing, the scene crashes, or the URL has `?classic` (old SVG town).
- The layout is the classic town's own block map: `lib/town.mjs` `buildTown(count)` (a sleeping hall in the middle, one room per worker round it, trails between, meadow and ponds around). `groundData.mjs` turns it into voxel lists (pure, tested); `Ground.jsx` draws them (instanced floors, walls, water, trees, furniture, beds, merged hover/click meshes per room). Bots walk the same trails with `findPath` from `town.mjs`.
- `Island.jsx` instancing helper, cherry tree, water shader, spray. `props.jsx` furniture library. `Worker.jsx` the bot. `faces.js` LED expressions. `state.mjs` room names, links, worker row to animation and face, HUD counts.
- Room names, themes and furniture come from the worker's job kind (same labels as the classic town). Tests: `dashboard/test/world-state.test.mjs`.
- Clicking a room glides to the room. Clicking a bot zooms to the bot and the camera follows it (rotate and zoom still work) until the panel is closed or reset is pressed.
- Worker states: working = typing/reading/reviewing/processing by job kind; idle; off or long idle = sleeping under the tree; down = broken face; just done = celebrating; recent failure = upset; unrecognised state = "?" face.
- No backend, database, auth or infrastructure changes. The curated upload and approval flow is untouched.
- The default and reset view is centred on the town (not the tree). One bot per task: a multi-task room (e.g. `tts+subtitles`) has a bot for each task, only the running one busy; the antenna tip blinks green when working, steady amber idle, grey asleep, red down. Bots collide (they wait, go round, then squeeze past); on uneven ground they pause, crouch and jump, while flat walking stays a hop.
- Review locally: `npm run dev` in `dashboard/`, open `/`. Hover or click buildings and workers; use the buttons for zoom, reset and fullscreen; drag to rotate, right-drag to pan.
- Reference art: `docs/design-reference/`.
