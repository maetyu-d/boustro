# boustro — Implementation specification

This is the technical reference. To learn the language, start with [the guide](GUIDE.md).

Version 0.1 | Codex implementation brief | 10 December 2026

## 0. Instructions to Codex

Implement boustro as a small, standalone, spatial musical programming language and live editor. It combines the economy of Bytebeat with the multidirectional execution and self-modifying playfield of Befunge. It generates musical events; synthesis belongs entirely to SuperCollider's `scsynth` server, using compiled SynthDefs. The graphical editor is a view of the actual executable program, not a separate sequencer that approximates it.

**Authority:** MUST requirements below consolidate the design decisions agreed with the user. DEFAULT denotes a proposed implementation detail that can be changed if the repository or testing justifies it. Do not replace the agreed semantics with the original single-character/postfix-stack prototype. Do not add general-purpose scripting, a DAW timeline as the primary workspace, an embedded synthesiser, or an implicit time cost for travelling across the grid.

Inspect the existing repository before modifying it. Preserve its build system and usable components. For a greenfield implementation, DEFAULT: C++20, CMake, a portable desktop GUI (JUCE if already available, otherwise choose an appropriate lightweight toolkit), and a testable headless core. Keep dependencies small; document any new dependencies and platform-specific assumptions. Target macOS and Windows where practical. These are engineering suggestions, not previously agreed language requirements.

Implement incrementally in the order in section 12. Add automated tests alongside each subsystem. Run the available build and tests; report what actually ran and what remains unverified. Never claim that audio integration works based only on a mock event sink. This document defines a proposed language, not an existing implementation.

## 1. Core execution model

MUST: A program consists of a finite, flat, rectangular 2D grid of logical cells. Each cell contains one complete instruction or is empty. A playhead has a position and one of four cardinal directions. It fetches the current instruction, evaluates it, and moves to the next cell in its resulting direction. A cell is read as normal text regardless of entry direction. Empty cells and all non-timing instructions take zero musical time. Only timed musical instructions and explicit waits advance a playhead's logical clock.

MUST: Several independently timed playheads can inhabit the same writable grid. Each has stable identity, position, direction, sequence instance (local coordinate frame), local variables, instrument selection and per-binding parameter defaults, default step, next execution time, RNG state, and running/paused/stopped status. No postfix stack is required. The grid, declared regions and named sequence instances are shared. Local variables are not shared implicitly.

DEFAULT: The first playhead starts at (0, 0), facing right, unless declared otherwise. Further playheads are declared explicitly. Movement wraps only at the outer world edges, not at region edges. A stopped playhead is not scheduled again until explicitly restarted. Spawning/merging/collision operators are not required for v0.1. Duplicating code never implicitly creates or moves playheads.

### 1.1 Coordinates and relocation

MUST: World coordinates are zero-based, X increasing rightwards, Y downwards. Each runnable sequence instance has a bounded rectangular frame with an origin in world coordinates. A playhead's local frame is determined by its assigned sequence instance, not the region it happens to traverse. Copying and instantiating a complete sequence establishes a new independent frame; internal local references then resolve relative to the copy.

- `cell(x, y)` — cell in the executing playhead's sequence-local frame.
- `world.cell(x, y)` — absolute world cell.
- `here.offset(dx, dy)` — relative to the instruction currently being executed.
- `region(x: 0, y: 0, width: 8, height: 4)` — bounded live region in the local frame; `world.region(...)` for absolute coordinates.
- `regionName` — an explicitly declared live region, independent of the playhead's current position.

DEFAULT: Reject out-of-bounds cell/region access (including a local address outside its frame); do not apply movement wrapping to address resolution or placement. A relative address is checked against world bounds. Moving across a frame boundary does not change frame ownership. Partial selections are patches, not automatically runnable sequence instances. Mirroring, slicing or interleaving code does not rewrite coordinate literals, arrows or expressions; only instantiating a whole sequence provides a new local origin.

## 2. Syntax and evaluation

MUST: One logical cell contains one complete instruction. Use familiar SuperCollider-inspired method calls, named arguments, arrays and symbols (`\glass`), but specify boustro independently. Use conventional arithmetic precedence (1 + 2 * 3 evaluates to 7), not SuperCollider's left-to-right binary message semantics. Use explicit musical commands, structured rewriting and named variables local to each playhead. Do not evaluate arbitrary sclang, shell commands, file operations or host code from a cell.

### 2.1 Minimal grammar (DEFAULT)

Implement a tokenizer, parser and typed AST. The following EBNF gives the intended subset; implement normal precedence using a Pratt parser or equivalent. The complete cell must parse; no ignored trailing tokens. A blank cell is a no-op. Parentheses are grouping or call syntax. Quoted instructions are AST values, not general-purpose functions or closures.

```ebnf
cell       = empty | direction | assignment | expression ;
direction  = ">" | "<" | "^" | "v" ;
assignment = identifier "=" expression ;
expression = precedence_expression ;
primary    = number | boolean | symbol | string | identifier
           | "(" expression ")" | array | record | quoted ;
array      = "[" [ expression { "," expression } ] "]" ;
record     = "(" namedArg { "," namedArg } ")" ;
quoted     = "{" cell "}" ;
postfix    = primary { "." identifier [ "(" [ args ] ")" ]
                     | "(" [ args ] ")" | "[" expression "]" } ;
args       = arg { "," arg } ;
arg        = namedArg | expression ;
namedArg   = identifier ":" expression ;
```

DEFAULT: Identifiers are ASCII letters/underscore followed by letters, digits or underscores. Numbers include integers, decimals and exponent notation; a leading minus is a unary operator. Preserve literal decimal and integer ratios exactly for beat quantities; convert explicitly to finite floating-point values for synth controls. Symbols are a backslash followed by an identifier. Strings are double-quoted with standard escapes; use only for names/data, never dynamic evaluation. Positional arguments precede named arguments; reject duplicates and unknown names except recognised musical controls. Arrays are zero-indexed. Records hold named data values. Support only one instruction in braces and no semicolon-separated programs inside a cell. Calls and methods are allowlisted and type checked; no arbitrary recursion or loops within a cell.

DEFAULT precedence, highest to lowest: postfix calls/indexing; unary `-`, `!`, `~`; `* / %`; `+ -`; `<< >>`; `< <= > >=`; `== !=`; `&`; `^` (binary XOR); `|`; `&&`; `||`. A standalone `^` is an up instruction; standalone `v` is a down instruction (reserve `v` as a standalone direction). Boolean operators short circuit. Numeric and boolean types are distinct. Support signed 64-bit integers with checked overflow, finite real/control values, exact rational beat quantities, symbols, strings, arrays, records, cell/region handles, immutable patch/phrase values and quoted instructions. Division of integer/rational operands preserves rational values (1/3 is exact); real controls convert at the output boundary. Bitwise operators require integers; use defined 64-bit two's-complement operations and logical right shift; reject shift counts outside 0–63. Modulo with positive integer divisor is non-negative. Undefined variables, division by zero, type mismatch and non-finite values produce diagnostics, not silent zeroes.

### 2.2 Instruction reference

The following forms comprise the required core vocabulary; names and signatures marked DEFAULT are the proposed concrete API for previously agreed behaviours.

```text
>  <  ^  v                          // change direction
pitch = (t * 3) % 7                  // local assignment
note(4, amp: 0.2)                    // emit and advance
emit(4, amp: 0.2)                    // emit at current time only
note([0, 2, 4], step: 0.25)           // simultaneous events
wait(2)                             // wait two beats
rest()                              // wait default step (DEFAULT alias)
rest(0.5)                           // wait specified beats
use(\glass)                         // select binding (DEFAULT)
set(step: 0.25, amp: 0.2)             // update local defaults (DEFAULT)
turn(\left)                         // set absolute direction (DEFAULT)
branch(t % 8 == 0, \down, \right)     // conditional turn (DEFAULT)
if(t % 8 == 0, { note(7) }, { note(0) })   // one instruction or the other
flow(from: cell(2, 1), direction: \left, beats: 4)
stop()                              // stop this playhead
n = rand(8)                         // integer 0..7, seeded (DEFAULT)
```

`if` runs its first quoted instruction when the question is true and its second when it is false. Only the chosen one is evaluated. Without a second instruction a false question does nothing and takes no time. Any cell instruction can be quoted, including flow, jump and another if. A section entry can use if around instructions that are allowed at section entry.

The trailing comments above are explanatory, not required cell contents. DEFAULT: `turn` and `branch` use absolute cardinal symbols `\right`, `\left`, `\up`, `\down`; `branch` evaluates only the chosen direction expression. `set` updates the playhead's default step or current instrument's parameter defaults. `rand(n)` requires a positive integer. Support reading cell contents via `.instruction()` and arguments via `.get(\name)` (DEFAULT); `.get` returns an argument expression/value as structured data without evaluating it in an unrelated playhead's scope. Only explicitly invoked event/wait/placement/rewrite instructions may perform side effects; arithmetic and transformation expressions otherwise produce values (apart from seeded random draws).

#### Control ramps

A grid or arrangement entry cell can sweep a continuous control on its playhead’s current instrument:

```text
ramp(\cutoff, to: 3200, beats: 8)
ramp(\amp, from: 0.18, to: 0.04, beats: sectionLength)
```

The instruction takes zero grid time. It starts a linear sweep lasting the specified positive number of transport beats. Flow curves can move the onset of a ramp. Once started, it keeps its own duration across flow returns. Live playback and WAV export run the sweep on the synth server. Ordinary continuous inputs follow a shared linear envelope on a bus matching the input’s rate. A SynthDef with native ramp controls receives the start value, target and remaining duration together. A newly sounding voice joins at the current value, and a released gated voice freezes its control through the release tail. Logical traces still show intermediate values every 1/96 beat.

The sweep affects the current part’s held gated voices and persistent nodes for that binding. It also supplies the control value at the exact onset of each new note or ratchet stroke during the sweep. A sweep leaves pitch and articulation triggers alone. This lets a 303 continue its slide and a gated chord keep its envelopes. Once a gated voice reaches its release beat it stops receiving updates. One-shot instruments, trigger controls, initial-rate controls and controls reserved for pitch or voice lifetime cannot be ramped.

Omit `from` to continue from the running ramp, the latest sounding voice with that control, or the playhead or binding default, in that order. If the starting value is unknown, supply it explicitly. Starting another ramp on the same control replaces the first. The endpoint becomes the binding default on that playhead. Subsequent notes can override it. Leaving a section cancels the ramps of parts that leave playback. Capture records note-on values. Use `trace --controls` to inspect the intervening changes.

