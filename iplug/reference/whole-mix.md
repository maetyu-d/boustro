# Native recovery comparison

Muted macOS arm64 private server, 48 kHz stereo float32, fixed test seed 174923. Each row includes the one-second scheduled tail. Both reconstructions were byte-identical to their uninterrupted reference with zero reported late sends. Server and disk columns give the resume frame. The disk run launches a fresh application process with the last pre-crash checkpoint. The reconstructed score excludes downtime and muted replay.

| Score | Total frames | Server | Disk | Reference SHA-256 |
|---|---:|---:|---:|---|
| Late Train | 459429 | 295849 | 255362 | bf44493ebd23d44d3d05b9abdcf8f2951541a55d4967295d43cbedf11766373b |
| Echo fixture | 508800 | 349608 | 256553 | 92a5bc766e7baecf7f6a1d1f6bc1f7d3e551c5e94f183194152d289c68501212 |
| Copper Return | 4054957 | 2009472 | 1938558 | 30801b1efde16ade8bd1f5ceb3f2d37ed5a5df127cd52fdcf8edfc76eba54e82 |

Late Train was checked before replacing the delay module and has no delay return. The echo fixture and Copper Return were checked with the updated module. The actual crash frame varies with timer and server callback alignment.

```sh
python3 -Bu iplug/check_whole_mix.py study-02-late-train
BOUSTRO_CRASH_AT=7.24 python3 -Bu iplug/check_whole_mix.py echo
BOUSTRO_CRASH_AT=41.8 python3 -Bu iplug/check_whole_mix.py copper-return
bash iplug/check_plugin_state.sh
```

## Bundled third-party adapter pass

The updated native build passed all 112 individual comparisons across sixteen stateful processors and seven block sizes. The mixed test required saved records and positive restoration acknowledgements for each new processor, two AnalogDegrade instances and the imported stereo tank. Both comparisons included the scheduled tail.

| Score | Frames | Server resume | Disk resume | SHA-256 of uninterrupted stereo float32 |
|---|---:|---:|---:|---|
| Mixed processor fixture | 508800 | 301481 | 255240 | 5f081bcbde6ee737c27031bc6bb9bb880f517a19c81449e0c45fccd5f2fc8b20 |
| Late Train | 459429 | 294805 | 255411 | bf44493ebd23d44d3d05b9abdcf8f2951541a55d4967295d43cbedf11766373b |

All four reconstructions were byte-identical. A deliberately changed module fingerprint was rejected. These checks cover the private Apple Silicon build at 48 kHz. They do not exercise a physical restart or a shared server.

```sh
bash iplug/check_daisy.sh
bash iplug/check_sc3.sh
bash iplug/check_imported.sh
python3 -Bu iplug/check_whole_mix.py study-02-late-train
```

## Live revisions

Run `python3 -Bu iplug/check_whole_mix.py grid-history history`. The first pass makes edits through the app during playback and kills its dedicated server with an unfinished draft in the editor. The reference plays the recorded revision boundaries continuously from frame zero. Both the recovered server and a fresh app launch must match that reference including the actual live audio captured before the interruption. The test also checks that the unfinished draft remains in the original app.

| Score | Live changes at frames | Frames compared | Server resume | Disk resume |
|---|---|---:|---:|---:|
| First Steps | 54786, 150738, 246724 | 480000 | 295329 | 248457 |
| Late Train | 55053, 151691 | 459429 | 295334 | 153776 |

The First Steps check spans ten seconds of rolling playback. Late Train includes the full song and its scheduled decay. Both recovery modes produced zero differing stereo frames and zero reported late sends. The tests cover accepted edits on a continuous private graph. They exclude hardware downtime, physical reboot, pending revisions and graph swaps.

### Recording layout changes

First Steps completed two 26-second private-server tests, with two live server changes per test. The first edit inserted a recorder. The second appended either another recorder or an FFT instruction without changing the first recorder's timing. Readback matched the uploaded network-order float32 audio in both tests. The expanded bank preserved three takes in six slots. The fixed-size bank preserved three takes in four slots. Both tests reported zero late sends. The expanded-bank test checked new slots for silence and existing material for nonzero samples.

```sh
python3 -Bu iplug/check_restoration.py
```

### Structural edits on a private server

```sh
python3 -Bu iplug/check_whole_mix.py structural-history structural-grid-history duplicate-grid-history
```

The first two tests move an existing playhead in Late Train and First Steps. The third adds a second playhead in the second eight-beat window of First Steps. It checks that the snapshot records an actual group rebuild and that playback completes without server errors. All three compare the original live prefix and the recovered suffix against an uninterrupted replay using the recorded edit frames.

