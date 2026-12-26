# Learn boustro from the ground up

boustro is a language for writing music on a grid. This guide starts with one note and ends with a whole song. It assumes you have never programmed before and don't read music.

Read it with the app open, and type the examples in as you go. Each chapter uses only what came before it, so you can stop anywhere and still have something that plays.

**Contents**

1. [One note](#1-one-note)
2. [A row of notes](#2-a-row-of-notes)
3. [Time](#3-time)
4. [Shaping a note](#4-shaping-a-note)
5. [Several notes from one cell](#5-several-notes-from-one-cell)
6. [Steering the playhead](#6-steering-the-playhead)
7. [Several parts at once](#7-several-parts-at-once)
8. [Numbers that change](#8-numbers-that-change)
9. [Choices and chance](#9-choices-and-chance)
10. [Phrases: a tune in one cell](#10-phrases-a-tune-in-one-cell)
11. [Your own instructions](#11-your-own-instructions)
12. [Detours](#12-detours)
13. [Cells that change other cells](#13-cells-that-change-other-cells)
14. [Scales and chords](#14-scales-and-chords)
15. [Sounds that move](#15-sounds-that-move)
16. [Parts that listen](#16-parts-that-listen)
17. [Cutting up sound](#17-cutting-up-sound)
18. [Making a song](#18-making-a-song)
19. [When something goes wrong](#19-when-something-goes-wrong)
20. [Quick reference](#20-quick-reference)

---

## 1. One note

Choose **File → New Project**. You get an empty grid, 8 cells wide and 4 cells high. The top left cell holds one instruction:

<!-- test {"beats": 1, "hear": "0@0 0@1/4 0@1/2 0@3/4"} -->
```grid
note(0)
```

Press **Play**. After a bar of clicks, you hear the same note over and over. Press **Stop** when you've had enough.

Two things are at work here:

- A **cell** is one square of the grid. It holds one instruction, or nothing.
- A **playhead** moves from cell to cell and does what each one says. It starts in the top left cell and moves right.

The playhead reads `note(0)`, plays it, and moves on. The other seven cells in the row are empty, so it passes straight through them. When it goes off the right edge, it comes back on the left and reads `note(0)` again.

That's the whole idea of boustro. Everything else in this guide is either a new instruction to put in a cell or a new way to move between cells.

**To change a cell,** click it, type in the cell editor on the right, and press **⌘Return** (or **Ctrl+Return**), or click **Commit**. You can do this while the music plays. The playhead uses the new instruction the next time it arrives.

> **Try it.** Change the 0 to 4 and commit. Then try 7.

## 2. A row of notes

Put a different note in each of the first four cells. In this guide, a `|` marks the line between two cells. Don't type it.

<!-- test {"beats": 1, "hear": "0@0 2@1/4 4@1/2 7@3/4"} -->
```grid
note(0) | note(2) | note(4) | note(7)
```

The number in the brackets says which note to play. The instrument in a new project, called `glass`, counts up a major scale, the one you'd sing as *do re mi*:

| Number | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 |
|---|---|---|---|---|---|---|---|---|
| Note | C | D | E | F | G | A | B | C, one octave up |

Carry on past 7 to go higher. Go below 0, as in `note(-1)`, to go lower.

Other instruments count differently. [Chapter 7](#7-several-parts-at-once) explains how.

> **Try it.** Swap two of the notes. Then add four more to fill the row.

## 3. Time

boustro measures time in **beats**, the steady pulse you would tap your foot to. A new project has 120 beats a minute, or two each second. **Score → Set Tempo…** changes that.

After a note, the playhead waits before it moves on. That wait is the **step**. In a new project it's a quarter of a beat, which is why the notes so far have come quickly. To choose your own, add `step`:

<!-- test {"beats": 4, "hear": "0@0 2@1 4@2 7@3"} -->
```grid
note(0, step: 1) | note(2, step: 1) | note(4, step: 1) | note(7, step: 1)
```

Now there is one note on each beat. Steps can differ, and that gives you rhythm:

<!-- test {"beats": 3, "hear": "0@0 2@1 4@3/2 7@2"} -->
```grid
note(0, step: 1) | note(2, step: 1/2) | note(4, step: 1/2) | note(7, step: 1)
```

You can write part of a beat as a fraction or a decimal. `1/2` and `0.5` mean the same. Use fractions for thirds, because `1/3` is exact and `0.33` is not.

### Silence

`rest` waits without playing:

<!-- test {"beats": 4, "hear": "0@0 4@2 2@3"} -->
```grid
note(0, step: 1) | rest(1) | note(4, step: 1) | note(2, step: 1)
```

`wait` does the same as `rest`. Use whichever word reads better.

An empty cell is **not** a rest. It takes no time at all. This is the rule people forget most often: only cells that say so take up time.

### How long a note sounds

`step` is how long until the next cell. `hold` is how long the note itself sounds. They are separate, so notes can be short with gaps between them, or long enough to overlap:

<!-- test {"beats": 4, "hear": "0@0 2@1 4@2 7@3", "holds": "1/8 1/8 3 3"} -->
```grid
note(0, step: 1, hold: 1/8) | note(2, step: 1, hold: 1/8) | note(4, step: 1, hold: 3) | note(7, step: 1, hold: 3)
```

The first two notes are short and dry. The last two ring over each other.

### Setting it once

Writing `step: 1` in every cell gets tiring. `set` changes what the playhead uses when a cell doesn't say:

<!-- test {"beats": 2, "hear": "0@0 2@1/2 4@1 7@3/2", "holds": "1/4 1/4 1/4 1/4"} -->
```grid
set(step: 1/2, hold: 1/4) | note(0) | note(2) | note(4) | note(7)
```

`set` takes no time and makes no sound. A cell that gives its own step still wins.

> **Try it.** Make a rhythm from a long note, two short ones and a rest.

## 4. Shaping a note

The extra words inside the brackets, such as `step: 1`, are **settings**. Each one is a name, a colon and a value, with commas between them. After the note number, you can write them in any order.

<!-- test {"setup": []} -->
```cells
note(4, amp: 0.2)
note(4, amp: 0.2, cutoff: 3000)
note(4, cutoff: 3000, pan: -0.8, hold: 1, step: 1)
```

These three lines are three separate cells to try, one at a time. From here on, a list like this always means one instruction per cell.

- `amp` is loudness, from 0 (silent) to 1 (very loud). Most sounds sit well between 0.05 and 0.3.
- `cutoff` is brightness. Low values sound dull, high ones sharp.
- `pan` is position, from -1 (left) to 1 (right).
- `attack` and `release` are how slowly a note fades in and out, in seconds.

`step` and `hold` work on every instrument, and so does `amp` on the ones that come with boustro. The rest belong to the instrument, and a kick drum has different ones from a bass. To see what a part offers, choose its playhead on the right of the Grid and open the list of controls there.

`set` works for these too:

<!-- test {"beats": 1, "hear": "0@0 4@1/2", "param": ["cutoff", "2000 2000"]} -->
```grid
set(step: 1/2, cutoff: 2000, release: 0.6) | note(0) | note(4)
```

> **Try it.** Give each note in a row a different `amp`. A loud, soft, medium, soft pattern already sounds like a groove.

## 5. Several notes from one cell

Put numbers in square brackets to play them together. That's a **chord**:

<!-- test {"beats": 4, "hear": "0@0 2@0 4@0 3@2 5@2 7@2"} -->
```grid
note([0, 2, 4], step: 2, hold: 2) | note([3, 5, 7], step: 2, hold: 2)
```

Square brackets with commas always mean a **list** in boustro. You'll see them often.

To play one note several times in quick succession, use `hits`. The strokes share the step equally:

<!-- test {"beats": 2, "hear": "0@0 4@1 4@5/4 4@3/2 4@7/4"} -->
```grid
note(0, step: 1) | note(4, step: 1, hits: 4, hold: 1/8)
```

With `hits`, a setting can be a list, with one value for each stroke. This roll fades away:

<!-- test {"beats": 1, "hear": "4@0 4@1/4 4@1/2 4@3/4", "param": ["amp", "0.2 0.12 0.08 0.04"]} -->
```grid
note(4, step: 1, hits: 4, hold: 1/8, amp: [0.2, 0.12, 0.08, 0.04])
```

> **Try it.** Change `hits: 4` to 3, then 5. The roll changes, but the next cell still arrives on time.

## 6. Steering the playhead

So far the playhead has only moved right. Four arrows turn it:

| Type | The playhead goes |
|---|---|
| `>` | right |
| `<` | left |
| `^` | up |
| `v` | down (the letter v) |

An arrow takes no time. This loop goes round in a square:

<!-- test {"beats": 3, "hear": "0@0 2@1/2 4@1 7@3/2 0@2 2@5/2"} -->
```grid
> | note(0, step: 1/2) | note(2, step: 1/2) | v
^ | note(7, step: 1/2) | note(4, step: 1/2) | <
```

Follow it with your finger. Along the top going right, down at the `v`, back along the bottom going **left**, and up at the `^`. Because the bottom row is read from right to left, the 4 comes before the 7.

Reading one way and then the other is called *boustrophedon*, and it's where boustro gets its name.

Loops let a pattern be any length, and they let you put cells before the loop that run only once:

<!-- test {"beats": 4, "hear": "0@0 2@1 4@2 0@3"} -->
```grid
set(step: 1) | v |         |         |
             | > | note(0) | note(2) | v
             | ^ |         | note(4) | <
```

The playhead reads `set`, drops into the loop and never comes back to the top row. We'll call this a **lead-in**. It's the place to get things ready.

A loop has to contain something that takes time. If it doesn't, the playhead would circle forever in an instant, so boustro stops it and tells you.

`stop()` ends a playhead's journey:

<!-- test {"beats": 6, "hear": "0@0 4@1"} -->
```grid
note(0, step: 1) | note(4, step: 1) | stop()
```

## 7. Several parts at once

One playhead plays one part. For a second part, add a second playhead with its own instrument.

Choose **Score → Add Part…**. In the window that opens, find **kick309** and click **Add part**. boustro puts the drum on the next free row, with its own playhead and a short pattern to start from. Without closing the window, do the same for **snare309** and **hat**. Close it, then write a tune in the first row:

<!-- test {"beats": 4, "heads": [[0, 0, "glass"], [0, 1, "kick309"], [0, 2, "snare309"], [0, 3, "hat"]], "hearhead": {"0": "0@0 2@1 4@2 2@3", "1": "1@0 1@1 1@2 1@3", "2": "50@1 50@3", "3": "8000@1/2 8000@3/2 8000@5/2 8000@7/2"}} -->
```grid
note(0, step: 1) | note(2, step: 1)  | note(4, step: 1) | note(2, step: 1)
note(1, step: 1) |                   |                  |
rest(1)          | note(50, step: 1) |                  |
rest(1/2)        | note(8000, step: 1/2) |              |
```

Every playhead keeps its own time, so rows don't have to be the same length. Here the hat's row lasts one beat and goes round four times while the tune goes round once. If you make one row three beats long and another four, they drift apart and meet again every twelve beats.

If you add a part you don't want, **Edit → Undo Grid Edit** takes away its row, its playhead and its instrument together.

> **Try it.** The patterns are ordinary cells. Change the kick to `note(1, step: 3/2)` and hear it pull against the snare.

You can also add a playhead by hand, for example to put two on the same row. Click the cell where it should start and choose **Score → Playheads → Add Playhead…**.

### What the number means

The number in `note` depends on the instrument:

| Instrument | The number is | Examples |
|---|---|---|
| `glass` in a new project | a step of the major scale | `note(0)`, `note(4)` |
| `accent303`, `slide303`, `hotrod309`, `snare309` | a key on a piano, where 60 is middle C and each 1 is a semitone, the smallest step on a piano | `note(36)`, `note(50)` |
| `kick309` | the drum's tone | `note(1)`, `note(1.5)` |
| `hat` | brightness | `note(7000)`, `note(10000)` |
| `clap309` | position, left to right | `note(0)` |

In **Instruments → Browse and Audition…** you can listen to any instrument and try its numbers.

### Sliding notes

Most instruments start a fresh sound for each note. The two 303 basses don't. They play one continuous voice that moves from note to note, so they can slide:

<!-- test {"instrument": "accent303", "beats": 2, "hear": "36@0 36@1/2 48@1 43@3/2", "param": ["hit", "1 1 0 1"]} -->
```grid
note(36, step: 1/2) | note(36, step: 1/2, accent: 1) | note(48, step: 1/2, hit: 0, slide: 0.15) | note(43, step: 1/2)
```

`accent` makes a note bite. `slide` is how long it takes to glide to the note, in seconds. `hit: 0` moves to the new pitch without striking again.

> **Try it.** Put a 303 line under your drums. Change one note at a time while it plays.

## 8. Numbers that change

Anywhere you can write a number, you can write a sum:

<!-- test {"setup": []} -->
```cells
note(2 + 5)
note((1 + 2) * 2)
note(4, step: 1/2 + 1/4)
```

`*` means times and `/` means divided by. Multiplying and dividing come first, as in school, and brackets change the order.

This becomes useful with numbers that change by themselves. `t` counts quarter-beats from the start: 0, 1, 2, 3 and so on.

<!-- test {"beats": 2, "hear": "0@0 1@1/4 2@1/2 3@3/4 4@1 5@5/4 6@3/2 7@7/4"} -->
```grid
note(t)
```

It climbs, and soon it's too high to hear. `%` keeps it in bounds. `t % 4` means "count to 4, then start again". It gives 0, 1, 2, 3, 0, 1, 2, 3:

<!-- test {"beats": 2, "hear": "0@0 1@1/4 2@1/2 3@3/4 0@1 1@5/4 2@3/2 3@7/4"} -->
```grid
note(t % 4)
```

One cell now plays a four-note tune. Multiply first and the tune gets more interesting:

<!-- test {"beats": 2, "hear": "0@0 3@1/4 6@1/2 1@3/4 4@1 7@5/4 2@3/2 5@7/4"} -->
```grid
note(t * 3 % 8)
```

`beat` is the time in beats, such as 0, 0.25 and 0.5. `%` needs whole numbers, so use `t` with it.

### Picking from a list

Put a number in square brackets after a list to pick one item. Counting starts at 0, so `[0]` is the first:

<!-- test {"beats": 2, "hear": "0@0 4@1/4 7@1/2 4@3/4 0@1 4@5/4 7@3/2 4@7/4"} -->
```grid
note([0, 4, 7, 4][t % 4])
```

This works for any setting. Here five pitches go round against three loudnesses, so the pattern takes fifteen notes to repeat:

<!-- test {"beats": 1, "hear": "0@0 2@1/4 4@1/2 7@3/4", "param": ["amp", "0.2 0.08 0.12 0.2"]} -->
```grid
note([0, 2, 4, 7, 9][t % 5], amp: [0.2, 0.08, 0.12][t % 3])
```

### Names

You can give a number a name and use it later. This is called a **variable**:

<!-- test {"beats": 3, "hear": "3@0 5@1 7@2"} -->
```grid
root = 3 | note(root, step: 1) | note(root + 2, step: 1) | note(root + 4, step: 1)
```

Change the 3 and the whole tune moves. Names can use letters, digits and `_`, but can't start with a digit.

A variable can also count. Set it up in a lead-in, or it will go back to the start on every lap:

<!-- test {"beats": 4, "hear": "0@0 1@1 2@2 3@3"} -->
```grid
n = 0 | v |                  |           |
      | > | note(n, step: 1) | n = n + 1 | v
      | ^ |                  |           | <
```

Each playhead has its own variables. One part can't see another's.

> **Try it.** Take `note(t * 3 % 8)` and change the 3 to 5, then the 8 to 7.

## 9. Choices and chance

### Two ways to go

`branch` asks a question and turns the playhead one way for yes and another for no:

<!-- test {"beats": 9, "hear": "0@0 2@1 0@2 2@3 0@4 2@5 0@6 2@7 7@8"} -->
```grid
note(0, step: 1) | note(2, step: 1) | branch(t % 32 == 0, \down, \right)
                 | <                | note(7, step: 1)
                 | v                |
                 | >                | stop()
```

Read it as: if `t % 32` is 0, go down, otherwise go right. Two laps take 16 ticks, so on the fourth lap `t` reaches 32 and the playhead leaves.

Questions you can ask:

| Write | Means |
|---|---|
| `a == b` | is equal to (two equals signs) |
| `a != b` | is not equal to |
| `a < b`, `a > b` | is less than, is more than |
| `a <= b`, `a >= b` | is at most, is at least |
| `a && b` | both are true |
| `a \|\| b` | at least one is true |

A single `=` gives something a name. A double `==` asks a question.

Words that start with a backslash, such as `\down`, are **labels**. They're fixed names boustro knows, or names you've made up for something.

### One thing or another

`if` asks a question and runs one instruction for yes and another for no:

<!-- test {"beats": 4, "hear": "7@0 0@1 7@2 0@3"} -->
```grid
if(t % 8 == 0, { note(7, step: 1) }, { note(0, step: 1) })
```

Each instruction goes in curly brackets `{ }`. Leave out the second one and a "no" does nothing and takes no time:

<!-- test {"beats": 4, "hear": "7@0 0@1 0@2 0@3"} -->
```grid
if(t % 16 == 0, { note(7, step: 1) }) | note(0, step: 1)
```

Any instruction can go inside, including another `if`. With chance, `if(rand(4) == 0, { note(7) }, { note(0) })` plays the high note about one time in four.

### On and off

`mask` plays or skips a note according to a pattern of 1s and 0s:

<!-- test {"beats": 2, "hear": "0@0 0@1/2 0@3/4 0@1 0@3/2 0@7/4"} -->
```grid
mask([1, 0, 1, 1], { note(0) })
```

The skipped notes still take their time, so the beat holds steady.

### Chance

<!-- test {"setup": []} -->
```cells
note(rand(8))
note(choose([0, 2, 4, 7]))
note(choose([0, 2, 4, 7], weights: [5, 1, 1, 2]))
note(walk(min: 0, max: 7, step: 1))
```

- `rand(8)` gives a whole number from 0 to 7.
- `choose` picks from a list. `weights` makes some picks more likely.
- `walk` wanders, moving one step up or down each time.

Chance in boustro is repeatable. Press **Stop** and **Play**, and you hear the same "random" notes again, so a happy accident isn't lost.

> **Try it.** Replace the number in one cell of your tune with `choose([2, 4])`. A little chance goes a long way.

## 10. Phrases: a tune in one cell

A tune can take up a lot of cells. A **phrase** puts it in one, gives it a name, and lets you play it wherever you like.

If the notes are evenly spaced, use `steps`:

<!-- test {"beats": 4, "hear": "0@0 2@1 4@3/2 7@5/2 4@3 2@7/2"} -->
```grid
play(tune)
def tune = steps([0, _, 2, 4, _, 7, 4, 2], step: 1/2)
```

The first row plays the phrase and the second defines it.

- `def tune =` gives the phrase its name.
- Each number is a note, and `_` is a rest.
- `step` is the length of every step. Eight steps of half a beat make four beats.

A `def` cell can go anywhere on the grid. No playhead needs to visit it.

Lists work inside `steps` too. A list of pitches makes a chord. A list for a setting gives each note the next value, and starts again when it runs out:

<!-- test {"setup": []} -->
```cells
def tune = steps([0, _, 2, [4, 7]], step: 1/2, amp: [0.2, 0.1])
def tune = steps([0, 2, 4, 7], step: 1/2, hits: [_, _, _, 3])
```

If the notes aren't evenly spaced, use `phrase`. Each note gives its beat first and then its number:

<!-- test {"beats": 4, "hear": "0@0 4@3/2 5@7/4 2@2"} -->
```grid
play(answer)
def answer = phrase([0, 0], [3/2, 4], [7/4, 5], [2, 2, hold: 1], beats: 4)
```

`beats` is the length of the whole phrase, including any silence at the end.

### Playing and varying

<!-- test {"setup": ["def tune = steps([0, _, 2, 4, _, 7, 4, 2], step: 1/2)"]} -->
```cells
play(tune)
play(tune, beats: 16)
play(tune.transpose(12))
play(tune.without(3/2))
play(tune.with([3, 9]))
play(tune.with([0, hits: 3]))
play(tune.mirror(axis: \x))
```

In order, these cells:

1. play the tune once
2. repeat it to fill 16 beats
3. play it 12 semitones higher, which is one octave
4. leave out the note on beat 3/2
5. change the note on beat 3 to a 9
6. keep the first note, but strike it three times
7. play it backwards

Backwards means the last step comes first, so the notes stay on the beat:

<!-- test {"beats": 2, "hear": "7@0 4@1/2 2@1 0@3/2"} -->
```grid
play(rise.mirror(axis: \x))
def rise = steps([0, 2, 4, 7], step: 1/2)
```

A tune written with `phrase` has no single step, so `mirror` turns it round a quarter-beat at a time. If its notes are further apart, add the distance to the phrase, such as `column: 1/2`.

A variation can have its own name. Change `tune` and the variation changes with it:

<!-- test {"beats": 8, "hear": "0@0 2@1 4@3/2 7@5/2 4@3 2@7/2 0@4 2@5 4@11/2 7@13/2 9@7 11@15/2"} -->
```grid
play(tune) | play(ending)
def tune = steps([0, _, 2, 4, _, 7, 4, 2], step: 1/2)
def ending = tune.with([3, 9], [7/2, 11])
```

Already written a tune across a row? Select it and choose **Phrase → Convert Row to Phrase…**.

> **Try it.** Write a bar of drums as `steps`, then make a second version with a roll at the end.

## 11. Your own instructions

If you keep typing nearly the same thing, make it an instruction of your own:

<!-- test {"beats": 3, "hear": "0@0 4@1 7@2", "param": ["amp", "0.08 0.08 0.2"]} -->
```grid
ping(0, 0.08) | ping(4, 0.08) | ping(7, 0.2)
def ping(n, loud) { note(n, step: 1, hold: 1/8, amp: loud, cutoff: 3000) }
```

`n` and `loud` are blanks. Each time you use `ping`, your values fill them in order. Change the definition once and every `ping` changes.

The two kinds of `def` do different jobs. `def tune = …` names a phrase, which you `play`. `def ping(…) { … }` names an instruction, which you use by itself. The curly brackets hold exactly one instruction.

## 12. Detours

`flow` sends the playhead somewhere else for a set time and then brings it back. First, give the place a name by writing the name and a colon in front of its instruction:

<!-- test {"beats": 6, "hear": "0@0 4@1 5@3/2 4@2 5@5/2 0@3 4@4 5@9/2 4@5 5@11/2"} -->
```grid
note(0, step: 1)         | flow(fill, 2)
                         |
fill: note(4, step: 1/2) | note(5, step: 1/2)
```

`fill:` names the cell. It doesn't change the note or take any time. `flow(fill, 2)` says: go to `fill`, head right, and come back after 2 beats.

The return is always on time, even in the middle of a long note. That makes detours good for fills. Keep a few on spare rows and visit them when you want them.

You choose the name. Use letters, digits and underscores, start with a letter, and use each name once in a score. If you move the row somewhere else, the name goes with it and the detour still finds it.

The name appears in the cell on the Grid. Select a `flow` cell to see a dashed line to the place it visits. **Score → Places → Rename Place…** changes a name everywhere at once.

Leave out the length and the detour plays the passage once. It comes back at the first empty cell, or when it has gone all the way round a full row:

<!-- test {"beats": 6, "hear": "0@0 4@1 5@3/2 0@2 4@3 5@7/2 0@4 4@5 5@11/2"} -->
```grid
note(0, step: 1)         | flow(fill)
                         |
fill: note(4, step: 1/2) | note(5, step: 1/2)
```

Now the fill can grow or shrink and the detour still fits it. A gap in the row ends the passage, so give a length when you want to play across one.

`jump` goes to a place and stays there. Nothing brings the playhead back:

<!-- test {"beats": 4, "hear": "0@0 4@1 5@3/2 4@2 5@5/2 4@3 5@7/2"} -->
```grid
note(0, step: 1)         | jump(fill)
                         |
fill: note(4, step: 1/2) | note(5, step: 1/2)
```

The playhead keeps its direction, or takes a new one with `jump(fill, \down)`. A jump takes no time, so the place it goes to needs a note, rest or wait before any jump back.

A detour can also head another way, or change pitch or speed:

<!-- test {"setup": [], "extra": {"0,2": "fill: note(4, step: 1/2)"}} -->
```cells
flow(fill, \down, 4)
flow(fill, 4, transpose: 7)
flow(fill, 4, curve: \accelerate)
flow(fill, 4, curve: \decelerate)
```

`transpose` also works on a single instruction, as in `transpose(12, { note(0) })`. It counts in semitones.

## 13. Cells that change other cells

This is boustro's strangest and most rewarding idea. The grid isn't only read. Cells can rewrite it as the music plays, and a name says which cell to change:

<!-- test {"beats": 4, "hear": "0@0 4@1/2 4@1 4@3/2 1@2 4@5/2 5@3 4@7/2"} -->
```grid
> | first: note(0, step: 1/2)   | note(4, step: 1/2) | v
^ | first.set(\degree, t % 7) |                    | <
```

The bottom row takes no time. As the playhead passes through on its way back, it writes a new number into the note called `first`, so that note is different on every lap. Watch the cell while it plays.

`set` after a name changes one part of that cell. `\degree` is the note number, and other settings go by their own names:

<!-- test {"setup": [], "extra": {"1,1": "first: note(0, step: 1)"}} -->
```cells
first.set(\degree, rand(8))
first.set(\amp, 0.05)
first.replace({ note(7, step: 1/2) })
first.transpose(12)
```

`replace` swaps the whole instruction for a new one. The cell keeps its name, so you can change it again.

Your saved score is safe. Changes made by cells last until you press **Stop** and **Play**, or choose **Playback → Restore Authored Grid**.

### Addresses

You can also point at a cell by its position. `world.cell(0, 2)` is column 0, row 2. **Columns and rows are counted from 0**, and the column comes first. An address works anywhere a name does:

<!-- test {"setup": [], "extra": {"0,2": "note(4, step: 1/2)"}} -->
```cells
flow(world.cell(0, 2), 4)
world.cell(0, 2).set(\degree, rand(8))
```

An address always means the same spot, whatever is there. Use one when you want to calculate which cell to visit, as in `world.cell(0, rand(4))`. For everything else, a name is easier to read and survives moving the music.

## 14. Scales and chords

On `glass` you already play in C major. `scale` chooses another scale, and lets an instrument that uses piano keys count in steps of the scale too:

<!-- test {"beats": 4, "hz": "293.66 349.23 440 523.25"} -->
```grid
scale(\dorian, root: D4) | note(0, step: 1) | note(2, step: 1) | note(4, step: 1) | note(6, step: 1)
```

`root` is the note to build on. Write it as a letter and an octave, such as `C4`, with `s` for sharp and `b` for flat, as in `Fs3` and `Bb3`.

Scales include `\major`, `\minor`, `\dorian`, `\phrygian`, `\lydian`, `\mixolydian`, `\harmonicMinor`, `\majorPentatonic`, `\minorPentatonic`, `\wholeTone` and `\chromatic`.

> **Try it.** Use `\minorPentatonic` with `note(rand(8))`. It's hard to play a wrong note.

Once there's a scale, `chord` builds chords that fit it:

<!-- test {"setup": ["scale(\\major, root: C4)"]} -->
```cells
chord(0, step: 2, hold: 2)
chord(3, voices: 4, step: 2, hold: 2)
chord(4, inversion: 1, step: 2, hold: 2)
chord(4, voiceLead: true, step: 2, hold: 2)
chord(\Imaj7, step: 2, hold: 2)
```

- The number is the step of the scale to build on.
- `voices` is how many notes to stack.
- `inversion: 1` moves the lowest note up an octave.
- `voiceLead: true` arranges the chord to sit close to the one before, which makes changes smooth.
- `\Imaj7` is a chord name in Roman numerals, for people who think in those.

To keep several parts in the same key, let one part set a shared harmony and the others follow it:

<!-- test {"beats": 2, "heads": [[0, 0, "glass"], [0, 1, "accent303"]], "hearhead": {"1": "50@0 57@1"}} -->
```grid
harmony(\song, D3, \dorian) | followHarmony(\song) | chord(0, step: 2, hold: 2)
followHarmony(\song)        | note(0, step: 1)     | note(4, step: 1)
```

When the first part changes `\song`, every part that follows it changes too. `\song` is a name you make up.

## 15. Sounds that move

A `set` jumps to a new value. A `ramp` travels there:

<!-- test {"beats": 8, "count": 32} -->
```grid
set(cutoff: 300) | ramp(\cutoff, to: 4000, beats: 8) | play(run, beats: 8)
def run = steps([0, 2, 4, 7], step: 1/4, hold: 1/8)
```

The tune gets brighter over eight beats. Ramps work on the settings of instruments that can hold a note, such as `glass` and the 303s.

For a sound that keeps moving back and forth, name a wave and attach it to a setting:

<!-- test {"beats": 8, "hear": "0@0 2@0 4@0"} -->
```grid
mod(\glow, sine(8)) | modulate(\cutoff, \glow, 300, 3000) | note([0, 2, 4], step: 8, hold: 8)
```

`sine(8)` is a smooth wave that takes 8 beats to go up and come down. `modulate` uses it to move `cutoff` between 300 and 3000. `unmod(\cutoff)` lets go.

### Volume of a whole part

`gain` turns a part up or down without touching its notes. It counts in decibels: 0 leaves it alone, -6 is clearly quieter, and -30 is very faint:

<!-- test {"setup": []} -->
```cells
gain(-6)
gain(-30, beats: 8)
```

The second one fades the part out over eight beats.

### Echo and reverb

Effects are shared by all parts. Choose **Effects → Add Tempo Delay…** and accept the name `dub`. Then send a part to it:

<!-- test {"setup": []} -->
```cells
send(\dub, 0.4)
send(\dub, 0)
fx(\dub, time: 3/4, decay: 3)
```

`send` says how much of the part goes to the effect, from 0 to 1. `fx` changes the effect itself. Here the echoes come three quarters of a beat apart and take 3 seconds to die away.

> **Try it.** Send only the last note of a phrase to the echo: `send` before it, and `send(\dub, 0)` after.

## 16. Parts that listen

Parts can react to each other. This second playhead plays a harmony note whenever playhead 0 plays:

<!-- test {"beats": 4, "heads": [[0, 0, "glass"], [0, 1, "glass"]], "hearhead": {"0": "0@0 4@1 2@2 5@3", "1": "2@0 6@1 4@2 7@3"}} -->
```grid
note(0, step: 1) | note(4, step: 1) | note(2, step: 1) | note(5, step: 1)
when(0, \onset, { note(triggerDegree + 2) }) | wait(8)
```

`when(0, \onset, …)` means "when playhead 0 starts a note". `triggerDegree` is the number of that note, and `triggerAmp` is its loudness. The `wait` keeps the listener there, because a part has to spend time somewhere.

<!-- test {"heads": [[0, 0, "glass"], [0, 1, "glass"]], "headrow": 1, "setup": [], "extra": {"0,0": "note(4, step: 1)"}} -->
```cells
playWhenSilent(0, { note(9, amp: 0.05) })
follow(0, transpose: 12)
follow(\off)
```

- `playWhenSilent` fills the gaps the other part leaves.
- `follow` doubles the other part. Here it plays an octave higher.
- `follow(\off)` stops following.

A part can also borrow notes that have already been played, and change them:

<!-- test {"beats": 8, "heads": [[0, 0, "glass", "lead"], [0, 1, "glass"]], "sequences": {"lead": [0, 0, 8, 1]}, "hearhead": {"0": "0@0 2@1 4@2 7@3 0@4 2@5 4@6 7@7", "1": "7@4 4@5 2@6 0@7"}} -->
```grid
note(0, step: 1) | note(2, step: 1) | note(4, step: 1) | note(7, step: 1)
wait(4) | heard = capture(lead, start: beat - 4, end: beat, column: 1) | play(heard.mirror(axis: \x)) | stop()
```

After waiting four beats, the second part takes the four beats just played and plays them backwards. `column: 1` turns the tune round a whole beat at a time. `lead` is the name of a **sequence**, a labelled block of the grid. To make this one, select the first row and choose **Score → Sequences → Create Sequence from Selection…**, name it `lead`, and assign playhead 0 to it with **Score → Playheads → Assign to Sequence…**.

## 17. Cutting up sound

`capture` borrows notes. `recordAudio` records the actual sound of everything that's playing, so you can treat it like tape:

<!-- test {"beats": 10, "heads": [[0, 0, "glass"], [0, 1, "glass"]], "hearhead": {"0": "0@0 4@1 2@2 7@3 0@4 4@5 2@6 7@7 0@8 4@9"}} -->
```grid
note(0, step: 1) | note(4, step: 1) | note(2, step: 1) | note(7, step: 1)
recordAudio(\tape, 4) | wait(4) | replayAudio(\tape, speed: -1) | chop(\tape, 8, [0, 1, 6, 7, 0, 0, 3, 2], 1/4)
```

Recording takes no time of its own, so the `wait` gives it time to finish. You can't play a recording until it's complete.

<!-- test {"setup": ["recordAudio(\\tape, 4)", "wait(4)"]} -->
```cells
replayAudio(\tape)
replayAudio(\tape, speed: 1/2)
replayAudio(\tape, speed: -1)
replayAudio(\tape, slice: 3, slices: 16, hits: 6, step: 1)
chop(\tape, 8, [0, 1, 1, 3, 6, 5, 4, 7], 1/4)
```

In order: as recorded, at half speed and an octave lower, backwards, a roll on one small slice, and cut into eight pieces played in a new order. The last number in `chop` is how long each piece lasts.

Recordings live only while the music plays. Start from the beginning so that the recording is made again.

To hear how far this can go, open **File → Examples → Full pieces → Vinegar Engine**.

## 18. Making a song

A grid loops until you stop it. A **song** says which parts play, and for how long.

The quick way is **Score → Make Song from Grid…**. It turns your loop into an intro, main section, break, second main section and outro, and chooses which parts play in each. Set a length to 0 to leave that section out. Then change anything you like in the **Arrangement** tab.

To build one yourself:

1. Open the **Arrangement** tab. Each row is a part and each column is a section.
2. Click **Add Section…**, give it a name such as `Intro`, and set its length.
3. Select a section, click a part's cell, and tick or clear **Play this part**.
4. Press **Play**. The song runs from left to right and stops at the end.

You can make a whole song this way without writing any more code.

### Giving a part instructions for a section

The code panel under the timeline can hold instructions for the selected part. They run once, when the section starts. Write one on each line, or put semicolons between them, and click **Apply**. These are five separate examples:

<!-- test {"extra": {"0,1": "def tune = steps([0, 2, 4, 7], step: 1/2)", "0,2": "fill: note(4, step: 1/2)"}} -->
```entry
set(cutoff: 2500)
gain(-12); gain(0, beats: 8)
play(tune, beats: sectionLength)
set(cutoff: 400); ramp(\cutoff, to: 3000, beats: sectionLength); play(tune, beats: sectionLength)
flow(fill, sectionLength)
```

`sectionLength` is the length of the section in beats, so these keep fitting if you change it later. In the grid, `sectionProgress` runs from 0 to 1 across the section, and `sectionBeat` counts its beats.

A good way to work is to keep phrases and named rows out of the way, and let each section `play` or visit the ones it needs. The order inside a cell matters: put `set` before `play`, because the phrase reads its settings as it starts.

### Save and share it

- **File → Save As…** makes a `.boustro` folder with the score and its sounds.
- **File → Export Stereo WAV…** makes an audio file you can play anywhere.

## 19. When something goes wrong

If a cell can't be understood, boustro refuses it and says why. If a problem only shows up during playback, that part stops at the cell while the others carry on. Fix the cell and press **Play**.

The message says what to fix. Here are some you may meet:

<!-- test {} -->
```errors
note(0              note( is missing its closing )
note(0, step 1)     Write a colon after step, as in step: 1
nte(0)              There's no instruction called nte. Did you mean note?
note(0) note(1)     A grid cell holds one instruction. Put the next one in its own cell
turn(down)          Write \down, with a backslash
note(root)          Nothing is called root yet
note(0, amp: 3)     amp must be between 0 and 1
note([0, 2][5])     There's no item 5. This list has 2, counted from 0
t = 3               t is a reserved variable that boustro sets itself
>                   The playhead went round without reaching a note, rest or wait
```

The left side is what you typed, and the right side is the message. For the last one, add a note or a rest to the loop, or check your arrows.

If a name you did set is "not called" anything yet, check which part set it. Each playhead has its own variables.

**No sound, and no message?** Check that the playhead reaches the notes, that `amp` isn't tiny, and that the note number suits the instrument. `note(4)` is a fine note on `glass`, but far too low to hear on a 303.

**It's out of time?** Look for an empty cell where you meant a rest, or add up the steps in the row.

## 20. Quick reference

**Playing**

| Write | It does |
|---|---|
| `note(0)` | plays a note, then moves on after the step |
| `note([0, 2, 4])` | plays a chord |
| `note(0, step: 1, hold: 1/2, amp: 0.1)` | plays a note with settings |
| `note(0, hits: 3)` | plays three even strokes |
| `rest(1)`, `wait(1)` | waits |
| `set(step: 1/2)` | changes this part's usual settings |
| `use(\kick309)` | changes this part's instrument |

**Moving**

| Write | It does |
|---|---|
| `>` `<` `^` `v` | turns |
| `branch(question, \down, \right)` | turns one way for yes, another for no |
| `if(question, { note(7) }, { note(0) })` | runs one instruction for yes, another for no |
| `fill: note(0)` | names a place |
| `flow(fill, 4)` | visits it for 4 beats and comes back |
| `flow(fill, \down, 4)` | the same, heading down |
| `fill.set(\degree, 7)` | changes the instruction there |
| `world.cell(0, 2)` | the cell in column 0, row 2 |
| `stop()` | ends the part |

**Numbers**

| Write | It gives |
|---|---|
| `t`, `beat` | the time in quarter-beats, or in beats |
| `t % 8` | 0 to 7, over and over |
| `[0, 4, 7][t % 3]` | one item from a list |
| `rand(8)`, `choose([0, 4])`, `walk(min: 0, max: 7)` | something by chance |
| `name = 5` | a name for a value |

**Phrases and definitions**

| Write | It does |
|---|---|
| `def a = steps([0, _, 4], step: 1/2)` | names an evenly spaced phrase |
| `def a = phrase([0, 0], [3/2, 4], beats: 2)` | names a phrase, giving each note's beat |
| `play(a)`, `play(a, beats: 8)` | plays it once, or fills a time |
| `a.with([1, 7])`, `a.without(1)`, `a.transpose(12)` | varies it |
| `def ping(n) { note(n, step: 1) }` | makes your own instruction |

**Punctuation**

| Sign | Use |
|---|---|
| `( )` | what an instruction needs, or the order of a sum |
| `[ ]` | a list, or picking from one |
| `{ }` | an instruction handed to another |
| `:` | a setting, as in `amp: 0.1`, or a place name, as in `fill: note(0)` |
| `=` and `==` | give a name, and ask if two things are equal |
| `\` | a label, as in `\down` |
| `_` | a rest in `steps` |

### Where to go next

- **File → New from Starter** opens a small beat, acid line, chord progression or ambient loop to build on.
- **File → Examples → Start here** has five small scores to take apart. The other groups cover one topic each.
- **Routing and flows → Trapdoor** builds a whole piece from names, detours, `jump` and `if`, with no arrangement.
- **Use template…** in the cell editor writes many of these instructions for you to edit.
- [LANGUAGE.md](LANGUAGE.md) is the full technical reference, with every option and limit.
