# boustro acid instruments

The SCLOrkSynths sources in this directory retain their original authorship and metadata. boustro changed their final registration call to write a compiled SynthDef beside each source. The upstream GPL v3 license is included as LICENSE-SCLOrkSynths. The two acid basses, kick, snare and clap trace back to otophilia; the electro hat is by Nathan Ho. Bruno Ruviaro and Josh Mitchell adapted the collection. [Pinned upstream source](https://github.com/SCLOrkHub/SCLOrkSynths/tree/6730c745971aa45c95d9b4cddfb4d5ca342774b3/SynthDefs)

boustroHotrod309 is a boustro interpretation of bernhard’s drifting, saturated saw lead. It uses the stock MoogFF filter in place of MoogLadder. The boustro score supplies a new rhythm and bass line; it has no Bjorklund dependency. [Hotroded Acid309](https://sccode.org/1-5d8)

boustroSlide303 is a boustro interpretation of Chris Kiefer’s asymmetric glide and accent modulation. It uses stock Saw, Pulse and RLPF with saturation in place of DPW4Saw and RLPFD. boustro drives a persistent monophonic node directly. Set hit to 0 to glide without a new filter attack, or 1 to retrigger. Set accent from 0 to 1 and slide in seconds. A rest leaves the persistent voice running; use amp:0 on a step to silence it. [303 emulation](https://sccode.org/1-4Wz)

**accent303** is a second persistent voice inspired by Kiefer. It separates the filter attack (`hit`) from a short accent envelope (`accent`). Consecutive accents overlap, opening the filter and increasing resonance. In two successive cells, try `note(36)` and `note(48, hit:0, accent:1, slide:0.15)`. The octave rises under a fresh accent while the first attack decays. The slide value gives the upward lag time in seconds. Downward lag is about 23% as long. Use `open:0` on a note for a silent step that retains pitch history. Copper Return uses that gesture at the end of the coil loop. [Kiefer’s original patch](https://sccode.org/1-4Wz)

Rebuild from the repository root using sclang -D examples/synthdefs/compile_acid.scd.

## Extended voices

The same pinned collection supplies four more one-shot instruments. The 808 kick maps MIDI pitch to the end of its resonator sweep. The 808 cymbal combines two banks of pulse oscillators; its note value controls the first bank’s frequency multiplier (try 4.09). boustro connects the originally unused multiplier and frees the cymbal at the end of its envelope so silent hits also terminate. The SOS tom pairs phase modulation with pitched sine modes. The FM bass has separate modulation and amplitude envelopes, feedback and a sine sub oscillator. Its boustro preset uses a shorter release for bass sequences.

[Drum sources](https://github.com/SCLOrkHub/SCLOrkSynths/tree/6730c745971aa45c95d9b4cddfb4d5ca342774b3/SynthDefs/drums) · [FM bass source](https://github.com/SCLOrkHub/SCLOrkSynths/blob/6730c745971aa45c95d9b4cddfb4d5ca342774b3/SynthDefs/bass/fmBass.scd)
