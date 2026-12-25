# Written phrases: design

Status: all four steps are done. `without`, `with`, named variations and `steps` were added afterwards. The language is described in LANGUAGE.md under **Written phrases**.

## Goal

Write a phrase directly, name it, and play or transform it from any part. Today a phrase can only be captured from events that have already played, so composed material is written as rows of `note` and `rest` cells, usually by a Python script.

```text
def riff = phrase([0, 36], [3/2, 43, accent:0.7], [2, 41, hold:1/2], beats:4, amp:0.12)

play(riff)
play(riff.transpose(5))
play([riff, answer].interleaveX(strip:4), beats:sectionLength)
```

## Writing a phrase

`phrase(event, event, …, beats:length, column:span, shared parameters)`

An event is `[at, pitch, named parameters]`.

| Part | Meaning |
| --- | --- |
| `at` | Onset in beats from the start of the phrase: at least 0 and less than `beats`. Events may be in any order. |
| `pitch` | Whatever `note` accepts: a number, or an array for a chord. |
| named parameters | Whatever `note` accepts, including `hold`, `hits`, `step` and `instrument`. |
| `beats` | Required length. Silence between events and at the end is implied. |
| `column` | Column width for slicing, mirroring and interleaving. Defaults to the project tick, as in `capture`. `beats` must be a whole number of columns. |
| shared parameters | Apply to every event that does not set its own value. |

- **Overlaps are allowed.** `at` places an event and `hold` sets its length. Neither moves the next event. `hold` keeps its existing default of 1/4 beat.
- **`step` matters only with `hits`.** It is the time the strokes are spread over, as in `note`.
- **Parameter priority**, lowest first: instrument default, the part's `set(…)`, the phrase's shared value, the event's own value.

## Naming a phrase

`def name = phrase(…)` occupies one grid cell and works like a function definition: it applies to the whole project, and no playhead has to visit it first. The name can then be used in any expression. Named phrases are fixed, so they may contain only constants and other named phrases. Duplicate names are errors, and phrases and functions share one set of names.

A playhead can also build a phrase from its current state. Its expressions are evaluated once, when the cell runs:

```text
p = phrase([0, t % 7], [1/2, 4], beats:1)
```

## Playing a phrase

`play(p)` keeps its present meaning: schedule the events and advance by the phrase's length.

`play(p, beats:n)` is new. It loops the phrase, and cuts it off, to fill exactly `n` beats. This lets an arrangement entry say `play(riff, beats:sectionLength)` in place of `flow(from:world.cell(0,42), direction:\right, beats:32)`.

### The instrument is chosen when the phrase plays

A written phrase stores pitches and parameters, not finished events. The part that plays it supplies the instrument, defaults and scale, so two parts can play one `riff` on different instruments. An event with its own `instrument` keeps it. Combining a written phrase with a captured one fixes the written events to the calling part's instrument at that point.

### A one-lane written phrase uses the part's own voice

This is the most important rule. A `note` sounds on voice `(part)`, but `play` puts captured events on `(part, lane)`. On a persistent instrument such as the 303 those are different synths, so a slide from a note into a phrase would be lost.

- A written phrase with one lane plays on `(part)`, exactly like `note` cells.
- A phrase with several lanes, such as the result of `interleaveY`, uses `(part, lane)`.
- Captured phrases keep their present behaviour, so existing scores do not change.

The "written" mark must survive every transformation.

## Transforming a phrase

`mirror`, `repeat`, `sliceX`, `sliceY`, `interleaveX`, `interleaveY` and `randomise` act on columns of events and need no new rules. `reharmonise`, `follow` and `sustain` need finished pitches, so they first apply the calling part's instrument and scale.

One method is new: `p.transpose(semitones)`. Raw and variant instruments ignore it, as they ignore `transpose(…)` now.

Two more were added after the hand-written section showed the need:

- `p.without(4, 6)` drops the notes on those beats.
- `p.with([6, hits:2, step:1/3], [7, 45])` changes the note on a beat, or adds one if the beat is empty. Added notes take the phrase's shared parameters, so a written phrase remembers them.

A definition can name a variation: `def fill = riff.with([3, 46])`. Only methods with a fixed result are allowed, so a named phrase still never depends on the part that plays it. Editing the original changes its variations. Missing names, loops of names and edits that would break a variation are refused.

## Differences from a row of cells

| Topic | Row of cells | Phrase |
| --- | --- | --- |
| `flowStep`, `mask` | Advance once per note or rest | Advance once for the whole phrase |
| `t`, `rand`, modulation in a parameter | Read at each note | Read once, when the phrase is built |
| `set` or live edits during playback | Affect the next note | Affect the next time the phrase plays, not its next loop |
| `section(density:)` | Extra onsets fill each note's `step` | Extra onsets fill the gap to the next event |
| Simultaneous events from different parts | Ordered by playhead | Order can differ |

