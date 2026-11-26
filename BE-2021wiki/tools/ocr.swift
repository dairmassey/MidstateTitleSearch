// Batch OCR with Apple Vision. Usage: swift ocr.swift <list.txt> <out.json>
// list.txt: one image path per line. Output: {path: [{t, c, x, y, w, h}]} with
// normalized boxes, origin top-left.
import Foundation
import Vision
import AppKit

let args = CommandLine.arguments
guard args.count == 3 else {
    FileHandle.standardError.write("usage: ocr.swift <list.txt> <out.json>\n".data(using: .utf8)!)
    exit(2)
}
let paths = try String(contentsOfFile: args[1], encoding: .utf8)
    .split(separator: "\n").map(String.init).filter { !$0.isEmpty }

var result: [String: [[String: Any]]] = [:]
for (i, path) in paths.enumerated() {
    guard let img = NSImage(contentsOfFile: path),
          let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
        result[path] = []
        continue
    }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.usesLanguageCorrection = false
    let handler = VNImageRequestHandler(cgImage: cg, options: [:])
    try? handler.perform([req])
    var obs: [[String: Any]] = []
    for o in req.results ?? [] {
        guard let top = o.topCandidates(1).first else { continue }
        let b = o.boundingBox
        obs.append(["t": top.string, "c": Double(top.confidence),
                    "x": Double(b.minX), "y": Double(1 - b.maxY),
                    "w": Double(b.width), "h": Double(b.height)])
    }
    result[path] = obs
    if (i + 1) % 25 == 0 {
        FileHandle.standardError.write("ocr \(i + 1)/\(paths.count)\n".data(using: .utf8)!)
    }
}
let data = try JSONSerialization.data(withJSONObject: result)
try data.write(to: URL(fileURLWithPath: args[2]))