The duplicate run changed cells at frames 53,200 and 149,419, then rebuilt groups at frame 245,319. The fresh application recovered at frame 246,773 and the private server recovered at 294,305. Both comparisons matched all 480,000 stereo frames. The comparison probe retains its recording cursor across group resets in the same server.

Recovery regenerates the graph from authored data. A private reset reinstalls the warm-up mute and processing group in the reset bundle. The scheduler checks the ordered playhead IDs even in windows that omit group creation. These checks exclude server swaps, outgoing tails on another server, changed plug-in definitions and actual machine reboots.

### Private effect handoff and recovery

```sh
python3 -Bu iplug/check_whole_mix.py handoff
python3 -Bu iplug/check_restoration.py
```

The handoff test replaces the hall with an echo during First Reverb. A second snare enters the echo at score frame 288,000. The test saves during the decay, ends the replacement process and checks automatic recovery and a separate application launch against an uninterrupted echo reference. It uses the handoff frame as the sample origin. No offsets are fitted to the captured audio.

| Event | Score frame | Frame since replacement |
| --- | ---: | ---: |
| Replacement enabled | 185,675 | 0 |
| Snare | 288,000 | 102,325 |
| Disk checkpoint | 295,832 | 110,157 |
| Private server loss | 321,004 | 135,329 |

Both comparisons matched 480,000 stereo float32 frames, including the live prefix. Warm-up stayed muted. The reference covers the replacement server only. The test excludes downtime and physical audio-device output.

The separate tail-crash test leaves a long hall ringing on the outgoing server, switches to an echo and exits the echo process before the next snare. It checks for unexpected sound on the new graph, clears the tail meters after recovery, checks fresh stereo energy on the original hall and checks the echo graph plays the next hit. The tail-pause test suspends playback and measures the resumed hall.

A real application exit or device reboot can end all outgoing servers. Their decays are not embedded in the active graph's snapshot. Recording-bank transfers and shared servers are outside the sample comparison.

### Cold start after all audio hosts exit

The handoff test now measures the original outgoing hall independently of the replacement echo. Each render runs in its own application process with a temporary recovery directory. The disk run rebuilds both private servers. The test compares interleaved float32 stereo data without time or gain adjustment.

| Measurement | Result |
| --- | --- |
| Replacement starts | Score frame 214,812 |
| Saved position | Score frame 295,415 |
| First complete outgoing block | Score frame 295,424 at block size 64 |
| Outgoing hall before that block | Peak 0 |
| Outgoing hall after that block | 184,576 stereo frames identical to the live tail |
| Echo after active server loss | 480,000 stereo frames identical including the live prefix |
| Echo after fresh application launch | 480,000 stereo frames identical including the live prefix |

The first score, its seed, and its block size are saved for the outgoing return. Cold restoration needs real-time muted replay up to the cut. This test covers one outgoing graph without intervening earlier edits. It does not establish exact hardware output across a reboot, arbitrary overlap between several retired graphs, or third-party state outside the tested adapters.

### Verified bank handoffs

The earlier scheduler waited for a stable interval, checked source identities through the proposed cut, and verified the replacement buffer contents before publishing a private transfer. Local private servers use a temporary stereo float32 WAV for each buffer. Snapshot data remains in OSC network order. Where the paused transfer is unavailable, an edit that cannot obtain a stable interval within 30 seconds leaves the current performance running. Shared servers use OSC transport.

The expanded bank test checks silent new slots, nonzero retained audio, and the matching source data. The app saves the initial bank separately so the next process can read it back through OSC before replaying later recording commands. This verifies the bank bytes at the handoff. It does not compare every later sample of the mixed recording score.

### Overlapping returns and continuous recording

Run `python3 -Bu iplug/check_restoration.py` with the native bundle installed in dist. The chain cases move a playhead, change the hall twice, then require independent energy on two outgoing servers during playback and after cold reconstruction. Both runs reported zero late sends. These probes check presence. The separate comparison below checks samples.

The continuous bank cases record back-to-back seven-beat takes while expanding four slots to six. The earlier implementation held the transport at a block boundary to transfer the buffers. This can introduce an audible pause. One measured cut retained 30,825 stereo frames and continued for 163,022 frames. The test compares the completed take byte for byte across processes, checks for nonzero continuation and verifies all six slots. The exact split varies with the scheduled edit. Timeline unit tests cover edits at either edge of a capture and continuation across scheduling windows.

### Continuous recording and combined returns

Two consecutive private-server tests switched from four to six recording slots with no transport holds, 520 meter messages in 26 seconds and zero late sends. One take split at 65,882 frames and continued for 127,965 frames. The next split at 69,876 and continued for 123,971. Fresh processes verified all six buffers and matched the completed take byte for byte. Earlier runs showed intermittent server startup and meter shortfalls. Keep the Mac awake and retain the meter threshold. A meter count alone cannot establish hardware output continuity.

