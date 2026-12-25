# Named places: design

Status: built. The language is described in LANGUAGE.md under **Named places**.

## Goal

Point at a cell by name instead of by coordinates.

```text
flow(world.cell(0, 9), \right, 24)      an address
flow(fill, 24)                          a named place
```

Coordinates have two problems. You can't tell what `(0, 9)` is without finding it, and it goes on pointing at `(0, 9)` when the music that was there moves.

The example scores show how much this matters:

| In the example scores before names | Count |
| --- | --- |
| `flow` calls | 187 |
| `world.cell` addresses | 183 |
| Different cells they point at | 76 |
| Cells pointed at more than once | 35 |

Borrowed Light alone had 143 of the addresses.

## Naming a place

Write a name and a colon in front of the cell's instruction:

```text
fill: note(4, step: 1/2) | note(5, step: 1/2) | note(7, step: 1/2)
```

- The name belongs to the cell. The instruction works exactly as before, and the name takes no time.
- `fill:` alone names an empty cell.
- A name works across the whole score. No playhead has to visit it first, as with `def`.
- Two cells can't share a name. Phrases, functions, places, regions and sequences can't share one either.
- A `def` cell can't be named, because playheads don't play it.

This spelling is free. A cell that starts this way is refused today, so no existing score changes meaning.

## Using a place

A name works wherever an address does:

```text
flow(fill, 4)
flow(fill, sectionLength, curve: \accelerate)
fill.set(\degree, 7)
fill.replace({ rest(1) })
fill.transpose(12)
```

If a playhead has a variable with the same name, the variable wins on that playhead, as it does for phrases.

### A shorter `flow`

`flow` needs a direction today. In the examples, 171 of 187 detours go right, so right becomes the default:

| Write | Means |
| --- | --- |
| `flow(fill, 4)` | start at `fill`, head right, come back after 4 beats |
| `flow(fill, \down, 4)` | the same, heading down |
| `flow(world.cell(0, 9), 4)` | also works with an address |

With two plain values, the second is the length. `flow(fill, \down)` is still an error that asks for a length. To send every visit another way, name an arrow cell, as in `fill: <`.

## Moving, copying and removing

| Change | What happens to the name |
| --- | --- |
| Edit the instruction | You see and edit the name with it. |
| Cut and paste | The name moves too, and every `flow(fill, …)` follows. |
| Copy and paste | The original keeps the name. The copy has none, and the status line says so. |
| Mirror or transform a selection | Names move with their cells. If a cell is repeated, the first keeps the name. |
| A cell rewrites the place with `set`, `replace` or `transpose` | The name stays. |
| `place(patch, into: …)` during playback | Names stay where they are. A patch carries instructions only. |
| Clear the cell, or delete the name | Allowed, with a warning such as "fill is still used by 3 cells". |

Removing a name has to be allowed, because cut and paste are two separate edits. If a playhead reaches `flow(fill, 4)` while the name is missing, that part stops and says "There's no place called fill".

## In the editor

- The Grid shows the name with the instruction, or alone when the cell is too small for both.
- The dashed line from a `flow` to its starting cell works for names too.
- **Score → Places → Name This Place…** adds a name to the selected cell and offers to replace its coordinates with the name throughout the score.
- **Score → Places → Rename Place…** changes the name everywhere it is used, including arrangement sections. If a section changes, playback goes back to the start.

## How it would be stored

Names are kept in a table beside the grid, from name to position. The cell itself still holds only its instruction. Everything that reads cells, such as playback, `get` and phrase tools, is then unaffected.

In a saved score the name is part of the cell's text, as in `"fill: note(4)"`. Existing scores load unchanged. Earlier versions of boustro can't open a score that uses names.

## Alternatives considered

| Idea | Why not |
| --- | --- |
| A separate label cell, such as `mark(\fill)` | Of the 76 cells the examples point at, 66 are in the first column. A label cell would push each of those rows along by one. |
| Use named regions, as in `flow(region, …)` | A region is stored outside the grid. It isn't visible in the cell, and it doesn't move when the music does. |
| `flow(\fill, 4)` with a backslash | `play(riff)` already uses a plain name for something defined on the grid. Two styles would be harder to learn. |
| Make a named row into a phrase instead | Better when a row has only fixed notes, and `Convert Row to Phrase` does it now. Detours also reach recordings, harmony, arrows and rows that change. |

## Building it

1. **Core:** naming, lookup, the shorter `flow`, saving and snapshots. Done when copies of the example scores with every address turned into a name match the originals event for event. All nine scores that use addresses match: 183 addresses and 94,757 events.
2. **Editor:** display, cut, copy and paste, warnings, the dashed line, and the two commands. Done when a named row can be cut and pasted during playback and its detours still arrive.
3. **Examples and guide:** use names in the example scores and rewrite chapters 12 and 13 of the guide, which are harder to read because of coordinates.

## Left out for now

- **Ending a detour by itself.** `flow(fill)` could run to the end of the passage, but it needs a way to mark where a passage ends.
- **Names for each copy of a sequence.** A copied sequence would point at the original's places. Keep using `cell(x, y)` there, which already counts from the copy's own corner.
- **Jumping without returning.** A `jump(fill)` would be a small addition later. Arrows and `branch` can already steer a playhead for good, one cell at a time.

## Decisions made

1. **`fill: note(4)`** in the cell itself, rather than a separate label cell.
2. **`flow(fill, 4)`** with a plain name, rather than `\fill`.
3. **Right as the default direction.**
4. **A copy loses the name**, rather than being given a new one such as `fill2`.
