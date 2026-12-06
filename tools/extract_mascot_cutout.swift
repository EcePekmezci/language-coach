import AppKit
import CoreImage
import Foundation
import Vision

let arguments = CommandLine.arguments
guard arguments.count == 3 else {
    fputs("Usage: swift tools/extract_mascot_cutout.swift INPUT.png OUTPUT.png\n", stderr)
    exit(64)
}

let source = URL(fileURLWithPath: arguments[1])
let destination = URL(fileURLWithPath: arguments[2])
let handler = VNImageRequestHandler(url: source)
let request = VNGenerateForegroundInstanceMaskRequest()
try handler.perform([request])

guard let observation = request.results?.first else {
    fatalError("Vision did not return a foreground mask for the mascot.")
}

let pixelBuffer = try observation.generateMaskedImage(
    ofInstances: observation.allInstances,
    from: handler,
    croppedToInstancesExtent: false
)
let image = CIImage(cvPixelBuffer: pixelBuffer)
let context = CIContext()
let colourSpace = CGColorSpaceCreateDeviceRGB()
guard let rendered = context.createCGImage(image, from: image.extent, format: .RGBA8, colorSpace: colourSpace),
      let png = NSBitmapImageRep(cgImage: rendered).representation(using: .png, properties: [:]) else {
    fatalError("Could not encode the transparent mascot cutout.")
}
try png.write(to: destination)