The live chain test in `check_overlap.py` compared both outgoing halls with their cold reconstructions, aligned to the saved score frame and processing block. Both individual returns and their float32 sum were identical for 48,000 stereo frames. This is a digital bus comparison before the hardware mixer.

The offline test in `check_bank_offline.py` compared 192,000 frames of continuous stereo recording and 144,000 frames of two overlapping hall returns after a muted replay. Keep both hall constructors in the same order even when isolating one return. NHHall draws from the server random stream on construction.

### Shared, short and latency-changing transfers

The native scheduler now stages a replacement partition on the same local server for shared playback. SuperCollider's copy generator accepts frame counts for stereo buffers. The offline test compares 192,000 stereo frames against uninterrupted recording. Both the shared copy and the private file transfer matched exactly.

The shared live checks exercise a 16-to-32-slot expansion with one-beat recordings, an outgoing diffuse hall, and a 2,048-point vocoder at block size 64 changing latency in both directions between zero and 1,984 samples. Each test requires zero holds, zero late sends and a nonzero prefix matching the original recording. The test client checks its own group and four sentinel samples before and after each run. Shutdown suspends the retiring group until scheduled bundles have drained, then frees its nodes. The harness also inspects the server log for failed commands.

On private playback the 32-slot restart test recovered all slots and compared the complete 27,692-frame take spanning the edit. The hall and falling-latency cases each recovered eight slots and matched 166,153-frame takes. These tests verify the captured data and transport behavior. They do not measure analog output, an abrupt failure during the copy, or every generated arrangement.

### Rolling bank growth and interrupted copies

The growth case starts with a single recording and a long note. Shorter notes in later windows demand four recording slots per side. Playback grew from two physical buffers to five and then eight. The test reads six added buffers through independent OSC requests and checks each for nonzero samples. A fresh process reconstructed 166,154 stereo frames from those six slots byte for byte. Both snapshot modes also restored the five slots held at an earlier save point and continued to eight. The shared-server version verified that the second client's test group and samples survived.

The interrupted-transfer test terminates the dedicated private replacement after its recording cut and before the worker uploads the earlier frames. Playback has to detect the loss independently. In one run, the worker collected 42,754 prefix frames and playback continued for 151,093 frames. A fresh launch verified all eight buffers and the completed 193,847-frame recording. Both runs reported zero late sends. Reconstructing the DSP takes time and this test does not establish uninterrupted hardware output through a crash. The procedure requires the old server to survive until the source read completes.

Run the cases with `python3 -Bu iplug/check_restoration.py` and `python3 -Bu iplug/check_shared.py --grow-bank --short-bank`.

### Long finite recording sequences

Run from the repository root after building the native bundle.

```sh
"dist/boustro Native.app/Contents/MacOS/boustro" --check --finite-bank --test-import "$PWD/examples/synthdefs/boustroTone.scsyndef"
```

This constructs 600 recording events, checks the live plan's writer count and final take identity, then compares the complete WAV data with a render containing only the audible take. One slot suffices. A second run stretches an earlier recording across six later writes. The live plan needs two slots and the 48 kHz / 24-bit offline output matches a two-take reference. This checks live plan construction and offline audio, without measuring hardware playback.

Finite scores retain the old one-slot-per-take layout when it fits. Beyond that threshold the compiler reserves space through the final replay or delayed write plus three processing blocks. Warm replay then regenerates historical recordings because the saved slots contain only the latest audio. Non-deterministic input may differ during regeneration. Rolling grids have a separate allocator.

### Dense rolling recording windows

The same --finite-bank check also constructs four consecutive eight-beat windows with 600 captures each. It verifies that the sixth capture stays protected while its two-beat replay overlaps later writes. The four windows use eight physical slots. The first window is also rendered offline using the rolling allocator. Its 48 kHz, 24-bit WAV data matches an isolated take and differs from dry output. This is a scheduling and rendering stress test using synthetic native events. It does not measure device throughput at this density.

The separate shared-server tests (python3 iplug/check_shared.py --latency-bank --falling-bank) verified 175,060 prefix frames going from zero to 1,984 samples of latency and 83,042 on the reverse transition. Both runs reported zero holds and late sends, an intact second client and no residual playback group. Prefix lengths vary with the cut.

### Real-time dense recording verification

```sh
"dist/boustro Native.app/Contents/MacOS/boustro" --check --finite-bank --test-meter --test-import "$PWD/examples/synthdefs/boustroTone.scsyndef"
python3 -Bu iplug/check_shared.py --finite-bank
```

