// frame-report 1.0.1: one meaning for frame statistics. The rule and the shared cases are in the package's README.
// Copy this file whole. It imports nothing.

/// How evenly a program delivered its frames.
public struct FrameReport: Equatable, Sendable {
    public let frames: Int
    /// Nil when nobody asked the display. Then nothing can be called late.
    public let refreshHz: Double?
    public let p50Ms: Double
    public let p95Ms: Double
    public let p99Ms: Double
    public let maxMs: Double
    public let averageFps: Double
    public let low1Fps: Double
    public let lateFrames: Int?

    /// Sums up the times between frames, in milliseconds and in any order.
    public init(intervalsMs: [Double], refreshHz: Double?) throws(FrameReportError) {
        guard !intervalsMs.isEmpty else { throw FrameReportError.noFrames }
        guard intervalsMs.allSatisfy({ (ms: Double) -> Bool in ms.isFinite && ms >= 0 }) else {
            throw FrameReportError.notATime
        }
        if let hz: Double = refreshHz, !(hz.isFinite && hz > 0) { throw FrameReportError.badRefreshRate }
        let sorted: [Double] = intervalsMs.sorted()
        let count: Int = sorted.count
        guard sorted[count - 1] > 0 else { throw FrameReportError.noTimePassed }
        frames = count
        self.refreshHz = refreshHz
        p50Ms = Self.value(in: sorted, atPercent: 50)
        p95Ms = Self.value(in: sorted, atPercent: 95)
        p99Ms = Self.value(in: sorted, atPercent: 99)
        maxMs = sorted[count - 1]
        averageFps = Self.framesPerSecond(sorted[...])
        low1Fps = Self.framesPerSecond(sorted.suffix(max(1, count / 100)))
        // Over one and a half periods of 1000 / hz, written so that no division is rounded first.
        lateFrames = refreshHz.map { (hz: Double) -> Int in
            sorted.filter { (ms: Double) -> Bool in ms * hz > 1500 }.count
        }
    }

    /// The report as the JSON the schema describes, on one line.
    public var json: String {
        let refresh: String = refreshHz.map { (hz: Double) -> String in "\(hz)" } ?? "null"
        let late: String = lateFrames.map { (count: Int) -> String in "\(count)" } ?? "null"
        return """
            {"schema":"frame-report/1","frames":\(frames),"refreshHz":\(refresh),"p50Ms":\(p50Ms),\
            "p95Ms":\(p95Ms),"p99Ms":\(p99Ms),"maxMs":\(maxMs),"averageFps":\(averageFps),"low1Fps":\(low1Fps),\
            "lateFrames":\(late)}
            """
    }

    /// The nearest-rank percentile: the smallest value that at least this share of them do not exceed.
    private static func value(in sorted: [Double], atPercent percent: Int) -> Double {
        return sorted[(percent * sorted.count + 99) / 100 - 1]
    }

    private static func framesPerSecond(_ intervalsMs: ArraySlice<Double>) -> Double {
        return 1000 * Double(intervalsMs.count) / intervalsMs.reduce(0, +)
    }
}

/// Why there is no report.
public enum FrameReportError: Error, Equatable, CustomStringConvertible {
    case noFrames
    case notATime
    case noTimePassed
    case badRefreshRate

    public var description: String {
        switch self {
        case .noFrames: return "no frames were measured"
        case .notATime: return "an interval is not a time of 0 ms or more"
        case .noTimePassed: return "no time passed between the frames"
        case .badRefreshRate: return "the refresh rate must be above 0, or nil when it is not known"
        }
    }
}
