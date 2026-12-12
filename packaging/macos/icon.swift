// Draw the app icon at each native Finder size.
import AppKit
let directory = URL(fileURLWithPath: CommandLine.arguments[1])
for size in [16, 32, 128, 256, 512] {
    for scale in [1, 2] {
        let pixels = size * scale
        let image = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: pixels, pixelsHigh: pixels,
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
            bytesPerRow: 0, bitsPerPixel: 0)!
        let context = NSGraphicsContext(bitmapImageRep: image)!
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = context
        let g = context.cgContext
        g.scaleBy(x: CGFloat(pixels) / 128, y: CGFloat(pixels) / 128)
        let tile = CGPath(roundedRect: CGRect(x: 7, y: 7, width: 114, height: 114),
                          cornerWidth: 23, cornerHeight: 23, transform: nil)
        g.addPath(tile); g.clip()
        g.setFillColor(NSColor(white: 0.97, alpha: 1).cgColor)
        g.fill(CGRect(x: 0, y: 0, width: 128, height: 128))
        g.setStrokeColor(NSColor(white: 0.84, alpha: 1).cgColor); g.setLineWidth(0.8)
        for v in stride(from: 16, through: 112, by: 16) {
            g.move(to: CGPoint(x: v, y: 0)); g.addLine(to: CGPoint(x: v, y: 128))
            g.move(to: CGPoint(x: 0, y: v)); g.addLine(to: CGPoint(x: 128, y: v))
        }
        g.strokePath()
        g.setStrokeColor(NSColor(white: 0.08, alpha: 1).cgColor); g.setLineWidth(8)
        // A lowercase b follows the score grid, ending on a highlighted cell.
        g.setLineJoin(.round); g.setLineCap(.round)
        g.addLines(between: [CGPoint(x:40,y:96),CGPoint(x:40,y:32),CGPoint(x:72,y:32),
                             CGPoint(x:88,y:48),CGPoint(x:88,y:60),CGPoint(x:76,y:72),
                             CGPoint(x:56,y:72),CGPoint(x:40,y:56)])
        g.strokePath()
        g.setFillColor(NSColor(srgbRed:0.80,green:0.12,blue:0.35,alpha:1).cgColor)
        g.fill(CGRect(x:31,y:87,width:18,height:18))
        NSGraphicsContext.restoreGraphicsState()
        let suffix = scale == 2 ? "@2x" : ""
        try image.representation(using:.png,properties:[:])!.write(to:directory.appendingPathComponent("icon_\(size)x\(size)\(suffix).png"))
    }
}