The meter variant also plays all four windows through the live transport with a muted output monitor. At 750 ms into each window an independent socket reads the sixth take while its stretched replay is active. The check excludes the sink frame and compares all 188 stereo frames against the first nonzero take. The 32-second runs at 48 kHz with 64-sample processing blocks yielded 641 meter reports each, 4,813 private and 4,815 shared node starts, zero late sends and zero reported drops. The shared fixture preserved the spectator group and sentinel buffer and released the test group. These are server readbacks and scheduling measurements. They do not capture the physical device output or individually verify every take.

### Private recording handoff after loss of both servers

The first four scenarios in check_restoration.py compare the scheduled private WAVs with the stopped source, then repeat with the dedicated outgoing and replacement processes both interrupted 25 ms after the cut. The transfer worker waits until 300 ms after the cut in these fault tests. Direct fallback reads are disabled in both test modes. The dual failure case requires the outgoing process to be dead before accepting the file. Each pair includes a fresh app process.

At frame 609231 the timed files contained 193846 and 27693 recorded frames. The partial take continued for another 166154 frames. All eight buffers matched on reopen with zero reported late sends. This verifies post-write recovery with the app still alive and a zero-latency graph. It does not cover failure before the scheduled writes finish, loss of the application mid-transfer or uninterrupted sound while the server is offline.

### Shared imported effects

Run `python3 -Bu iplug/check_shared.py --custom-return --wet-bank`. The first fixture gives a temporary copy of the bundled echo a unique SynthDef name and two custom controls, srcIn and destFX. An independent OSC connection queries both controls on the running node. The second fixture changes a recording bank with an active reverb return. Both check spectator resources and final group cleanup. The C++ shared tests also exercise reversed ports on separate instances and reject invalid stereo routing.

### Constrained shared buffer partitions

Run `python3 -Bu iplug/check_shared.py --tiny-bank` separately. It launches a server with 256 total buffers and checks the negotiated limit of four for the playback client. A repeating score records for a quarter beat, advances with half-beat notes and stretches a completed recording. After ten seconds the active window contained 11 captures and four replays in four slots. The server produced stereo meter activity with no late sends, kept the spectator group and buffer intact, and released the playback group. The finite allocator test also checks that overlapping reads require two slots and reject a one-slot budget.

### Active replay through a latency change

Run `python3 -Bu iplug/check_shared.py --replay-swap`. The grid records two beats and stretches them to 20 beats. An edit adds 1,984 frames of FFT latency. A separate client asks the replacement synth for its elapsed frame and physical buffer, checks them against the scheduled cut and negotiated partition, and checks that no hold or late send occurred. The test run resumed at elapsed frame 222247 and preserved the spectator group and buffer.

The eight replay cases in `check_bank_offline.py` compare the original replay SynthDef with a suspension and continuation at frame 48000 after a launch at frame 147. They check forward and reversed slices at four ratios, compare the requested interval byte for byte and check numerical silence afterward, allowing either sign of floating-point zero. The live waveform check below also compares the stereo signal at the server output, before the mute. Physical speaker output is outside this measurement.


### Live stereo alignment through a shared-server swap

Run `python3 -Bu iplug/check_shared.py --replay-swap --reverse-swap` against the isolated test server. The monitor sends the stereo signal before muting to a test bus. A second client records that signal and checks its own sentinel resources after playback. The reference uses the actual source recording and original uninterrupted replay SynthDef. The test independently locates 256-frame excerpts half a second before and after the cut, requires equal offsets, then compares the entire intervening second byte for byte.

Before alignment the replacement played 22 and 32 samples early in two runs. The shared transport now measures the block offset at startup and at long replay launches, chooses the corresponding score frame for the cut, and timestamps the group toggles inside the intended block. Two pairs of runs adding and removing 1984 frames of latency each matched 48000 stereo frames per transition at 48 kHz and block size 64. No conclusion about independent hardware clocks or private server replacements follows from this test.

### Private server output on the Core Audio timeline

Run `python3 -Bu iplug/check_private_replay.py` on macOS with the native bundle and its frame-clock server. The test adds and removes FFT processing during a stretched replay for automatic, 64 and 128 sample settings. The dedicated test monitor copies each mix to a private bus. The driver feeds that bus through the same output delay used for normal playback, records the result into a bounded test buffer, and mutes hardware output. The check sums the two streams at their reported device sample times without waveform-based alignment. It compares the result to an offline replay of the recorded take and independently verifies the corrected start frame.

Before alignment the two processes were five frames early and 26 frames late in two runs. With the corrected driver all six transitions matched 32,000 stereo frames each. The observed output delays were 57 and 0 frames on automatic, 56 and 40 at block 64, and 100 and 112 at block 128. The delay depends on the specific callback. Shared-server rechecks matched 48,000 frames in each direction. The concurrent two-server failure and subsequent cold recording-bank checks also passed.