Control ramps still reach every note at its onset. The last row matters only to cells that read other parts, such as `last` and `when`.

Rows of cells remain the right choice for music that changes as it plays.

## Limits

- At most 1,024 events per phrase and 1,024 named phrases per score. Functions keep their limit of 128.
- The 8,192-character cell limit stays. The longest converted row needs 2,708 when written compactly with shared parameters.
- The 512-token cell limit rises to 4,096 for phrase cells only. 170 of the 1,691 converted rows exceed 512, and the largest needs 1,484.

## In the editor

- A phrase cell shows its name, event count and length.
- The existing phrase tools (inspect, audition, export) accept a selected phrase cell.
- **Convert row to phrase** turns selected constant `note` and `rest` cells into one definition. It refuses rows containing anything else.

## Files and compatibility

Phrases are ordinary cell text, so the project format is unchanged. Older versions of boustro will reject a score that uses them. Saved snapshots must be able to store an unresolved written phrase held in a variable. boustro Native has its own sequencer and needs the same rules and test scores before it can open these files.

## Evidence

A throwaway prototype replaced runs of constant `note` and `rest` cells with single phrase cells, leaving the surrounding `flow` calls alone, then played each score to the end. It covered 15 full pieces that have such rows.

| Check | Result |
| --- | --- |
| Rows converted | 1,691 |
| Text in those rows | 1,567,112 characters down to 723,790 (54% less) |
| Same events, using the part's own voice | 15 of 15 pieces |
| Same events, using `play`'s present lanes | 0 of 15 pieces |
| Same order for simultaneous events | 7 of 15 pieces |

The prototype compared events, not audio.

The finished core was then checked with real `def` and `play` cells in all 15 pieces, and gave the same results. In a 630-bar piece, playing every event took less time than with cells. The slowest single step was about 70 ms, when many long phrases start together, and up to 150–300 ms when Python's garbage collector ran in the same step.

After step 2, 1,964 of the pieces' arrangement entries were also changed from `flow` to `play(…, beats:…)`. All 15 pieces still gave the same events.

### The hand-written section

The Paris scene of a 630-bar piece (60 beats) was rewritten by hand in a separate copy. A small script only placed the typed cells and compared the scores.

| Check | Result |
| --- | --- |
| Paris cells | 534 down to 74, then 66 using `without` and `with` |
| Text in those cells | 17,548 characters down to 4,403, then 3,180 (82% less) |
| Events in Paris | the same 470 |
| Events in the whole piece | the same 15,374; some simultaneous events are in a different order |

Two rendered passes of the original differ from each other, because the synths use noise. The rewritten Paris differs from the original by the same amount.

What writing it showed:

- **Drum loops and the melody suit phrases directly.** The kick, snare and hat are one short phrase each, looped by the arrangement entry.
- **Figures that change pitch suit a function that builds a phrase**, such as `def parisBass(root) {play(phrase([0,root],[1,root,accent:0.14],beats:2))}`. The bass becomes a row of `parisBass(38)` cells.
- **Loops with a dropped or doubled note are repetitive.** The two wheel parts needed ten definitions that are nearly alike. This led to `without` and `with`, which reduce them to two.

### Step patterns

`steps([38, _, 45, _], step:1/2, amp:[0.1, 0.06])` is a shorter way to write a phrase whose notes share a step. It was added because every note has the same step length in 1,378 of the 2,000 fixed rows in the full pieces, and loudness in most rows takes only a few values.

| Check on all 2,000 rows | Result |
| --- | --- |
| Same notes, times and values after conversion | 2,000 |
| Shorter as `steps` than as `phrase` | 1,297 |
| Text in those 1,297 rows | 781,069 characters as `phrase`, 445,185 as `steps` (43% less) |

Lists follow the notes, not the steps, so a rest never uses up a value.

## Building it

1. **Core:** `phrase(…)`, `def name =`, voice rule, token limit, snapshots. Done when converted copies of all 15 pieces match the originals event for event.
2. **Playing and transforming:** `play(beats:)`, `.transpose`, mixing with captured phrases, arrangement entries. Check that a section change part-way through a phrase cancels its remaining events.
3. **Editor:** cell display, phrase tools, Convert row to phrase.
4. **Proof:** rewrite one section of a 630-bar piece by hand, without Python, and match its events.

## Left out for now

- **Tempo curves on `play`.** Put the phrase in a cell and use `flow(…, curve:)`.
- **Effects and gain inside phrases.** These belong to mix presets.
- **Phrases that contain phrases.** Use `interleaveX` or `repeat`.

## Decisions made

1. **Position-based events** (`[3/2, 43]`) rather than a running list with explicit rests. Inserting or moving a note leaves the others where they are.
2. **`def riff = …`** rather than a command such as `phrase(\riff, …)`. It needs no playhead to run it first.