For a custom SynthDef, a mutable control named `x` can opt in by exposing `boustroTo_x`, `boustroTime_x` and the trigger `t_boustroRamp_x`. A positive time is a duration in seconds. The trigger starts a linear segment from `x` to `boustroTo_x`. At the endpoint the synth holds its target. A negative time freezes the current position for a release tail. Zero time selects the ordinary `x` control. boustro discovers the complete set in the compiled definition and hides these three ports in the import dialog. The stock tone implements this for amplitude, and the two persistent 303s implement it for cutoff. [SuperCollider implementation](examples/synthdefs/compile.scd)

#### Timed flows

`flow(from: cell(2, 1), direction: \left, beats: 4)` sends the executing playhead to the specified cell immediately. That cell runs first. Use `\left` or `\right` to read along a row and `\up` or `\down` to read along a column. Crossing a world edge continues at the opposite edge of the same row or column. Arrows and branches can turn the playhead during the flow. Only timed instructions advance the clock. Arguments can be expressions. The starting address accepts a sequence-local cell, an absolute world cell, a relative offset, or a variable holding a cell.

The optional `curve` argument remaps musical time inside the pass. Omit it or use `\linear` for the written rhythm. With `\accelerate`, eight equal portions of written time take relative durations 9, 8, 7, 6, 5, 4, 3 and 2. With `\decelerate`, the order is reversed. A list of 1–256 positive duration weights defines a custom curve. boustro evaluates the list at entry, divides the available written time into that many equal intervals, and allocates performance time in proportion to the weights. Within an interval the mapping is linear and beat arithmetic is exact. Turns and empty cells consume zero time.

The curve applies to waits, step lengths, onsets inside ratchets and captured phrases, and note releases. A hold that crosses the return beat spends its remaining written beats at ordinary tempo. The transport and section clocks continue to report performance beats. A nested flow has its own clock over the available window. When it returns, the enclosing curve resumes at the current performance beat.

The flow runs from the current beat up to its exclusive end beat. On that beat the playhead resumes at the cell after the call in its incoming direction. Long steps, waits, ratchets and phrase playback cannot postpone the return. Only onsets inside the window play. Notes already sounding keep their holds. A `stop()` inside the flow rests until its end. Variables, defaults, the instrument, and grid edits carry back to the caller. Nested calls return to their enclosing route, with the outer deadline taking precedence. Up to 32 flows can be active on one playhead.

A flow in an Arrangement entry cell starts on the section downbeat. It replaces any active flows on this part and cancels the part’s queued onsets. On return, the part resumes its ordinary pending grid cell. Removing the part from the arrangement ends its flow with the part.

`flowStep` and `flowProgress` are read-only inside a flow. The first timed cell reads step 0. A note, chord, ratchet, positive wait or rest, or complete phrase playback advances the counter once. Empty cells, turns, assignments and `emit` leave it in place. `flowProgress` is the exact fraction of the pass’s performance beats elapsed at the current cell, from zero up to its exclusive endpoint. A note samples it at the attack of the cell, once for the whole ratchet. Using either name outside a flow raises a diagnostic.

```text
note([62, 65, 69, 67][flowStep % 4], cutoff: 720 + 2400 * flowProgress)
```

A nested flow starts its own step and progress at zero. Its entire call occupies one step in the caller. When the caller resumes, its progress includes the elapsed performance time. An arrangement entry launches a fresh pass and preserves the step of the interrupted grid part for its return.

#### Rhythmic masks

```text
mask([1, 0, 1, 1], { note(49, step: 1/4, hits: 3) })
mask(pattern, { play(answer) }, rotate: variation)
```

`mask(pattern, { instruction }, rotate: n)` gates a note, chord, ratchet or captured phrase. Each 1 plays the whole cell. Each 0 leaves its full written duration silent, including every stroke in a ratchet. Earlier sounding notes keep their releases. The pattern repeats across timed steps of this playhead. Inside a flow, the index is `flowStep`. Outside a flow it starts at zero when the part starts. Ordinary notes and rests also advance that index, so separate masked cells on the same part share a pulse. Restarting a part or entering a new flow starts a fresh pattern.

Patterns take 1–256 entries of 0 or 1 (or booleans). Positive integer rotation shifts hits later and negative rotation shifts them earlier. A rotation of 1 turns `[1, 0, 1, 1]` into `[1, 1, 0, 1]`. You can use expressions for the pattern and rotation. Both are sampled on each visit.

#### Cell transposition

`transpose(semitones, { instruction })` runs the quoted cell with a chromatic pitch offset. The interval can be positive, negative, fractional, or an expression evaluated once when the playhead enters the cell. Twelve semitones double the sounding frequency. Tuning and scale lookup happen before this shift. Raw controls and percussion variant numbers keep their written values.

```text
transpose(7, { note([60, 64, 67], step: 1/2, hits: 3) })
transpose(-12, { play(answer) })
transpose(lift, { flow(world.cell(1, 4), \up, 4) })
world.cell(3, 2).transpose(semitones: -5)
```

The first cell raises every chord tone on every stroke by a fifth. The second lowers the captured answer by an octave. The third shifts the notes reached during one four-beat flow. Nested intervals add, and each flow restores its caller’s interval on return. Rests, turns, assignments, durations and articulation keep their usual behaviour. A captured pitched event carries its written degree and its resolved semitone offset.

The addressed method rewrites the target cell in zero beats. It accepts local `cell(x, y)`, absolute `world.cell(x, y)`, `here.offset(dx, dy)`, or a variable holding an address. The writer supplies the interval now. Future readers evaluate the original instruction with their own variables. Repeated calls add their intervals. `.get(\degree)` and `.set(\degree, value)` still address the wrapped note, and `.replace({ ... })` replaces the complete instruction. At an Arrangement boundary you can transpose a grid cell by address or wrap the section’s flow call.

### 2.3 Structured rewriting

MUST: Edit instructions and their arguments as structured ASTs. Do not require literal source-string mutation. A setter evaluates its supplied value now and stores it as a literal argument; replacement installs a quoted instruction to evaluate when subsequently fetched. Variables inside the quote resolve in the executing playhead's scope, not the writer's scope. Validate instruction signatures and AST shape before publication; normalize positional arguments to their canonical names (e.g. `note(4)` has `degree: 4`).

```text
cell(1, 0).set(\degree, (t * 3) % 7)
cell(1, 0).replace({ note(7) })
cell(1, 0).replace({ note((t * 3) % 7) })
cell(2, 0).replace({ v })
```

The first line stores a number calculated now. The third stores a continuing calculation. Both a note cell and the rule that rewrites it can be rewritten. Invalid field names/values or instructions fail without modifying the grid. An instruction already fetched completes using its original AST even if it replaces itself.

## 3. Musical time, events and scheduler

MUST: All public times and durations use beats, including fractional beats. `note` emits at the current logical beat and advances by `step` (default inherited); `emit` emits without advancing; `wait` and `rest` advance without emitting. `step` is independent of `hold` (requested sound hold duration). A chord array emits one event per degree at the same beat and advances once. All calculations, routing, assignments, capture queries and transformations consume zero musical time. Reject non-positive steps/waits and negative holds; a binding may constrain zero hold. No implicit time advances on computational error.

```text
note(4, step: 0.25, hold: 1)
note(4, step: 1 / 3)
emit(0)
wait(2)
```

MUST: `beat` is the read-only logical transport position of the currently executing playhead in beats; `t = floor(beat / tick)`, where `tick` is a declared positive subdivision, not an event quantisation grid. DEFAULT: 120 BPM, default step 0.25 beat, tick 0.25 beat, default hold 0.25 beat. Use exact fractions or a rigorously equivalent time representation supporting triplets without accumulated drift. Tempo conversion is separate from beat-domain scheduling. At constant tempo, seconds = beats × 60 / BPM. If tempo changes are supported, use a piecewise beat-to-time map; do not retime already dispatched server messages.

Arranged scores also expose three read-only values in grid and section-entry expressions. `sectionBeat` is the exact elapsed beat within the current occurrence. `sectionLength` is that occurrence’s duration in beats. `sectionProgress = sectionBeat / sectionLength` ranges from zero up to, but excluding, one. At a section boundary the new occurrence is active before its entry instructions run. Using any of these names without an active section raises a diagnostic. Events keep the values resolved when the instruction ran.

### 3.1 Deterministic execution

MUST: Execute ready playheads in increasing stable ID order at each logical timestamp. Each runs until a positive wait, timed event, stop or fault/budget limit. Mutations are visible immediately after atomic commit to subsequently fetched cells, including other playheads ready at the same beat. Emitted events contain snapshots of resolved values. Do not retroactively edit an emitted event. Each event has a stable ordinal within the timestamp.

```text
while running:
    beat = next_due_logical_time()
    process_due_release_and_queued_events(beat)
    apply_due_validated_editor_commits(beat)
    for head in ready_heads_sorted_by_id(beat):
        while head is ready and within budget:
            ast = fetch_immutable_instruction(head.position)
            evaluate_and_commit(ast, head, beat)
            if not faulted_or_stopped: advance_one_cell(head)
            if next_beat > beat or not running: break
    publish_timestamped_trace_and_events()
```

DEFAULT: Advance to the successor once on successful execution, including timed instructions, before suspending; keep the last executed cell for visualisation. On fault, remain at the offending cell and pause only that head. Process due release actions before new onsets at the same beat; preserve stable ordering within each class. A queued phrase event at a timestamp has a deterministic order before newly emitted events at that timestamp. The exact ordering of editor commits is an implementation default; keep it consistent in replay. Use a single logical interpreter owner or equivalent serialized state machine. Do not run unbounded interpreter work on the audio/render/network callback thread.

### 3.2 Event record and live clock

Store at least: onset beat, sequence instance, lane/playhead identity, event ordinal, instrument binding ID/version, resolved pitch/primary value, parameter snapshot, hold, lifetime policy and logical note identity. Capture and replay logical events, not raw OSC messages or server node IDs. Use a mock event sink and virtual clock for deterministic tests. A real-time transport computes events slightly ahead of playback, sends timestamped OSC bundles, and presents execution traces/events at their intended transport time. Maintain separate simulation frontier, server dispatch horizon and audible transport position. GUI animations never delay execution. DEFAULT: adjustable look-ahead (start around 100 ms; tune against measured load), bounded queues, and explicit lateness diagnostics. Do not pretend that timestamped bundles provide sample-accurate scheduling in all server configurations.

## 4. Sequences, regions and captured phrases