This measures the output buffer on a common live Core Audio device. It does not measure physical speakers, device changes or independent hardware clocks. The runner repeats each transition after a pause and after an app relaunch that retains the audio host. It checks that the inherited host resumes at the parked frame. The 32,000-frame comparison surrounds the later FFT edit and excludes the intentional pause. All six pause cases and all six relaunch cases have produced exact matches. One 128-sample FFT removal failed during relaunch with a missing sample or invalid chop order. Two immediate repeats matched. Keep this failure open until its cause is isolated.

### Shared replay timing at different processing block sizes

Run `BOUSTRO_SHARED_TEST_BLOCK=32 python3 -Bu iplug/check_shared.py --replay-swap --reverse-swap` and repeat with 64, 128 and 256. The runner uses an isolated scsynth, preserves a second client's buffer and group, and checks the negotiated latency and the 48,000 stereo frames around each cut. It rejects a change in alignment before comparing the waveform.

A 32-frame shift occurred twice when removing FFT latency at block size 32. An initial correction using only the block phase failed again during concurrent testing. A persistent SuperCollider reader now counts processed frames modulo 65,536. Long shared replays query that counter about twice per second using a timestamped ramp. The handoff adjusts the timestamp for both graphs while retaining the replay's elapsed sample count. This assumes the relative clock error changes by less than 32,768 samples between readings and that the server keeps processing. All eight transitions matched during a run with concurrent score and offline checks. The 32-sample FFT removal used a 13-frame correction. This test compares the active replay across one cut per run. It does not cover a hardware clock change or a server reboot during the cut.

### Replacing active recorders

The planner budgets the initial staging interval from populated source slots. It only defers active writes that the incoming layout retains. Newly allocated destinations start silent. A staging retry clears the destinations written by the previous attempt. Private transfers read back the complete destination bank, including silent slots.

The --retire-bank cases in check_restoration.py and check_shared.py replace a running seven-beat take with a new recorder while introducing FFT latency. They require an active outgoing writer at the cut, zero matching source slots, no recording hold and no late sends. The shared test reads the new slots before launch and checks isolation of another client. The separate --short-bank test forces a split inside a one-beat take and verifies the completed recording again after disk recovery.

### Simultaneous replay and server-side switching

Set `BOUSTRO_DUAL_REPLAY=1` when running both shared replay cases to record two separate two-beat takes at the same sample. The second playhead reads its own buffer backwards over 16 times the recorded duration while the first reads forwards over 20 times the duration. Both buffers must match before computing the reference mix. The shared test requires the counter gate to be armed. Run the private equivalent from iplug with `python3 -Bu -c 'from check_private_replay import check; check(False,64,dual=True); check(True,64,dual=True)'`.

Wall-clock phase correction alone occasionally slipped a block. The shared server now runs a timing group ahead of the two playback groups. The gate reads the counter from the client's scratch bus, accounts for the one-block control delay and switches each group at its latency-adjusted block. The root IDs are multiples of 128 for exact float representation in Pause.kr. Transfers without a usable counter measurement, a sufficiently long recording or replay, or enough scheduling lead still use timed OSC. Private hosts use the device clock.

Both shared directions matched the mixed reference over 48,000 stereo frames per transition at 32, 64, 128 and 256 samples. Single-replay cases at 32 samples and constrained-bank cleanup also passed. These checks cover two simultaneous replay streams through a single edit, with the hardware feed muted.

### Shared counter with outgoing effects

Run `BOUSTRO_WET_REPLAY=1 python3 -Bu iplug/check_shared.py --replay-swap --reverse-swap` with BOUSTRO_SHARED_TEST_BLOCK set to 32, 64, 128 or 256. The fixture imports a two-tap delay with returns 4,096 and 8,192 samples after each input. A client-local subgroup keeps the dry lanes and spectral inputs in their original order. The gate pauses that subgroup at the musical cut. The alignment delay and returns drain while the replacement starts at the latency-adjusted frame.

The eight transitions matched the independently computed two-graph sum over 384,000 stereo frames. The peak difference from one uninterrupted effect was 1.862645149230957e-09. During overlap the two graphs group float additions differently. The test checks exact bytes for the split sum and a separate error bound for the uninterrupted mix.

The --wet-bank, --latency-bank and --falling-bank recording cases require an armed gate, byte-verified prefixes, no holds, no late sends and survival of a second client. Prefix verification alone does not prove waveform continuity across the remainder of a recording.

### Whole recording across a live edit

Run `BOUSTRO_CAPTURE_REPLAY=1 BOUSTRO_DUAL_REPLAY=1 python3 -Bu iplug/check_shared.py --replay-swap --reverse-swap`. Select 32, 64, 128 or 256 with BOUSTRO_SHARED_TEST_BLOCK. From iplug the private equivalent is `python3 -Bu -c 'from check_private_replay import check; check(False,64,dual=True,capture=True); check(True,64,dual=True,capture=True)'`.

