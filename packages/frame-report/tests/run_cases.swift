// Answers each case on standard input with the Swift reader.

while let line: String = readLine() {
    let words: [Substring] = line.split(separator: " ")
    let intervals: [Double] = words.dropFirst().flatMap { (run: Substring) -> [Double] in
        let parts: [Substring] = run.split(separator: ":")
        guard parts.count == 2, let count: Int = Int(parts[0]), let ms: Double = Double(parts[1]) else {
            fatalError("a run is count:ms, not \(run)")
        }
        return Array(repeating: ms, count: count)
    }
    do throws(FrameReportError) {
        let report: FrameReport = try FrameReport(intervalsMs: intervals, refreshHz: Double(words[0]))
        print(report.json)
    } catch {
        print("{\"error\":\"\(error)\"}")
    }
}