MUST: Support two different transformable materials. A code patch is a bounded rectangular matrix of complete instructions; X is world columns and Y is rows. A musical phrase is a finite rectangular logical matrix of time columns and parallel lanes; a column contains event bundles or rests, not executable instructions. X represents elapsed musical time, Y represents lanes. Code cells never acquire a time cost merely because phrase columns have duration.

A live region handle identifies coordinates and observes current content when read. A transformed patch or phrase is an independent immutable value (copy-on-write is fine if logical independence is preserved). Creating one does not install or play it. A runnable sequence instance owns a frame and explicit playheads; patch placement alone does not create an instance. DEFAULT: expose explicit editor/project operations to instantiate a complete copied sequence in a declared destination and to assign a playhead to it. Instantiation validates bounds and creates frame metadata atomically with the code; adding a playhead remains explicit. Runtime spawning is not necessary for v0.1. `motif = region(...)` selects live code; `variation = motif.mirror(axis: \x)` snapshots and transforms it; `place(variation, into: destination)` commits it. `play(phrase)` schedules a captured musical phrase and advances the invoking playhead by the phrase's duration. DEFAULT: no asynchronous play variant in v0.1; use other playheads for parallel activity.

### 4.1 Capture completed windows only

MUST: Continuous generators are transformed via explicit finite windows of already generated events. Never simulate their unbounded future, rerun their instructions, reset state or draw additional random values to capture. A source can be audible or silent (still generates logical events and executes rewrites). Capture uses onset inclusion `[start, end)` and rebases times to zero. Preserve resolved event values, lane ordering, bindings, parameter values and hold/release policy. Exclude notes that began before start; do not clip a held note merely because it extends past end. Audio tails are not sampled or reversed.

```text
phrase = capture(source, start: 0, end: 4)
variation = phrase.mirror(axis: \x)
play(variation)
```

DEFAULT: `source` is a named sequence or declared collection of lanes; capture may specify `lanes: [...]` and `column: 0.25`. A window is available only when the global logical frontier has completed all event generation strictly before its end. A query for incomplete/evicted data fails explicitly (use `wait` and retry in program logic, not an implicit wait). Maintain bounded event history with retention configurable; do not silently omit evicted events. Capture and playback do not use wall-clock recording.

Each phrase stores its positive column span and ordered lanes; event offsets within columns retain exact beat fractions. DEFAULT: require window duration to be an integer multiple of the chosen column span (choose another span otherwise); start itself need not align to the global tick. Empty time columns remain rests. Event onsets at a boundary belong to the following column. A triplet onset remains a triplet even when captured with quarter-beat columns. Do not quantise it.

A four-beat source window becomes available at beat 4; its transformed version can play while the source generates beats 4–8. Playback uses a fixed snapshot for the entire cycle. Optional automatic refresh selects the latest completed window only at the next playback-cycle boundary; a repeated phrase may last longer than the original capture. A replay creates fresh note identities and independent persistent synth targets for its playback instance; replaying the same lane in a later cycle may reuse that lane's persistent target.

## 5. Mandatory structural transformations

All eight operations MUST be available to the running language, not just as GUI shortcuts. Each accepts code patches/live regions or captured musical phrases, returns new material (or an ordered list for partition), and composes with subsequent operations. Mixed material kinds are invalid. For code, operate on whole AST cells and never split textual tokens. For phrases, operate on entire columns/rows or their event bundles, retaining relative onset offsets, hold durations and event parameters unless that parameter is explicitly randomised.

### 5.1 DUPLICATE

`b = a.duplicate()` creates an independent copy of the material and metadata. Subsequent changes to the original or copy must not leak across them. Copying a region snapshots it; it does not start another playhead or automatically play it. Duplicating a complete sequence and explicitly instantiating it gives the copy its own coordinate frame.

### 5.2 SLICE X and SLICE Y

`a.sliceX(start: 1, end: 3)` extracts columns [1,3); `a.sliceY(start: 1, end: 3)` extracts rows [1,3). Indices are zero-based and end-exclusive. X rebases selected time columns to zero; Y preserves the full duration of a phrase. Preserve hold lengths, even beyond the new boundary. DEFAULT: `a.sliceX(width: 4)` and `a.sliceY(height: 2)` partition into ordered strips, retaining a shorter final strip. Exactly one mode (range or partition) per call; reject invalid or out-of-bounds ranges, non-positive widths and empty results for v0.1.

### 5.3 INTERLEAVE X and INTERLEAVE Y

`[a, b, c].interleaveX(strip: 2)` alternates successive vertical strips in round-robin input order, placing them in succession. `[a, b].interleaveY(strip: 1)` alternates horizontal row strips, placing musical lanes in parallel. Each input is exhausted once; skip exhausted inputs and retain all remaining strips, including shorter final strips. DEFAULT: strip = 1. Inputs must have compatible phrase column spans. X pads missing lanes with rests, Y pads shorter durations with rests; for code, use empty cells. Optional `strict: true` rejects mismatched perpendicular dimensions. Output X width is the sum of input widths, height is the maximum height; Y height is the sum of heights, width is the maximum width. Align lane indices for X; Y produces separate output lane identities. Events retain their binding identities.

```text
A: [0, 2, 4, 7]       B: [1, 3, 5, 6]
INTERLEAVE X, strip 1: [0, 1, 2, 3, 4, 5, 7, 6]
INTERLEAVE X, strip 2: [0, 2, 1, 3, 4, 7, 5, 6]
INTERLEAVE Y:         row 0 = A, row 1 = B (parallel)
```

### 5.4 MIRROR

`a.mirror(axis: \x)` reverses columns; `\y` reverses rows; `\both` reverses both. For phrase X, an event in column c with offset delta moves to column (width − 1 − c) with the same delta. Hold lengths remain unchanged. This is column reversal, not exact continuous-time retrograde, pitch inversion or audio reversal. Y changes lane order; it may not change audible results without lane-dependent routing. For code, mirror stored cells literally; do not change arrows or relocate playheads or automatically remap references.

### 5.5 REPEAT

`a.repeat(x: 4, y: 1)` tiles the material four times horizontally; `a.repeat(x: 1, y: 4)` creates four vertical copies; both can be combined. Counts denote total copies, not additional copies. DEFAULT: omitted counts are 1; counts must be positive integers. Width and height become W × x and H × y. For phrases, X is serial repetition and Y is parallel independent lane copies; sounds can overlap repeated boundaries. For code, tiling does not ensure a playhead visits every tile. Check arithmetic overflow and resource costs before allocating.

### 5.6 RANDOMISE

`a.randomise(target: \pitch, method: \shuffle, amount: 20, seed: 17)` uses seeded randomisation. Support shuffle of existing values/units and replacement from explicit allowed values or a range. `amount` is a percentage 0–100, with 0 unchanged and 100 selecting all eligible units. DEFAULT: select floor(N × amount / 100) units uniformly without replacement, in deterministic canonical row/column/event order, then use a seeded Fisher–Yates shuffle or replacement sampling. A selected unit may remain unchanged by chance. Explicit seed is local to the operation; if omitted use the head's RNG. Restore RNG state on operation failure.

Phrase targets: `\columns` (whole time columns, default shuffle), `\rows`, `\bundles` (within each lane), `\pitch`, `\hold`, `\instrument`, and named parameter via `target: \parameter, param: \amp`. Code targets: `\columns`, `\rows`, `\cells`, `\numeric` (numeric literals), `\direction`. DEFAULT: optional `strip` for column/row shuffle; shorter final strip retains its size and moves as a unit, preserving total extent. For replacement require `values: [...]` or `min: ..., max: ...` with a declared discrete step for numeric ranges. Validate all generated ASTs, pitches/controls and durations against the target's type and binding. Replacing code cells uses quoted instructions, not executable strings. Preserve unselected material, all non-targeted event fields, and total phrase shape. Do not claim to preserve harmony when shuffling pitches independently.

### 5.7 Composition example

```text
a = capture(source, start: 0, end: 4, column: 0.25)
b = a.duplicate().mirror(axis: \x)
c = [a, b].interleaveX(strip: 2)
c = c.randomise(target: \pitch, method: \shuffle, amount: 20, seed: 17)
result = c.repeat(x: 2, y: 1)
play(result)
```

Each line is a different cell. The result is 16 beats long (two four-beat sources interleaved and then repeated twice). The transformation chain itself advances no time. A later iteration can capture newly evolved material. A program may replace the instruction containing the transformation with a different valid instruction, changing its own compositional rule.

## 6. Transactional live manipulation (non-negotiable)

These seven requirements apply to all transformations and structured replacements, whether invoked by a playhead or editor.

1. **Snapshot reads.** Read all selected sources from a consistent pre-operation snapshot at one point in the established execution order. Overlapping source and destination cannot smear or read partially overwritten output. Multiple live sources are captured together.
2. **Atomic publication.** Construct privately and publish the complete result and associated metadata together. Other playheads observe either the old or committed new material, never partial installation. A playhead may read old cells before commit and new cells afterwards during one traversal. Constructing a sequence value and installing it in the grid are separate operations.
3. **Zero musical time.** Do not introduce implicit rests, alter intervals or advance a playhead because a transform requires compute time. Playback of the result alone uses the scheduler.
4. **Explicit destination capacity.** Determine dimensions before installation and validate a declared destination. Never silently resize the world, wrap writes across edges or overwrite unrelated neighbouring regions. DEFAULT: top-left placement within the destination; leave unused destination cells unchanged unless an explicit `clear: true` is requested. Reject a result that does not fit.
5. **Stable playheads.** Preserve existing playhead coordinates, directions and frame ownership unless explicitly moved. The currently fetched instruction completes normally; subsequent fetches see the new state.
6. **Proportional work accounting.** Charge for source cells/events read, result cells/events constructed/written, temporary memory, logical size and AST/expression work, including chained calls. Lazy representations and shared storage do not evade logical limits. Preflight checked dimensions and bounds before allocation.
7. **Finite windows.** All transformations of unbounded generators operate on explicit finite completed musical windows or bounded code selections. No attempt to capture an unbounded future.

Required procedure: snapshot → determine extent and resource cost → validate capacity and budget → construct/validate privately → commit once (or publish a completed value). DEFAULT: stage all structural side effects and local assignments for one cell; if a chain fails, do not publish that cell's intermediate values or writes. Limit mutating calls to a single outer action per cell; do not allow effectful calls hidden inside arguments.