The input note releases before both replays start. An eleven-beat recording begins on their shared onset. The test reads the destination bank after completion, excludes only the recorder sink, and checks all 304,615 stereo frames against an independent SuperCollider render. The shared harness also compares the entire take with a separate server monitor, using one fixed offset for the whole recording. The private harness checks the live device mix for 32,000 frames surrounding the edit.

The full comparison caught a brief output burst when an old replay node was freed after the earlier comparison window. Shared replay nodes now use client-local stereo buses per lane. Their mixer belongs to the lane group so pending OffsetOut data cannot escape onto the main bus after retirement. All eight shared cases and both private 64-sample cases passed. This covers a single handoff during uninterrupted recording, excluding device changes and server termination.

### Consecutive changes during one recording

Run `BOUSTRO_REPEAT_SWAP=1 BOUSTRO_DUAL_REPLAY=1 python3 -Bu iplug/check_shared.py --replay-swap --reverse-swap` with BOUSTRO_SHARED_TEST_BLOCK set to 32, 64, 128 or 256. This extends the print take to 20 beats. Both edits must arm the sample counter. The outgoing counter starts the new timing group and playback group together, so the next gate uses elapsed samples from the previous cut. The group IDs used by Pause.kr must remain exactly representable as float32 in each client partition.

The recorded bank, independent live monitor and offline reference matched for 553,846 stereo frames per run in both edit orders at all four sizes. These cases cover two switches on a shared 48 kHz server with a continuous device clock. They do not exercise app relaunch, loss of the server or overlapping effects during the second cut.

### Interrupted recording after both private servers exit

Run iplug/check_restoration.py against a locally built native app and bundled frame server. The dual-crash cases terminate both private hosts after the transfer cut while the app stays open. The first checks the stereo samples retained by the app against the scheduled WAV. The second omits that WAV and requires recovery from mapped memory. Both relaunch the client and compare all eight restored buffers byte for byte, including the interrupted prefix and its continuation.

The private server maps recording storage only for plans with prior takes and an active journal. An unavailable mapping leaves the normal file path in place. Recovery requires an exited writer and a published render clock covering the cut including latency. Reused slots are invalidated. The app cannot recover unrendered frames or retain this mapping after simultaneous loss of the app and both hosts. External shared servers do not participate in this private mapping.

The test helper unlinks its own Boost control mapping after attachment under BOUSTRO_RECOVERY_TEST so a killed process does not leave the backing file behind. Normal shared-server clients keep the standard named mapping.

### Late clock updates on shared recording banks

Run `python3 -Bu iplug/check_shared.py --short-bank --latency-bank --falling-bank --wet-bank`. Each case requires the server counter gate, matching playable prefix samples, no holds or late sends, and an intact second client. Frame zero of boustroSampleRecord is an inactive-sample sink. The test reports changes to that frame separately and compares every playable stereo frame from index one.

The worker retries aligned boundaries if a preferred attack leaves insufficient copy time. For a shared prefix transfer the staging worker translates the resumed commands and packs them into OSC bundles of at most 8192 bytes each. A writer and its clock stay together. The scheduler can adjust the precomputed offsets to a newer device measurement before dispatch. This adjustment must remain inside both compiled windows and preserve cue, take and playback boundaries. Use the repeated-swap capture test above to check the entire signal against the device monitor and the offline render.


### Many readers across two edits

Run `BOUSTRO_WIDE_REPLAY=1 BOUSTRO_REPEAT_SWAP=1 python3 -Bu iplug/check_shared.py --replay-swap --reverse-swap` with BOUSTRO_SHARED_TEST_BLOCK set to 32, 64, 128 or 256. The muted fixture starts 64 readers 128 samples apart on the same lane and requires multiple resume bundles for each edit. The reference renders those onsets independently. The test checks every captured stereo frame against both the monitor and the reference, checks the gate count and fails on server lateness.

Within a compiled window, nearby shared replays on a lane can share an OSC timestamp and wait in the SynthDef for their sample offset. The maximum cluster span is 9600 frames at 48 kHz. A reader cannot be issued before its source take has finished. If the edit falls between issuance and onset, the resumed reader starts with negative elapsed time. The offline bank test checks both directions, including silent padding and the full audible interval.

### External server restart during a recording

Use `python3 -Bu iplug/check_shared_loss.py` and repeat with `--delayed`. Both start a dedicated, muted local scsynth instance, wait for a live recording checkpoint, kill only the test host, and boot a fresh instance on that port. The first case suspends the test app while other clients take its former partition. The second leaves it running during a two-second outage. The checks require a byte-identical bank upload, sound on both channels, an unchanged playable prefix, new recording activity in the following 48000 frames, zero late sends and surviving unrelated resources.

