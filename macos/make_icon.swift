import Cocoa
import ImageIO
import UniformTypeIdentifiers

let iconsetPath = CommandLine.arguments.count > 1 ? CommandLine.arguments[1] : "Tradt.iconset"
let fm = FileManager.default
try? fm.createDirectory(atPath: iconsetPath, withIntermediateDirectories: true)

func renderIcon(size: Int, path: String) {
    let s = CGFloat(size)
    let colorSpace = CGColorSpaceCreateDeviceRGB()
    guard let ctx = CGContext(
        data: nil,
        width: size,
        height: size,
        bitsPerComponent: 8,
        bytesPerRow: 0,
        space: colorSpace,
        bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
    ) else { return }

    let nsCtx = NSGraphicsContext(cgContext: ctx, flipped: false)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = nsCtx

    // macOS 风格圆角矩形背景
    let pad = s * 0.06
    let rect = NSRect(x: pad, y: pad, width: s - pad * 2, height: s - pad * 2)
    let radius = rect.width * 0.225
    let bgPath = NSBezierPath(roundedRect: rect, xRadius: radius, yRadius: radius)

    let grad = NSGradient(colors: [
        NSColor(calibratedRed: 0.06, green: 0.09, blue: 0.16, alpha: 1.0),
        NSColor(calibratedRed: 0.09, green: 0.14, blue: 0.25, alpha: 1.0),
        NSColor(calibratedRed: 0.04, green: 0.06, blue: 0.11, alpha: 1.0),
    ])!
    grad.draw(in: bgPath, angle: -55)

    // 细腻蓝光描边
    NSColor(calibratedRed: 0.35, green: 0.58, blue: 0.98, alpha: 0.38).setStroke()
    bgPath.lineWidth = max(1.0, s * 0.015)
    bgPath.stroke()

    // 装饰性红绿迷你K线剪影
    let barW = s * 0.055
    let baseY = s * 0.18
    let bars: [(CGFloat, CGFloat, NSColor)] = [
        (0.20, 0.11, NSColor(calibratedRed: 0.06, green: 0.73, blue: 0.51, alpha: 0.25)),
        (0.28, 0.17, NSColor(calibratedRed: 0.94, green: 0.27, blue: 0.27, alpha: 0.28)),
        (0.36, 0.14, NSColor(calibratedRed: 0.94, green: 0.27, blue: 0.27, alpha: 0.30)),
        (0.44, 0.23, NSColor(calibratedRed: 0.94, green: 0.27, blue: 0.27, alpha: 0.35)),
    ]
    for (xFrac, hFrac, col) in bars {
        col.setFill()
        let r = NSRect(x: s * xFrac, y: baseY, width: barW, height: s * hFrac)
        NSBezierPath(roundedRect: r, xRadius: barW * 0.3, yRadius: barW * 0.3).fill()
    }

    // 主字标 "T."
    let fontSize = s * 0.52
    let font = NSFont.systemFont(ofSize: fontSize, weight: .heavy)
    let attr = NSMutableAttributedString(string: "T", attributes: [
        .font: font,
        .foregroundColor: NSColor(calibratedRed: 0.95, green: 0.97, blue: 1.0, alpha: 1.0),
    ])
    attr.append(NSAttributedString(string: ".", attributes: [
        .font: font,
        .foregroundColor: NSColor(calibratedRed: 0.96, green: 0.42, blue: 0.22, alpha: 1.0),
    ]))

    let textSize = attr.size()
    let tx = (s - textSize.width) / 2.0 + s * 0.02
    let ty = (s - textSize.height) / 2.0 - s * 0.02
    attr.draw(at: NSPoint(x: tx, y: ty))

    NSGraphicsContext.restoreGraphicsState()

    if let cgImg = ctx.makeImage(),
       let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: path) as CFURL, UTType.png.identifier as CFString, 1, nil) {
        CGImageDestinationAddImage(dest, cgImg, nil)
        CGImageDestinationFinalize(dest)
    }
}

let specs: [(Int, String)] = [
    (16, "icon_16x16.png"),
    (32, "icon_16x16@2x.png"),
    (32, "icon_32x32.png"),
    (64, "icon_32x32@2x.png"),
    (128, "icon_128x128.png"),
    (256, "icon_128x128@2x.png"),
    (256, "icon_256x256.png"),
    (512, "icon_256x256@2x.png"),
    (512, "icon_512x512.png"),
    (1024, "icon_512x512@2x.png"),
]

for (sz, name) in specs {
    renderIcon(size: sz, path: "\(iconsetPath)/\(name)")
}
print("Iconset generated at \(iconsetPath)")