Failure behaviour MUST: no partial result; destination unchanged; no additional musical time; restore RNG draws made by the failed operation; charge actual work already spent; pause the affected playhead with coordinate, instruction and reason; leave others running. Earlier successfully committed instructions/events remain committed. The user may correct the cell and resume or reset. DEFAULT: enforce configurable per-activation operation/event limits, per-grid and phrase logical sizes, AST depth/size, variable count, capture history, temporary memory and global work per scheduling horizon. Start with conservative limits (e.g. 10,000 instruction/work units per activation, 256 immediate events, 1M logical cells/phrase slots, 64 MiB temporary storage); tune through tests, never silently remove limits. A zero-time infinite loop must fault, not hang or manufacture a rhythmic delay.

## 7. SuperCollider / scsynth integration

MUST: boustro is an independent event-generating client of `scsynth`. Synthesis is authored separately as SynthDefs, compiled with SuperCollider and loaded into the server. boustro does not execute sclang inside cells, implement its own DSP or require sclang during normal performance once compiled definitions exist. A managed server launch and connection to an existing server are recommended workflows. Keep the language core testable without a server.

### 7.1 Instrument bindings

A binding maps a short symbol (e.g. `\glass`) to a SynthDef name, compiled definition location, primary value mapping, defaults, allowed controls/ranges, and lifetime policy. The same primary event value may represent a scale degree, chromatic/MIDI note, frequency, tuning-table index, ratio or percussion variant. DEFAULT: scale degree maps through an explicit scale/tuning and root frequency; support negative degrees via floor division and non-negative modulus. Seven-degree scale degree 7 is an octave above degree 0 for an octave-periodic tuning. Do not hardwire all instruments to equal temperament; support arbitrary ratio tables and N-TET mappings as configurable mappings, not separate syntax. Other controls map by name or explicit mapping and are validated, not silently discarded.

`note(4)` is shorthand for `note(degree: 4)` and uses the current binding. `note(4, instrument: \glass, step: 0.25, hold: 1, amp: 0.2)` overrides selected values for that event without changing persistent defaults. `emit` has the same event arguments except step (reject step if provided). Per-playhead/per-binding defaults persist across instrument switches. `step`, `hold`, `instrument`, `degree` and `params` are reserved boustro fields; `params: (gate: 1, ...)` is an explicit control record for otherwise colliding names, subject to binding policy. Snapshot resolved controls at emission. Initial-rate controls may only be sent at node creation.

### 7.2 Three node lifetime policies

- One-shot: `/s_new` per event; SynthDef envelope frees the node. Hold is optional metadata or mapped to a declared duration control, not a universal gate operation.
- Gated: `/s_new` per event with start gate; schedule `/n_set` with binding's release control/value at onset + hold. SynthDef owns its release tail and eventual free action. Do not substitute `/n_free` for musical release. Overlapping notes have independent node IDs.
- Persistent: one logical node per playback owner/lane and binding. First event creates it; later events use `/n_set` for mutable controls. Binding specifies stop/release policy. Different owners are independent unless explicitly configured to share. Hold does not automatically stop a persistent node. A captured persistent event is a control event, not a raw reference to the original server node.

### 7.3 Server adapter and timing

A gated SynthDef can opt into sample-timed holds by providing the initial-rate input `i_boustroHold` with default `-1`. With a standard `gate` mapping (1 opens, 0 releases), boustro supplies the performed hold duration in seconds at creation. The graph measures from its own sample-offset onset, releases its amplitude envelope and freezes native gain automation on key-up. A negative hold leaves the public gate in control. An explicit stop can release a voice early. The 1-sample server can also deliver the normal release command on the requested frame. A positive duration that rounds below one sample uses the synth’s minimum gate pulse when self-timed.