A passive marker in the timing group identifies a connection independently of recycled UDP ports and node numbers. A separate socket checks the marker while playing and before cleanup. A background reader requests new sample ranges, checks ownership at both ends of the read and publishes only a consistent take layout. Graph replacement and disconnection cancel the old reader. A fresh shared server gets the verified prefixes and silence in unused capacity.

This is recovery from a checkpoint held by the running application. A restart interrupts audio and can rewind to the last verified bank. The application does not restart an external server. It attempts to reconnect to the configured local port for about eight seconds. Recovery is skipped for an uncommitted live revision, simultaneous external OSC output, paused or stopped playback, or a bank without a valid checkpoint. The replacement server must support the same block size, rate and compatible recording layout. This does not recover internal effects or third-party DSP memory from a terminated external host.

### Recovery at a live edit

The outgoing bank stays available while the edit finishes copying. The checkpoint worker reads the outgoing takes at the cut and maps them to the incoming layout. This also protects a take when a later recording reuses the destination slot. Recovery verifies the uploaded bank against the expanded checkpoint, including zero padding. Unused bytes in the original buffers are outside this comparison.

Run these separately from the repository root on macOS with the native app built.

```sh
python3 -Bu iplug/check_shared_loss.py --resize-bank
python3 -Bu iplug/check_shared_loss.py --after-edit
BOUSTRO_TEST_OSC_RECOVERY=1 python3 -Bu iplug/check_shared_loss.py --delayed
```

The first two tests replace an isolated server after a four-to-eight slot change or a latency change from zero to 1,984 frames at 48 kHz and a 64-frame block size. Check the resume frame against the edit checkpoint, the restored buffer contents and the other client's resources. The continuation probe checks that the active prefix survives and that the next 48,000 frames change. It does not compare that new second to an uninterrupted render. The delayed case exercises OSC recovery without the local file fast path.

For private playback, run the following from the repository root.

```sh
(cd iplug && python3 -Bu -c 'from check_private_replay import check; [check(r,64,dual=True,capture=True,late_capture=True) for r in (False,True)]')
```

Each direction checks a 20-beat recording (553,846 stereo frames) and 32,000 mixed output frames around a live edit later than six seconds. The twelve-second comparison buffer belongs to the test probe only.

To exercise a server-side file rejection after successful staging, run
`BOUSTRO_TEST_DENY_BANK_READ=1 python3 -Bu iplug/check_shared_loss.py --after-edit`.
The metered test removes its staged WAV before the first read. The test requires exactly one fallback. On an explicit /b_read failure, recovery verifies ownership, waits for a distinct sync reply, verifies ownership again and uploads the current and remaining slots via OSC. A timeout does not trigger a retry because the outstanding read could still modify the bank.

Set both `BOUSTRO_TEST_DENY_CUT_WRITE=1` and `BOUSTRO_TEST_DENY_BANK_READ=1` with either `--after-edit` or `--resize-bank` to force OSC transfer on both sides of the restart. The outgoing checkpoint reads missing samples from the stopped bank, reusing prefixes only for the same server token and take. The checkpoint describes the frame before resumption. The continuation probe looks up writers at the resume frame itself so a newly started take can have a zero-length prefix.

### Editing the end of an active recording

Run `python3 -Bu iplug/check_shared.py --duration-bank --shrink-bank` to extend a seven-beat take to eight beats and shorten it to six. Both cases place the cut near the midpoint while adding 1,984 frames of effect latency at block size 64. They check the playable prefix against the old server, require over 90,000 preserved frames, and check for holds, late sends and interference with a second client.

Exact take identities have priority. For a duration-only change, the same name and start frame must uniquely identify the take in both layouts. An extension requires a source still recording at the cut. A trim also works when the source has already recorded the entire shorter take. The copy deadline accounts for the revised duration and first use of the slot. A completed take cannot supply missing history for an extension. The staged connection continues polling its ownership marker while waiting for the edit.

Run `python3 -Bu iplug/check_shared.py --trim-bank` to shorten seven beats to three after the new endpoint. At 104 BPM this checks the retained three beats (83,076 or 83,077 frames depending on rounding). The stereo copy includes the scratch frame and stops at the revised endpoint even when the destination slot has spare capacity.

Run `python3 -Bu iplug/check_shared.py --early-trim` for a seven-beat writer shortened to one beat. The replacement starts during replay of that beat, before the original writer would finish. Once the new endpoint is behind the 2,048-frame safety margin and latency allowance, staging reads only the retained range. The test checks the staged buffer, replay scheduling, cut interval, zero holds and late sends, and the other client's resources. The monitor captures the live stereo bus before muting. The reference joins 8,192 frames of outgoing recorded audio to 8,192 frames of a separately rendered SuperCollider replay of the first 27,693 frames. Both sides must contain signal and the entire span must match byte for byte at one offset. This checks the edit window, not an entire song or hardware playback.

