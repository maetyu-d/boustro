// Exercise the same Launch Services entry point as double-clicking boustro.app.
import AppKit
import CoreGraphics

let url = URL(fileURLWithPath: CommandLine.arguments[1])
let options = NSWorkspace.OpenConfiguration()
options.createsNewApplicationInstance = true
options.activates = true
var launched: NSRunningApplication?
var launchError: Error?
NSWorkspace.shared.openApplication(at: url, configuration: options) { app, error in
    launched = app
    launchError = error
}
let deadline = Date().addingTimeInterval(15)
var visible = false
while Date() < deadline && launchError == nil {
    RunLoop.current.run(until: Date().addingTimeInterval(0.05))
    guard let app = launched else { continue }
    if app.isTerminated { break }
    let windows = CGWindowListCopyWindowInfo(.optionAll, kCGNullWindowID) as? [[String: Any]] ?? []
    visible = windows.contains {
        guard ($0[kCGWindowOwnerPID as String] as? NSNumber)?.int32Value == app.processIdentifier,
              ($0[kCGWindowLayer as String] as? NSNumber)?.intValue == 0,
              let bounds = $0[kCGWindowBounds as String] as? [String: NSNumber] else { return false }
        return (bounds["Width"]?.doubleValue ?? 0) >= 700 && (bounds["Height"]?.doubleValue ?? 0) >= 400
    }
    if visible { break }
}
if let app = launched, !app.isTerminated {
    app.terminate()
    let closeDeadline = Date().addingTimeInterval(3)
    while !app.isTerminated && Date() < closeDeadline {
        RunLoop.current.run(until: Date().addingTimeInterval(0.05))
    }
    if !app.isTerminated { app.forceTerminate() }
}
guard visible else {
    fputs("boustro did not present an editor window: \(String(describing: launchError))\n", stderr)
    exit(1)
}
print("Launch Services opened the packaged editor window")
