import Cocoa

guard CommandLine.arguments.count >= 3 else {
    fputs("Usage: render_icon <source_image> <output_dir>\n", stderr)
    exit(1)
}

let srcPath = CommandLine.arguments[1]
let outDir = CommandLine.arguments[2]
let fm = FileManager.default
try? fm.createDirectory(atPath: outDir, withIntermediateDirectories: true)

guard let srcImg = NSImage(contentsOfFile: srcPath) else {
    fputs("Failed to load source image: \(srcPath)\n", stderr)
    exit(1)
}

func renderIcon(size: Int, outFile: String) {
    let s = CGFloat(size)
    let rep = NSBitmapImageRep(
        bitmapDataPlanes: nil,
        pixelsWide: size,
        pixelsHigh: size,
        bitsPerSample: 8,
        samplesPerPixel: 4,
        hasAlpha: true,
        isPlanar: false,
        colorSpaceName: .deviceRGB,
        bytesPerRow: 0,
        bitsPerPixel: 0
    )!
    rep.size = NSSize(width: s, height: s)

    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    guard let ctx = NSGraphicsContext.current?.cgContext else { exit(1) }
    ctx.interpolationQuality = .high
    ctx.setAllowsAntialiasing(true)
    ctx.setShouldAntialias(true)

    // Apple macOS HIG 标准图标留白（约 9.5% 透明外边距 + 22.4% 圆角）
    let inset = round(s * 0.095)
    let cardRect = CGRect(x: inset, y: inset, width: s - inset * 2, height: s - inset * 2)
    let radius = cardRect.width * 0.224
    let path = NSBezierPath(roundedRect: cardRect, xRadius: radius, yRadius: radius)

    // 柔和底部投影
    ctx.saveGState()
    ctx.setShadow(
        offset: CGSize(width: 0, height: -s * 0.015),
        blur: s * 0.03,
        color: NSColor(calibratedWhite: 0.0, alpha: 0.42).cgColor
    )
    NSColor.black.setFill()
    path.fill()
    ctx.restoreGState()

    // 裁切并绘制高清图标底图
    ctx.saveGState()
    path.addClip()
    srcImg.draw(in: cardRect, from: NSRect(origin: .zero, size: srcImg.size), operation: .sourceOver, fraction: 1.0)
    ctx.restoreGState()

    // 细腻的苹果玻璃高光内描边
    let strokeRect = cardRect.insetBy(dx: max(0.5, s * 0.002), dy: max(0.5, s * 0.002))
    let strokePath = NSBezierPath(roundedRect: strokeRect, xRadius: radius, yRadius: radius)
    strokePath.lineWidth = max(1.0, s * 0.004)
    NSColor(calibratedWhite: 1.0, alpha: 0.14).setStroke()
    strokePath.stroke()

    NSGraphicsContext.restoreGraphicsState()

    if let pngData = rep.representation(using: .png, properties: [:]) {
        try? pngData.write(to: URL(fileURLWithPath: outFile))
    }
}

let specs: [(Int, String)] = [
    (16, "icon_16x16.png"),
    (32, "icon_32x32.png"),
    (64, "icon_32x32@2x.png"),
    (128, "icon_128x128.png"),
    (256, "icon_256x256.png"),
    (512, "icon_512x512.png"),
    (1024, "icon_512x512@2x.png"),
]

for (sz, fname) in specs {
    renderIcon(size: sz, outFile: "\(outDir)/\(fname)")
}
