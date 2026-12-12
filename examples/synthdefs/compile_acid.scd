(
var files = (thisProcess.nowExecutingPath.dirname +/+ "acid/*.scd").pathMatch;
files.do { |path| path.load };
0.exit;
)
