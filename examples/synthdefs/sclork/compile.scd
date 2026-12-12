(
// Build the bank on disk without booting a server or starting playback.
var files = (thisProcess.nowExecutingPath.dirname +/+ "*/*.scd").pathMatch;
var failed = false;
files.do { |path|
    try {
        var def = path.load;
        if(def.isKindOf(SynthDef).not) { Error("Expected a SynthDef").throw };
        File.use(path.splitext.first ++ ".scsyndef", "wb", { |file| file.write(def.asBytes) });
    } { |err| failed = true; path.postln; err.reportError };
};
if(failed) { 1.exit } { 0.exit };
)