```sh
for block in 32 64 128 256; do
  BOUSTRO_SHARED_TEST_BLOCK=$block python3 -Bu iplug/check_shared.py --early-trim || exit 1
done
```

### Shared recording capacity

Shared playback uses the buffer count assigned to its client by the local server. Private playback and WAV rendering address up to 65,536 slots. Finite private scores with more than 512 captures still recycle idle slots to preserve existing layouts. The total frame budget still applies. Server setup and teardown use groups of up to 16 buffer commands, with synchronization between groups.

Run `python3 -Bu iplug/check_shared.py --large-shared-bank` separately from `python3 -Bu iplug/check_shared.py --tiny-bank`. The large fixture uses four client partitions of 1,024 buffers, schedules 520 distinct captures and a replay, checks nonzero recorded audio in slot 519 and queries each released buffer. The small fixture reuses four slots for eleven recordings. Neither fixture establishes whole-song mixed-output identity.

### Private recording capacity

Run the private retained-take test from the project root.

```sh
"dist/boustro Native.app/Contents/MacOS/boustro" --check --large-private-bank --test-meter --test-import "$PWD/examples/synthdefs/boustroTone.scsyndef"
```

The fixture holds 520 captures until all writers have finished, then schedules all 520 readers. Only the last take contains the test tone. The live stereo peaks are reset after the source tone. The test compares slot 519 against retained arena memory after playback and checks for signal in the offline replay region. The arena unit test separately exercises the last valid ID, 65,535. This does not imply that 65,536 concurrent writers have been stress tested. The 32-million-frame aggregate budget and per-take limit remain in effect. Rebuild the bundled server and app together when changing the arena layout.

### Growth during playback

The scheduler sends up to 32 new buffer allocations with a numbered sync request in one OSC bundle. The matching reply releases the next batch. This bounds outstanding requests while the current window continues playing. The next window still requires all allocations to complete before its scheduling deadline.

```sh
"dist/boustro Native.app/Contents/MacOS/boustro" --check --large-private-bank --grow-large --test-meter --test-import "$PWD/examples/synthdefs/boustroTone.scsyndef"
BOUSTRO_GROW_LARGE=1 python3 -Bu iplug/check_shared.py --large-shared-bank
```

These fixtures delay the next window during a sustained tone and grow from 128 to 520 slots. They check for recorded signal in slots 127, 128 and 519 and reject late or dropped events. The private case also checks retained memory and replay output. Run `python3 -Bu iplug/check_growth.py` for the continuous comparison. This test runs both server modes twice, with 520 slots preallocated and with 392 slots added during playback. A 60,000-frame stereo take spans the allocation and the one-second window boundary. The test checks for finite signal in both channels every 10 ms and compares all recorded bytes without realignment. Each entire take must also appear as a single frame-aligned span on the corresponding live output bus before muting. This covers the growth interval, not the hardware output or an entire song.

### Dense checkpoints and restart across consecutive takes

An empty checkpoint slot contributes no audio. A new writer in that slot can start while the other slots are being copied. Occupied slots must retain the same take identity through the verification margin, within the same compiled window. The shared cases in `iplug/check_growth.py` compare a full 60,000-frame take in a checkpoint captured during the burst against the live bank and require unused checkpoint slots to remain empty.

Run `python3 -Bu iplug/check_shared_loss.py --resize-bank --cross-take` to restart near the end of the current writer. The test verifies the restored bank, the retained prefix and signal across two successive segments spanning 48,000 frames. It rejects late dispatches from either transport. After a polling interruption longer than 200 ms, the scheduler requests fresh ownership confirmation before resuming dispatch. These tests do not establish uninterrupted sound while an external server is unavailable.

### Server loss before edit acknowledgement

The scheduler can accept an already completed, ownership-verified cut when the shared server disappears before the next checkpoint poll. It checks the client token, revision, cut frame and playback position. This exception applies only to an immutable cut. Pending periodic reads still require validation against the live layout. If the UI has yet to acknowledge the edit, recovery applies the committed revision once, provided it remains the latest edit and the recording checkpoint matches.

```sh
python3 -Bu iplug/check_shared_loss.py --delay-edit-ack --delay-checkpoint-ack --resize-bank --cross-take
python3 -Bu iplug/check_shared_loss.py --delay-edit-ack --delay-checkpoint-ack
```

These tests hold both acknowledgements until server loss. They check exact restart position, byte identity of the uploaded buffers, continued recording, absence of late sends and survival of the other client.
