# SCLOrkSynths for boustro

The **Audio → Add SCLOrk Instrument** menu groups 108 instruments by the collection’s original 11 categories. **Audio → Audition Instrument…** plays a short example of each voice. Ten voices already shipped in the Acid bank and retain their boustro names there. The other 98 appear under SCLOrk in the audition browser. The previously removed snare909 is excluded.

Pitched instruments normally take a MIDI note number. Unpitched instruments use a native control as their primary value, such as filter frequency for hihat1 or pan for blueNoise. The audition browser uses the SynthDef’s default for these raw controls. Instruments with a gate follow the note’s hold. Percussive envelopes ring out, and line, ping_mh and waveguideFlute receive a duration in seconds from boustro.

| Existing boustro name | SCLOrk SynthDef |
| --- | --- |
| acidGate, acidPerc | acidOto3091, acidOto3092 |
| kick309, snare309, clap309 | kick_oto309, snareOto309, clapOto309 |
| hat | hihatElectro |
| fmBass, kick808, cymbal808, sosTom | Same names |

## Sources and builds

The source files retain their author credits. The adjacent compiled SynthDefs ship in the standalone app. To rebuild these 98 binaries after editing the sources, run `sclang -D examples/synthdefs/sclork/compile.scd` from the repository root. The ten shared voices are maintained in the sibling acid bank. [Upstream revision](https://github.com/SCLOrkHub/SCLOrkSynths/tree/6730c745971aa45c95d9b4cddfb4d5ca342774b3/SynthDefs) · [Upstream license](LICENSE)

The source files return a SynthDef for compilation. boustro sets conservative default gains and centres pan where available. Local edits wire phazer’s release gate and trig_demo’s amplitude, preserve numeric defaults for everythingRhodes and ikedaBass, apply organTonewheel4’s amplitude to its whole envelope, constrain metalPlate’s filter frequencies and output, and keep waveguideFlute’s envelope times valid for short notes.
