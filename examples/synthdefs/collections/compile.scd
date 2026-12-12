(
var root = thisProcess.nowExecutingPath.dirname;
var ok = true;
["gutter/voice.scd", "gutter/body.scd", "galdr/voices.scd", "galdr/bell-siphon/voices.scd"].do { |file|
    try { if((root +/+ file).load.isNil) { Error("Could not compile " ++ file).throw } }
        { |error| error.reportError; ok = false };
};
if(ok) { 0.exit } { 1.exit };
)