Set independent playback and WAV defaults under **Playback → Processing block size**. WAV exports default to one sample. Automatic private playback and auditions choose 64-sample blocks for Galdr, GutterSynth, spectral processing, vocoders or hall effects and one sample otherwise. A larger processing block reduces CPU load and preserves sample-offset starts on stock voices. Changes to existing nodes use the server control period. Shared servers report their actual block size, sample rate and bus counts. boustro allocates ordinary ramps within its assigned client partitions and releases each bus at the endpoint, retarget or part stop. When no suitable bus is available, the 1/96-beat trace values drive that sweep. The server can place control changes on individual frames, while the resulting sound follows each instrument’s own processing. [SuperCollider sample-offset output](https://doc.sccode.org/Classes/OffsetOut.html)

While playing, boustro asks the server for its status once a second. A server that leaves a question unanswered for five seconds is treated as gone: playback stops with a message, and Play connects again. A reply that only reports a voice which has already ended does not stop playback. A gated voice still sounding two minutes after its release is freed, and the editor names the instrument once, since its SynthDef lacks a freeing envelope. More than 512 sounding voices stop playback with an explanation.

Support `/d_recv` or `/d_load` for compiled definitions; await asynchronous completion/`/sync` before playback. Use `/s_new`, `/n_set`, `/n_free`, owned node IDs and owned groups. Subscribe to node notifications where appropriate; track `/n_end` and server failures; avoid freeing nodes belonging to another client. Send ordered timestamped OSC bundles with correct OSC/NTP timetags; convert from monotonic transport time to server wall-clock timetags at the adapter boundary. Bundle simultaneous events together where practical, preserving event order. Track queued releases and prevent node ID reuse before safe disposal. Bound voice count and define a diagnostic or deterministic voice-limit policy; don't silently drop notes. On pause/stop/reset/disconnect, dispose of or release owned nodes according to declared policies, handle already dispatched future events within the look-ahead horizon and report any unavoidable discontinuity. Managed shutdown must not terminate an externally owned server. DEFAULT: use a mock adapter in unit tests and a real local scsynth smoke test with a compiled fixture SynthDef.

Reference documentation (protocol and syntax inspiration; boustro semantics are defined here):

- https://doc.sccode.org/Guides/ClientVsServer.html
- https://doc.sccode.org/Reference/Server-Command-Reference.html
- https://doc.sccode.org/Guides/ServerTiming.html
- https://doc.sccode.org/Classes/SynthDef.html
- https://doc.sccode.org/Classes/EnvGen.html
- https://doc.sccode.org/Reference/Synth-Definition-File-Format.html
- https://doc.sccode.org/Reference/Syntax-Shortcuts.html
- https://viznut.fi/texts-en/bytebeat_algorithmic_symphonies.html
- https://git.catseye.tc/Befunge-93/blob/master/doc/Befunge-93.markdown

## 8. Visual design and editor behaviour

MUST: White background, black monospaced instruction text, fine light-grey grid lines, square corners, hard-edged selection outlines. Minimal, precise, score-like appearance; avoid decorative chrome and rounded panels. The grid is the dominant workspace, with a small fixed inspector at the right and a thin transport bar. All principal controls fit in a single screen; the canvas itself pans and zooms. Do not add a permanent piano roll or event timeline as a primary view.

MUST: One logical cell = one complete instruction. At normal editing zoom show full source wherever it fits. When zoomed out use derived compact summaries (`note 4`, `note expr`, `mirror X`, `rewrite`), not a second editable language. Selection reveals the full editable instruction in the fixed inspector. Text growth, rewrite length and selection changes must not change cell geometry or panel widths. DEFAULT: use fixed rectangular cell dimensions with manual zoom/size controls; clip/ellipsise unusually long text in the grid, never in the editable inspector. The inspector wraps or scrolls long instructions. Draw only visible grid cells at large scales; maintain world-coordinate hit testing under pan/zoom.

MUST: Colour primarily identifies playheads and their activity, not instruction category, pitch or SynthDef. Use vivid, distinct colours and a small stable identifier so identity is not colour-only. Keep source text neutral. Show the current position, direction, recent short execution trail and event markers in the head's colour. A committed rewrite highlights changed cells briefly using a hard-edged outline in the responsible head's colour; fades return to the unchanged base style. No animation of partial commits. Trails show instantaneous paths together when traversal occurs at one musical time; never animate as if each cell consumed a beat. Timing of fades is presentation-only. Event markers align with actual scheduled musical times. Use bounded trace buffers rather than unbounded history overlays.

### 8.1 Layout and editing

```text
+--------------------------------------------------------------+
| Play / Pause / Stop / Reset    BPM    Beat     Follow         |
+---------------------------------------------+----------------+
| WHITE GRID                                  | CELL           |
|                                             | x, y / source  |
| >     note(0)                   v           |                |
| ^     cell(1,0).set(\degree,t%8) <           | PLAYHEAD       |
|                                             | ID, direction  |
| recent path / rewrite outline               | VARIABLES      |
|                                             | INSTRUMENT     |
| pan, zoom, select                           | LAST CHANGE    |
+---------------------------------------------+----------------+
```

The diagram is schematic; the editor must not devote space to a large title or redundant labels. A cell selection and a playhead selection are independent; the inspector explicitly identifies whose local variables are shown. Keep inspector section placement and width stable; content can scroll. Preserve user selection and viewport during playback; explicit Follow tracks a chosen head. Show diagnostics at affected cells and in the inspector without modal interruption. DEFAULT: keyboard and mouse editing, rectangular selection/copy/paste, direct instruction entry, and explicit transform commands operating on selected material via the same core API as runtime instructions. Provide keyboard access to transport, editor, zoom, selection and inspector; no colour-only status. Use a modest transport bar with play/pause/stop, restart current state, restore authored state, BPM, beat and follow toggle. Performance mode/history view are optional later features, not required v0.1.

## 9. Live editing, persistence and file format

MUST: Authored starting program and evolved state are distinct. Manual edits use the same validation and atomic commit pipeline as runtime writes. DEFAULT: stage a manual edit for the next available beat boundary beyond the server dispatch horizon; optionally allow tick/bar quantisation. Runtime self-rewriting remains immediate in logical time. Show pending edits clearly, never as already committed. Editor and textual source are views of the same program model, not independently mutable copies.

Save an authored program containing grid dimensions, complete coordinate-addressed source, named frames/regions, declared playheads, timing settings, binding definitions and seed. DEFAULT: use UTF-8 JSON with version field and sparse cells; source strings are parsed into ASTs at load, not executed as host code. Expose a plain-text export or direct text editing where practical. Unknown versions/fields and duplicate coordinates should produce meaningful errors. Paths to compiled SynthDefs resolve relative to the project. Validate all references before starting playback.

Save separate evolved snapshots containing the live grid, instance metadata, all playheads and local variables/defaults/RNG states, logical transport time, event capture history and pending logical events/phrase playback sufficient to resume deterministic sequencing. Include necessary immutable values and binding versions. Do not serialise raw scsynth node IDs as reusable state. Loading recreates owned nodes according to bindings; cannot promise exact audio continuity, particularly ongoing one-shots, envelope phase or internal SynthDef random state. Restart current evolved grid resets playheads/time according to declared start settings without restoring old code. Restore authored version restores original code and starts with original state/seed. These are separate operations; neither silently overwrites the saved authored version.

## 10. Example program and fixture

The following is a proposed complete v0.1 source-format fixture, not an existing parser output. DEFAULT field names may change if the implementation documents an equivalent versioned schema. The two-row loop plays degrees 0 through 7, then wraps, by rewriting its own note cell. A default step of 0.25 beat and tick of 0.25 beat are essential to the expected trace.

```json
{
  "version": 1,
  "grid": {"width": 3, "height": 2},
  "tempo": 120,
  "tick": "1/4",
  "defaultStep": "1/4",
  "seed": 17,
  "bindings": [{
    "id": "glass", "synthDef": "boustroTone",
    "file": "synthdefs/boustroTone.scsyndef", "policy": "gated",
    "pitch": {"mode": "scaleDegree", "control": "freq", "rootHz": 261.625565,
      "ratios": [1, 1.122462, 1.259921, 1.334840, 1.498307, 1.681793, 1.887749],
      "period": 2},
    "defaults": {"amp": 0.12, "hold": "1/4"},
    "controls": {"amp": {"min": 0, "max": 1}},
    "gate": {"control": "gate", "start": 1, "release": 0}
  }],
  "sequences": [{"id": "main", "x": 0, "y": 0, "width": 3, "height": 2}],
  "playheads": [{"id": 0, "sequence": "main", "x": 0, "y": 0,
    "direction": "right", "instrument": "glass", "audible": true}],
  "cells": [
    {"x": 0, "y": 0, "source": ">"},
    {"x": 1, "y": 0, "source": "note(0)"},
    {"x": 2, "y": 0, "source": "v"},
    {"x": 0, "y": 1, "source": "^"},
    {"x": 1, "y": 1, "source": "cell(1, 0).set(\\degree, t % 8)"},
    {"x": 2, "y": 1, "source": "<"}
  ]
}
```

Coordinates in JSON are world coordinates except the runtime `cell(...)` expression, which is sequence-local. Fraction strings are exact beat values in this suggested schema, not source expressions. The scale ratios above approximate 12-TET major; another binding may specify exact ratios or a different tuning.

Expected onset/degree trace: (0,0), (1/4,1), (1/2,2), (3/4,3), (1,4), (5/4,5), (3/2,6), (7/4,7), (2,0). At beat 1/4, the playhead resumes on the down arrow, traverses to the rewriting cell, updates degree to 1 and reaches the note cell again at that same beat.

Optional test SynthDef to compile in SuperCollider (not boustro source):

```supercollider
SynthDef(\boustroTone, { |out = 0, freq = 440, amp = 0.12, gate = 1|
    var env = EnvGen.ar(Env.asr(0.005, 1, 0.08), gate, doneAction: 2);
    OffsetOut.ar(out, (SinOsc.ar(freq) * env * amp) ! 2);
}).writeDefFile("/absolute/path/to/project/synthdefs");
```

Use a user-selected existing output directory, compile outside boustro, then load the resulting binary via the server adapter. This minimal fixture verifies integration; do not confuse it with a requirement for an internal boustro synth.

## 11. Acceptance tests

Implement automated headless tests plus editor and server smoke tests. Tests should compare exact beat-domain event traces, committed ASTs and errors, not only audio or screenshots.

A01 — Cell syntax: parse `note((t * 3) % 7, amp: 0.2)` as one instruction; evaluate 1 + 2 * 3 to 7; reject unsupported syntax and undefined variables. Enter a note cell from the left and right; both evaluate identically.

A02 — Timing: `note(0)` then `note(2)` emits at beats 0 and 1/4 with default step 1/4. Add arbitrary arithmetic/turns between them; onset times unchanged. `emit(0)`, `emit(2)`, `note(4)` emits all three at beat 0 then advances once. `wait(2)` and rest emit no event. Hold 1 with step 1/4 creates independent overlapping gated notes. Verify triplet timing over thousands of beats without drift.

A03 — Spatial execution: verify four-direction loop, both-axis world wrapping and zero-time empty cells. A zero-time infinite loop reaches the budget, pauses one head and leaves another head's scheduled events intact.

A04 — Structured rewriting: execute section 10 fixture; compare nine expected events. `.set` freezes the value calculated by the writer; `.replace` evaluates a stored expression in the later executor's local state. Invalid replacement leaves old AST intact. A self-replacing instruction completes from its fetched AST.

A05 — Local frames: duplicate and instantiate fixture at (20,10) in a larger grid. A rewrite from copy changes world (21,10), not (1,0); absolute and relative addresses resolve as specified. Moving a head outside its frame does not change its frame. Out-of-bounds placement fails.

A06 — DUPLICATE and SLICE: edit copy without affecting source; X slice [1,3) of [0,2,4,7] returns [2,4], preserving onset offsets and hold; Y slice retains timing and selected lanes. Partition 5 columns by 2 gives widths 2,2,1.

A07 — INTERLEAVE: compare both X strip examples in section 5; interleave 3 uneven sources and verify remainder/padding, strict mismatch rejection and stable Y lane order. Test both code ASTs and phrases.

A08 — MIRROR and REPEAT: X mirror of [0,2,4,7] returns [7,4,2,0], with within-column offsets intact. Y mirror reverses lane order. Code arrow remains unchanged by reflection. Repeat 2×3 yields correct dimensions and lane independence; check overflow rejection before allocation.

A09 — RANDOMISE: identical input/settings/seed produce identical output; amount 0 unchanged; amount 100 selects all eligible units. Pitch shuffle preserves onset positions and holds; column shuffle preserves simultaneous bundles. Invalid replacement set fails. Retry failed implicit-seed operation and confirm RNG state restored.

A10 — Transactions: transform a source overlapping destination; compare result to snapshot reference. Two heads at the same beat observe only complete commits in stable ID order. Too-large destination and budget failure leave grid, local result publication, playhead coordinates and musical time unchanged. Check charged work remains recorded and other heads continue. A chained repeat cannot bypass aggregate budget.

A11 — Capture: completed [0,4) window excludes onset 4 and earlier crossing notes; preserves holds beyond end. Silent generator still rewrites and captures. Incomplete/evicted capture fails; triplet offsets survive capture and column mirror. Replay has fresh IDs. Refresh changes only next cycle, not a playing snapshot; capturing consumes no random choices.

A12 — Server: mock OSC sink checks load/ready ordering, `/s_new`, gated release times, persistent `/n_set`, distinct IDs for overlapping notes, same-time bundle ordering and owned-node cleanup. Real smoke test loads fixture into local scsynth, hears/verifies events and release; record server errors and test result. Do not claim real test passed if scsynth is unavailable.

A13 — Editor: white grid with fixed inspector, full source at editing zoom/selection, compact summaries zoomed out; same hit coordinates after long rewrites; selection remains stable during playback. Multi-head colours/IDs and trails visible; only committed cells flash; animation does not alter event trace. Verify keyboard editing, pan/zoom and follow. Manual edit commits at declared safe boundary.

A14 — Persistence: save/load authored state and replay identical seeded logical event trace; save evolved state including capture history, queued playback and random states; reload and compare subsequent trace. Current-grid restart differs from restore authored. Reject invalid version, malformed grid and missing bindings. Audio-state continuity is explicitly outside deterministic trace guarantee.

## 12. Implementation milestones and delivery

1. Core data model, parser/AST, expression evaluator, rational beat arithmetic, deterministic virtual-clock interpreter; headless CLI and event trace output. Establish tests A01–A03.
2. Structured self-rewriting, named frames, shared regions and bounded atomic commits. Validate snapshot overlap and independent playheads. A04–A05, A10.
3. All eight code/phrase transformations, capture history, replay, work/memory limits and seed handling. A06–A11. Do not defer the eight required transformations to GUI-only features.
4. Binding registry and mock server adapter, then real scsynth OSC scheduling and node lifecycle. Include a compiled-definition workflow and fixture. A12.
5. Minimal desktop editor, fixed inspector, direct/rectangular editing, zoom-dependent text, activity traces and transport. All editor changes use the same language model and transactional API. A13.
6. Versioned source files, evolved snapshots, reset/restore, examples, documentation and platform build/test verification. A14. Package only actual tested deliverables; list limitations and dependencies.

Suggested architecture (DEFAULT): `core/` (AST, values, parser, grid, frames, scheduler, events, transforms, capture, persistence), `sc/` (bindings, OSC, server process, node tracking), `ui/` (editor, inspector, transport, trace renderer), `cli/`, `tests/`, `examples/`, `synthdefs/`. Isolate the deterministic core from clocks, networking and UI. Prefer immutable AST/value snapshots and bounded queues. Use a transport adapter for real time and a fake clock for tests. The GUI must consume snapshots and trace records, never infer a separate musical execution model.

Deliver a repository with build/run instructions, syntax reference, executable examples (four-direction melody, Bytebeat-like bitwise sequence, self-rewriting pitch, junction rewrite, two-head performer/editor, all eight transforms on code and phrases, gated overlaps and persistent texture), and a concise report of tests run, decisions/defaults adopted and outstanding issues. Do not stop at a design mock-up: the language must run and rewrite itself while producing musical events.

## 13. Scope and decisions still open

The confirmed architecture, syntax choices, all eight transformations and their seven mandatory safety/consistency rules, local coordinates, beat durations, completed-window capture and visual treatment must remain intact. Engineering defaults in this document fill gaps required for an implementable first version (grammar details, exact numeric/error rules, project JSON schema, budget sizes, editor commit ordering, host stack and fixture). They are proposals, not additional user decisions. Exact UI dimensions, font, palette, fade duration, RNG implementation and transport look-ahead may be tuned without changing musical semantics. Optional future features include playhead spawning/merging, collision interaction, a navigable history or performance mode, explicit lane-dependent routing and more elaborate live capture tools. Keep these out of the initial critical path. No full sclang compatibility or raw-audio synthesis is requested.

### Counter resets

`resetCounter(\name)` immediately sets the named playhead-local counter to zero. With `every: duration` it installs a recurring reset, with the first attempt one duration after the command runs. Durations are positive, exact beat quantities. With `chance: probability`, each attempt succeeds with that probability (0 through 1, default 1). Intermediate probabilities use the playhead’s seeded random generator. A grid cell or arrangement entry cell can issue either command.

Periodic attempts happen before the grid instructions and section entry at that beat, including during long rests. Installing the same period again preserves phase and updates the probability. Changing the period starts a new cycle. `cancelReset(\name)` cancels future attempts and retains the current reading. A one-shot reset leaves an existing periodic rule in place.

Targets can be initialised numeric locals or the clock readings `t`, `beat`, `flowStep`, `flowProgress`, `sectionBeat` and `sectionProgress`. Each target resets independently on the issuing playhead. Resetting `t` counts whole ticks since the reset. Resetting a progress reading counts elapsed beats since reset divided by the original flow or section length. Flow resets apply to the innermost active flow; resetting `flowStep` also restarts its rhythmic mask index. Outside their musical context flow and section resets have no effect. The transport beat, flow speed curve, deadlines and section length stay on the score timeline.

Evolved snapshots preserve the next reset beat, clock origins and RNG state. A fresh playhead starts with no reset rules.

### Counter ramps

Initialize a numeric local named visits, then run this in a grid cell or arrangement entry:

    rampCounter(\visits, to: 2 + rand(7), beats: 4)

The command draws one target from 2 through 8 when it runs. Reads interpolate linearly from the current value to that target over four score beats. Locals hold the final value. Built-in clocks resume counting from the target. Fractional beat durations work too.

Add stepped: true for an integer staircase between integer endpoints. Tick and flow-step counters always use this mode. A new ramp starts from the current reading. Assigning the local or successfully resetting the counter interrupts its ramp.

### Part gain in decibels

    gain(-6)
    gain(to: 0, beats: 8)

Use either instruction in a grid cell or an arrangement entry. Each playhead starts at 0 dB (unity). The first form sets its stereo output trim immediately. The second moves linearly in decibels from the current trim to the target over eight beats. A new fade takes over at the current level. Targets range from −160 to +60 dB, and fade durations must be positive.

The trim applies after synthesis to the part's contribution to the main stereo output, including held notes, ratchets and release tails. It persists across instrument and section changes. Instrument amp, accent and drive retain their own values. External OSC receivers can implement the same trim using /boustro/part/gain (head, starting dB, target dB, duration in seconds).

### Vocoders

A vocoder lets one playhead articulate another. Put the command on the carrier,
the part supplying the notes. Name the modulator with an unambiguous sequence
name or a playhead number. The modulator supplies the changing distribution
of energy across frequencies. A sustained, harmonically rich carrier works
well with a chopped break. Put these instructions in successive grid cells
on the sustained part. Replace splice with the name of the drum sequence.

    vocode(\classic, source:\splice, bands:16, attack:0.003, release:0.08, amount:0.75)
    note(57, step:4, hold:4)
    vocode(\fft, source:\splice, size:1024, smear:4, amount:0.6)
    note(57, step:4, hold:4)
    vocode(\off)

Grid and arrangement entries both accept vocode. It takes no beats and resets
unspecified parameters to their defaults. Source defaults to the current
playhead. Both inputs are stereo taps after part gain. The modulator remains
audible, and ordinary sends take their signal before vocoding. Self-recording
includes the result. Each head has one processing slot shared with spectral.
An active command replaces the previous processor. Use vocode(\off) to stop
a vocoder. A head leaving the arrangement switches its processor off.

#### Classic filter bank

    vocode(\classic, source:\oxide, alternate:\linen, bands:32, shift:3)
    vocode(\classic, source:2, mapping:\reverse, rotate:1, tilt:4)
    vocode(\classic, source:2, mapping:\random, seed:17, freeze:1/4)

- Bands can be 8, 16 (default), 32 or 64. Logarithmic analysis centers span
  low to high in Hz (80 to 10000 by default, within 20 to 18000). Width
  scales the filter bandwidth from 0.1 to 3, with 1 as the default.
- Attack and release use seconds. Defaults are 0.004 and 0.065. Attack
  accepts 0.0001 to 4 and release accepts 0.0001 to 16.
- Alternate gives every second analysis band to another modulator.
  Mapping is normal, reverse or random. Random is repeatable with an integer
  seed (0 to 2147483647). Rotate wraps the mapped bands by an integer number
  of positions from −64 to 64. Tilt adjusts treble relative to bass by
  −24 to 24 dB. Rotate, seed and tilt default to zero.

#### FFT cross-synthesis

    vocode(\fft, source:\linen, size:512, smear:2, bins:1, drive:100)
    vocode(\fft, source:\glass, size:2048, shift:-5, freeze:1/2)

The FFT multiplies carrier magnitudes by a smoothed, bounded modulator
spectrum while keeping carrier phase. Smaller windows follow percussion
more closely. Larger windows separate nearby pitches. Size accepts 256,
512, 1024 (default), 2048 and 4096 samples. Smear averages adjacent bins
(0–64, default 3). Bins shifts the envelope by an integer offset whose
absolute value is less than half the window size. It defaults to zero.

#### Shared controls and timing

Amount blends dry and wet from 0 to 1 (default 1). Drive controls sensitivity
to the modulator from 0 to 256 (classic 16, FFT 64). Shift moves the envelope
by −36 to 36 semitones (default 0). Freeze holds the modulator envelope
after a delay in beats (0 to 1024), leaving the carrier free to change
notes. Allow time for the attack to develop. The FFT captures on a complete
analysis frame. Omit freeze for continuous tracking. Each command starts
fresh analysis. Snapshots store the settings only.

Classic alone adds no buffering delay. For FFT, boustro reserves the largest
window used anywhere in the score, less one server block. Expressions for
size reserve 4096 samples. Playback schedules audio early and WAV export
trims the same number of frames. The other voices, effects and recording
clock stay aligned. The vocoder mix changes with a 4 ms smoothing time.
When editing live, restart playback to reserve a larger window. Leave one
window between recording and an immediate backwards read of the end of
a take. A read that needs audio still in the alignment buffer reports an error.

### Spectral processing

Put one of these instructions in a grid cell or a section entry. Each updates
the current playhead without using up a beat. No effect return is required.
The examples assume one playhead in the sequence named `drums` and a playhead
with ID 1.

    spectral(mode: \envelope, source: \drums, amount: 0.65)
    spectral(\morph, source: 1, amount: 1/2)
    spectral(\freeze, after: 1/12, amount: 0.7)
    spectral(\memory, decay: 6, amount: 0.4)
    spectral(\off)

* **Envelope** applies the source's changing loudness in ten frequency
  regions to the current part. Try a sustained, harmonically rich sound
  under a chopped drum pattern.
* **Morph** moves the magnitudes of 50 complementary bands toward the source,
  preserving the carrier waveform within each band. Gain is capped at 6×.
  A silent carrier stays silent. Use two different parts to hear a change.
* **Freeze** holds a snapshot of 97 semitone-spaced band levels from A1 to
  A9. A stereo sine bank sustains the result even after the note ends.
  Place it immediately before a note. The default 1/12-beat capture delay
  lets the attack develop. Set `after: 0` for an already running analysis
  bank. For an immediate snapshot later, first prime it with
  `spectral(\memory, amount: 0)` on the same source.
* **Memory** uses the same pitches, tracking a separate fading peak for
  each. Successive notes accumulate into a chord. The release time defaults
  to four beats. Longer decay and dense material can build up considerable
  level, so start with a small amount.
* **Off** fades back to dry. The bank stays warm until the transport clears
  the audio group. A part leaving the arrangement switches off its processor.

Each command replaces the current settings. Source defaults to the current
part and accepts a playhead ID or a unique sequence name. Amount ranges
from 0 (dry) to 1 (fully processed, the default). Decay must be positive.
Both decay and after use beats and allow up to 1024. When several commands
address a part at one timestamp, the last wins.

The native SuperCollider graphs take stereo taps after gain. Sources remain
audible. Two parts can read one another without feedback. Ordinary effect
sends take the pre-spectral signal. Self-recording captures the processed
mix including returns. Saved snapshots restore settings only. Resuming or
seeking starts fresh analysis, so play from before a freeze to recreate it.

Playback and WAV export use the same causal filter bank. No FFT window or
block of delay is added to the dry path. Sample-offset cues place changes
inside a processing block. Freeze delay uses the difference between rounded
start and capture frames. The filters have attack and release times, and
mix changes use 6 ms smoothing to reduce clicks. Automatic playback selects
64 samples when the project contains spectral commands. Explicit block sizes
take precedence.

### Shared SuperCollider effects

Use **Effects → Add Tempo Delay…** to create a named stereo return, or **Effects → Import Effect SynthDef…** to load your own compiled graph. Each name identifies an independent processor. You can use the same SynthDef for multiple returns, feed one return from many playheads, or feed several returns from one playhead. There is no fixed slot count. The available private stereo buses, server nodes, memory and CPU set the practical limit.

For a dotted-eighth throw, name a delay return **dub**, then use these successive grid cells:

    fx(\dub, time: 3/4, decay: 1.5)
    send(\dub, 0.5)
    note(36, hold: 1/8, step: 1/2)
    send(\dub, 0)
    note(43)

Send levels are linear from 0 to 1, start at zero and follow part gain. Fade a feed over two beats with:

    send(\dub, to: 0, beats: 2)

An arrangement entry cell can apply several instructions in order on one beat, for example `strokes = 2; send(\smallHall, 0.26)`.

Closing a send preserves the processor's existing tail. The fx command changes shared parameters immediately. Both commands also work in arrangement entry cells. Returns run in parallel and sum into the main stereo mix. Pause or All Sound Off clears the live DSP buffers. Resume restores control values and send envelopes. Allow enough release tail in the WAV export to capture the last repeats.

The stock delay's **time** is in beats (up to four seconds of delay memory), and **decay** is the time in seconds for echoes to fall 60 dB. For custom effects, compile a persistent, fully wet stereo SynthDef that reads its input bus with In.ar and adds its signal to the output bus with Out.ar. The importer recognises inBus and outBus or asks for the actual control names. The graph's required UGens must be available to scsynth.

An authored project's optional effects array holds records like this:

    {"id":"dub", "synthDef":"boustroEcho", "file":"synthdefs/effects/boustroEcho.scsyndef",
     "input":"inBus", "output":"outBus",
     "controls":{"time":{"control":"delaySeconds","unit":"beats","min":0},
                 "decay":{"control":"decaySeconds","min":0}},
     "defaults":{"time":"3/4","decay":2}}

Control aliases, ranges and defaults belong to each instance. A beats control is converted to seconds at the song tempo. Raw controls pass through in SynthDef units. Save As copies the compiled effect assets into the portable project.

#### Included effect returns

Choose **Effects → Add…** for the processor and give each instance its own score name. These aliases are the suggested names. The three mono processors average left and right at the input and pan their processed output. The dry part keeps its original stereo placement.

| Suggested name | Processor | Score controls |
|---|---|---|
| body | Tuned Body, mono modal resonator | note (MIDI), structure, brightness, damping, pan, level |
| tape | Tape Damage, mono tape chew and loss | depth, rate, variance, speed, pan, level |
| metal | Metal Shift, mono frequency shifter | hz (signed frequency shift), pan, level |
| room | Shared Room, stereo FreeVerb2 | room, damp, lowcut (Hz), predelay (seconds) |
| crush | Parallel Drum Compressor, stereo-linked detector | threshold and makeup (dB), ratio, attack and release (seconds) |
| smash | Break Smash, stereo-linked limiter into soft saturation | crush (input drive, dB), crunch (saturation drive, dB), attack and release (seconds), tone (post-distortion low-pass, Hz), trim (wet output, dB) |
| spread | Pitch Spread, separate shifts per stereo channel | left and right (cents), dispersion (pitch ratio), timeDispersion (seconds) |
| hall | Long Hall, stereo JPverb | decay (seconds), size, damp, diffusion, depth, rate (Hz), low/mid/high (decay multipliers), lowcut/highcut (crossover Hz) |
| dub | Tempo Delay | time (beats), decay (seconds) |

For a tuned response, put these commands in successive cells. Close the send on the next beat to let the body ring on its own.

    fx(\body, note: 65, brightness: 0.7, pan: -0.2)
    send(\body, 0.7)
    note(53, step: 1, hits: 3)
    send(\body, 0)

Each Long Hall owns a reverb delay network. Multiple parts can feed the same hall to share both its space and processing cost. The private server allocates its delay storage before playback; its processor sleeps until the return is first addressed. Offline export runs the same SynthDef.

### Sampling the stereo mix

`recordAudio(\name, beats:4)` starts recording at the current beat and takes no grid time. Put it immediately before the notes to record, or use a separate playhead. The take contains the sounded stereo mix of boustro’s parts, their gain changes, effect returns and any sample replays. Microphone input and other scsynth clients are excluded. The capture window is measured in transport beats, including any silence in that window.

Any playhead can read the completed take by name. `replayAudio(\name)` plays it once at its original speed. `duration:` is a multiplier of the take length. `beats:` is an alternative absolute playback length. Alternatively, replayAudio(\name, speed:1.5) plays at 1.5 times the original speed in two-thirds of the original time. Choose one of speed, duration or beats. Each accepts a positive expression. Replay advances the playhead like a note. An enclosing flow can change when the next cell is visited. The whole take plays at the speed set by the requested duration, even across a flow return. Pitch follows speed.

| Cell (four-beat take) | Playback length | Playback speed | Pitch |
| --- | --- | --- | --- |
| `replayAudio(\name)` | 4 beats | 1× | Original |
| `replayAudio(\name, duration:1/2)` | 2 beats | 2× | Octave up |
| `replayAudio(\name, duration:2)` | 8 beats | ½× | Octave down |
| `replayAudio(\name, beats:3)` | 3 beats | 4/3× | Higher |

The playback uses the receiving part’s gain and sends. Recording the same name again replaces it for future readers. A replay that already started finishes its own take. A missing or unfinished take produces a cell error. Takes share approximately 64 seconds of stereo memory per session. Saving the score saves the instructions. Restarting, restoring a snapshot or seeking past the recorder requires performing the recording cell again to regenerate the audio. Offline export performs the score from the beginning, including when exporting a later selection.

### Shared harmony and diatonic chords

Use one cell per line. A conductor can write a named environment on the grid or in a section entry. Subscribe each pitched part once when it enters.

    harmony(\band, root:D3, mode:\dorian)
    followHarmony(\band)
    note(-1)
    chord(0, voices:4, step:2, hold:3/2)

The four chord tones are D3, F3, A3 and C4. A later harmony command changes subsequent notes on every subscriber. In the grid, give the conductor the lowest playhead ID to write before readers on the same beat. Section entries run before grid visits. Each name is independent. Existing holds and already scheduled strokes keep their pitches.

For a private scale use scale(\lydian, root:F3). The default local root is C4. Roots accept MIDI numbers, pitch names like Fs3 and Bb3, or a numeric expression. Use followHarmony(\off) to restore the instrument’s own tuning. Raw and variant controls pass through unchanged.

Degrees are integers starting at zero and wrap in both directions. In seven-note scales, 7 means one octave up. Chords stack alternate degrees from the requested degree, defaulting to three voices (1–16). Use a polyphonic voice for chords. Step, hold, hits, masks and semitone transposition work as for notes.

Scale names are major (ionian), dorian, phrygian, lydian, mixolydian, minor (aeolian or naturalMinor), locrian, harmonicMinor, melodicMinor (ascending form), majorPentatonic, minorPentatonic, wholeTone, octatonic (half step first) and chromatic.

### Chord voicings

In C major, chord(0, inversion:1) gives E4 G4 C5. Each positive step raises the lowest note an octave. Negative steps lower the highest note, so inversion:-1 gives G3 C4 E4. Signed integers from -128 to 128 are supported, including expressions such as inversion:t % 3 or inversion:rand(3).

After inversion, spread:1 distributes one extra octave across the stack, with the bass fixed and the top raised an octave. Use 0 to 8 additional octaves. Then drop:2 lowers the second voice from the top by an octave. For simultaneous drops use drop:[2,4]. Voice numbers start at 1 and refer to the stack before any drops.

    scale(\major, root:C4)
    chord(0, voices:4, step:2)
    chord(3, voices:4, voiceLead:true, step:2)
    chord(4, voices:4, drop:2, voiceLead:true, step:2)

voiceLead:true chooses the inversion and octave placement with the least total semitone movement from this playhead’s previous sounding chord. Voices pair from the bass upwards, comparing the common voice count when sizes change. An explicit inversion fixes the inversion and allows octave placement. The first chord uses its written position. Masked rests preserve the previous voicing. Each playhead remembers its own pitches through scale changes and snapshots.

## Composition tools

Under **File → Examples**, choose the topic listed below. Each study lasts four bars. Start at the beginning and follow the section names in the transport. Open Arrangement to inspect the entry commands.

| Topic | Study | Listen for |
| --- | --- | --- |
| Sampling | Splice | A recorded phrase plays backwards, breaks into reordered slices and finishes with a stutter. |
| Rhythm and patterns | Late Train | The kick stays straight while the hats and bass swing for two bars, then straighten out. |
| Rhythm and patterns | Turning Five | Five pitches reverse every other cycle against independent rhythm and accent patterns. |
| Modulation and effects | Slow Glass | A held chord opens and closes through a triangle filter sweep, then two smoother sine sweeps. |
| Harmony and interaction | Side Street | The major IV turns minor. A secondary dominant leads back to the tonic. |
| Harmony and interaction | Answer Line | A right-hand voice doubles the lead's strokes, then plays only in the gaps. |
| Routing and flows | Crossroads | A six-cell loop reverses direction, splits into opposing branches and returns accelerating. |
| Arrangement and composition | Second Story | An inherited theme rises, doubles its attacks and fades away. |
| Arrangement and composition | One Bell | Ten calls share one definition. Edit the function in the second row to change them all. |
| Rhythm and patterns | Loaded Dice | Weighted choices give way to a stepwise walk and a Markov chain. The seeds make each run repeatable. |

Open **File → Examples → Arrangement and composition → Glass Relay** and play from the beginning. The melody travels around six cells, an answer follows its onsets, and a second pair of hands chops the first four beats of the mix. The four sections reuse the same material. The examples below use one instruction per grid cell. Times are in beats unless stated otherwise.

### 1. Tape fragments

~~~supercollider
recordAudio(\break,4)
wait(4)
replayAudio(\break,slice:3,slices:16)
replayAudio(\break,from:1/4,to:1/2,speed:-0.75)
replayAudio(\break,slice:7,slices:16,hits:5,step:1/2)
chop(\break,8,[0,1,2,2,5,4,7,6],1/4)
~~~

Slice indices start at zero. Use 1–4096 equal slices or a normalized half-open range within 0–1. Negative speed reverses the selected audio. The reverse flag toggles direction, so two reversals cancel. Speed and duration refer to the selection. Choose one of speed, duration, beats or step. Hits divide the total replay time into equal repetitions. For chop, step is the length of **each** ordered slice. A replay or chop can have up to 256 strokes. Sample rates change pitch with speed. PCM remains in the running server. Start from the recording cell after reopening a score or snapshot.

### 2. Shared grooves

~~~supercollider
groove(\tilt,swing:0.58,division:1/4)
useGroove(\tilt,amount:0.7)
groove(\drag,offsets:[0,0.012,-0.004,0.018],division:1/4)
groove(\borrowed,phrase:p,division:1/4)
useGroove(\off)
~~~

Define the groove once before the parts that use it. Swing is the first division's share of a pair, with 0.5 straight. Offsets are in beats. For a captured phrase, the first stroke nearest each division supplies its displacement. Empty divisions start at zero. Negative offsets shift the whole template later until its earliest displacement is zero. Keep the range below one division. Amount runs from 0 to 1. The engine interpolates between positions and displaces note attacks and releases, including ratchets. Tape starts move while tape durations stay fixed. The written grid clock stays in place.

### 3. Patterns

~~~supercollider
p = pattern([0,2,4,7]).rotate(1).every(4,\reverse)
r = pattern([1/4,1/4,1/2]).palindrome()
note(p.next(),step:r.next())
~~~

Each next call advances the stored cursor. Keep initialisation outside the repeating path. Positive rotation moves values left. Additional transforms include .reverse(), .shuffle(), .stutter(3) and .every(2,\shuffle). Every counts complete cycles starting at one. Palindromes omit repeated endpoints. The maximum length is 1024 values.

### 4. Beat modulation

~~~supercollider
mod(\glow,sine(period:8))
mod(\drift,smoothRandom(period:2,seed:21))
mod(\rise,triangle(4))
modulate(\cutoff,\glow,min:400,max:3200)
note(0,pan:drift*2-1,hold:4,step:4)
unmod(\cutoff)
~~~

Named waves are shared and return 0–1 at the beat of evaluation. Sine and triangle start at zero. Expressions in a note, send, effect or sample command read the current value once. For a held gated or persistent instrument, modulate sends consecutive linear ramps to SuperCollider. Segments last the longer of 1/32 of the period and 1/16 beat. Use a period of at least 1/4 beat. Unmod finishes the current segment. A new ramp replaces modulation on that control.

### 5. Harmony

~~~supercollider
scale(\major,root:C4)
chord(\Imaj7,pedal:36,common:true)
chord(\ivMinor)
chord(\bVIImaj7)
chord(\VofV)
chord(\V9b9)
q = p.reharmonise(\vi7,amount:0.8)
play(q)
~~~

Use Roman functions with a seven-note scale. Uppercase implies major, lowercase minor. Prefix b or s changes the root by a semitone. Qualities include maj, min, Minor, dim, aug, sus2 and sus4. Extensions 7, 9, 11 and 13 stack above the triad. Alter an existing tone with b5, s5, b9, s9, s11 or b13. The symbol sets the voice count. Pedal adds a fixed MIDI pitch before transposition. Common prioritises shared pitches before minimising motion. Use transpose(1,{note(0)}) for a chromatic passing tone. The expression attract(63,\I,amount:0.5) returns a **MIDI** number halfway towards the nearest chord tone. Use it with MIDI-valued parameters. Reharmonise applies that pull to a captured phrase, leaving raw and variant events unchanged.

### 6. Relationships

~~~supercollider
when(\drums,\onset,{note(triggerDegree+7,amp:triggerAmp,hold:triggerHold)})
wait(8)
follow(\melody,pitch:true,rhythm:false,transpose:7)
note(0,step:1/2)
follow(\off)
playWhenSilent(\bass,{note(0)})
~~~

Identify a source by sequence name or integer playhead ID. A listener stays active while its playhead runs. A wait keeps it alive. Each source event, including each chord tone, generates one response after all heads have run for that beat. Immediate replies do not trigger a second generation. A new listener replaces the previous one. With rhythm enabled, follow copies the source duration and optionally its degree. With rhythm disabled it borrows the last degree on the follower's own note clock. Transposition is in semitones.

Read last(\bass,\hold), last(\snare,\amp,default:0), density(\drums,beats:4) or silent(\bass) in expressions. Density counts audible onsets per beat in the retained window. Silence uses written holds, excluding release tails. Reads see events already published in playhead order.

### 7. Paths and split flows

~~~supercollider
flow(world.cell(0,2),path:[\right,\right,\down,\left],cells:4,beats:2,transpose:12)
splitFlow([\left,\right],beats:4,cells:8,collision:\swap)
~~~

A path cycles through directions, one outgoing step per cell visit. Without an explicit start it enters the neighbouring cell in the first direction. A cell limit stops further visits until the timed return. Reverse flips the direction and reverses a path's order. The launch address stays fixed. A split launches up to eight branches from a main head, each with a separate copy of its local state and the same audio part. The caller resumes after the specified time. For simultaneous arrivals at a cell, pass keeps both, swap exchanges headings, locals exchanges variables and merge keeps the first branch. These are temporary branches rather than independent instrument channels.

### 8. Section development

~~~supercollider
section(\Return,inherit:\Open,transpose:2,density:1.3)
evolve(over:32,brightness:[0,1],complexity:[1,0])
~~~

Use section in an arrangement entry. It runs the named parent scene's shared entry for this part, then applies a semitone shift and density to the current part. Membership still comes from the arrangement. One inheritance level is supported. Density 0–4 applies to note and phrase onset groups, preserving chords. A fractional part is the probability of one extra onset. Evolution variables are shared linear values, sampled by expressions such as set(cutoff:400+brightness*2000). They hold at the target until the next section. Omit over to use the remaining section duration. Outside an arrangement supply over.

### 9. Project functions

~~~supercollider
def acid(n,length,strength) { note(n,step:length,amp:strength) }
acid(36,1/4,0.15)
~~~

A definition occupies one grid cell and is available throughout the project, even before a playhead visits it. Each body contains one instruction. Arguments can be positional or named. Parameters are local to the invocation. Calls can nest up to 16 levels. Recursive calls are rejected. Use at most 128 unique definitions and 32 parameters per function.

### 10. Written phrases

~~~supercollider
def riff = phrase([0,36],[3/2,43,accent:0.7],[2,[41,48],hold:1/2],beats:4,amp:0.12)
play(riff)
play(riff,beats:16)
play(riff.transpose(5))
play(riff.mirror(axis:\x))
p = phrase([0,t%7],[1/2,4],beats:1)
play(riff.without(3/2))
play(riff.with([0,38],[2,hits:3,step:1/2],[3,46]))
def fill = riff.with([3,46]).transpose(5)
play(fill)
~~~

Each event gives its beat within the phrase, its pitch, then any named note parameters. An array of pitches is a chord. Events can be in any order and can overlap. Gaps are silent. Beats sets the length. Parameters after the events apply to every event that has no value of its own. Column sets the column width for slicing and mirroring, and defaults to the project tick. The length must be a whole number of columns.

A definition with an equals sign names a constant phrase for the whole project, even before a playhead visits it. A phrase built inside another cell can use expressions, read once when the cell runs. A variable with the same name takes priority on its own playhead.

When the notes fall on equal steps, write the phrase with steps instead of numbering each beat.

~~~supercollider
def pulse = steps([38,_,38,_,45,_,[38,41],_],step:1/2,amp:[0.1,0.06],hold:1/8)
play(pulse,beats:16)
def roll = steps([60,60,67],step:1/4,hits:[_,3,_])
~~~

An underscore is a rest and an array of pitches is a chord. Step gives the length of every step, so eight steps of 1/2 make a four-beat phrase. Any other parameter takes one value for the whole phrase, or a list that gives each note the next value and starts again when it runs out. Rests do not use up a value. An underscore in the list leaves that note on its default. A list cannot be longer than the number of notes. With hits, strokes are spread over the step, and a list inside the list gives one value per stroke, as in amp:[[0.1,0.05],0.08]. The result is an ordinary phrase, so everything below applies to it. Mirror reverses whole steps, so the notes stay on the beat, unless you give a column. Slicing and interleaving still count in columns. A score that already defines its own steps function keeps using that function.

The part that plays a phrase supplies its instrument, defaults and scale. An event's own value comes first, then the phrase's shared value, then the part's set value, then the instrument's default. A phrase with one lane uses the part's own voice, so a persistent instrument can slide into it from a note. Several lanes, for example from interleaveY, use separate voices, as captured phrases do. Hits spread over the event's step, and strokes at or past the phrase end are dropped.

Playing a phrase counts as one timed step for flowStep and masks. With beats, play loops the phrase and cuts it off to fill exactly that length. All its notes are read when it starts, so edits are heard the next time it plays. The transpose method returns a new phrase shifted in semitones. Raw and variant instruments keep their written values. Both work on captured phrases too.

Use without and with to vary a phrase without writing it out again. Both return a new phrase and leave the original alone. The without method drops the notes on the beats it lists. The with method takes events in the same form as phrase, and applies them in order. On a beat that already has a note, it changes only the values given, so [2,hits:3] keeps the pitch. A new pitch replaces the whole beat, chord included. On an empty beat it adds a note, which needs a pitch and takes the phrase's shared values. Beats must match exactly, and a beat with nothing to drop or change is an error. A pitch given after transpose is the pitch you hear. The without method also works on captured phrases. The with method needs a written one, and can only add notes to a phrase with one lane.

A definition can also name a variation of another named phrase, or combine several, as in def pair = [riff,fill].interleaveX(strip:16). It can use without, with, transpose, duplicate, sliceX, sliceY, interleaveX, interleaveY, mirror and repeat, with constant arguments. Methods that depend on the playing part or on chance, such as reharmonise and randomise, belong in the cell that plays the phrase. Definitions can be in any order. Editing a phrase also changes every variation of it, from the next time each one plays. An edit that would break a variation is refused and names it. Variations can build on each other up to 16 deep.

In an arrangement entry, use play(riff,beats:sectionLength). It starts on the section downbeat and replaces the part's active flows and queued notes, as a flow does. When it ends, the part resumes its pending grid cell. Put settings such as set and use before play, because the phrase reads them when it starts. If the next section leaves the part out, or gives it a new play or flow, the remaining notes are cancelled.

A phrase holds up to 1,024 events, and a score up to 1,024 named phrases.

In the editor, a phrase cell shows its name, note count and length. A named variation shows its name and how it is made. The commands in the Phrase menu that inspect, audition, save and export accept a selected phrase cell. Convert Row to Phrase writes a row of constant note, rest and wait cells as one definition, using steps when that is shorter.

### 11. Named places

~~~supercollider
fill: note(4,step:1/2)
flow(fill,4)
flow(fill,\down,4,curve:\accelerate)
fill.set(\degree,7)
~~~

A name and a colon before a cell's instruction name that place in the grid. The name takes no time, belongs to the cell rather than the instruction, and works throughout the project before any playhead visits it. A name alone, as in fill:, marks an empty cell. Use a name wherever a cell address is accepted: as the start of a flow or split flow, or to set, replace, get or transpose the cell. Rewriting a cell during playback keeps its name.

Names are unique, and cannot repeat the name of a phrase, function, region or sequence. A variable with the same name takes priority on its own playhead. A definition cell cannot be named, and names are not available in arrangement entries, although entries can use them. An edit to a cell replaces its name with the one in the new text, so moving the text moves the place. Removing a name that is still used is allowed. A part that then reaches a flow to it stops with an error. A copied sequence does not copy the names inside it.

A flow without a length, as in flow(fill) or flow(fill,\down), plays the passage once. It returns when it reaches an empty cell, when it comes back to its starting cell, or after its cell limit, and stop() inside it returns at once. Inside a timed flow it still returns with the outer flow. It takes no curve, because a curve needs a length. Split flows always need a length.

A jump, as in jump(fill) or jump(fill,\down), moves the playhead to a place for good. It takes no time and keeps the playhead's direction unless it gives one. Inside a flow it moves the detour, and the flow still returns on time. As a section entry it moves the part on the downbeat.

Flow heads right unless you give a direction. With two plain values the second is the length, as in flow(fill,4) or flow(world.cell(0,2),4). To head another way on every visit, name an arrow cell.

### 12. Structured randomness

~~~supercollider
note(choose([0,2,4,7],weights:[5,2,3,1],avoidRepeat:true))
note(walk(min:0,max:7,start:3,step:1,seed:17))
note(markov(\tune,transitions:[[0,2,4],[2,4,7],[4,0,7],[7,0]]))
~~~

Choose accepts nonnegative weights and requires at least one eligible positive weight. Walk takes one bounded step on each call. A Markov row starts with its current state followed by possible next states. Repeating a destination increases its weight. Every destination must have a row. The first call transitions from start or the first row's state. A seed creates a reproducible stream. Without it the playhead supplies randomness. Use name to share state across cells on a playhead. Unnamed choose and walk use the cell coordinates.
