// frame-report 1.0.0: one meaning for frame statistics. The rule and the shared cases are in the
// package's README.
// Copy this file whole and give it your own package name. It needs only the standard library.
package framereport

/** How evenly a program delivered its frames. */
data class FrameReport(
    val frames: Int,
    /** Null when nobody asked the display. Then nothing can be called late. */
    val refreshHz: Double?,
    val p50Ms: Double,
    val p95Ms: Double,
    val p99Ms: Double,
    val maxMs: Double,
    val averageFps: Double,
    val low1Fps: Double,
    val lateFrames: Int?,
) {
    /** The report as the JSON the schema describes, on one line. */
    fun toJson(): String =
        """{"schema":"frame-report/1","frames":$frames,"refreshHz":$refreshHz,""" +
            """"p50Ms":$p50Ms,"p95Ms":$p95Ms,"p99Ms":$p99Ms,"maxMs":$maxMs,""" +
            """"averageFps":$averageFps,"low1Fps":$low1Fps,"lateFrames":$lateFrames}"""
}

/**
 * Sums up the times between frames, in milliseconds and in any order. Throws an
 * IllegalArgumentException when there is nothing to sum up or a value cannot be a time.
 */
fun reportFrames(intervalsMs: DoubleArray, refreshHz: Double?): FrameReport {
    require(intervalsMs.isNotEmpty()) { "no frames were measured" }
    require(intervalsMs.all { ms: Double -> ms.isFinite() && ms >= 0.0 }) {
        "an interval is not a time of 0 ms or more"
    }
    require(refreshHz == null || (refreshHz.isFinite() && refreshHz > 0.0)) {
        "the refresh rate must be above 0, or null when it is not known"
    }
    val sorted: DoubleArray = intervalsMs.sortedArray()
    val frames: Int = sorted.size
    val maxMs: Double = sorted[frames - 1]
    require(maxMs > 0.0) { "no time passed between the frames" }
    val slowest: DoubleArray = sorted.copyOfRange(frames - maxOf(1, frames / 100), frames)
    return FrameReport(
        frames = frames,
        refreshHz = refreshHz,
        p50Ms = valueAt(sorted, 50),
        p95Ms = valueAt(sorted, 95),
        p99Ms = valueAt(sorted, 99),
        maxMs = maxMs,
        averageFps = framesPerSecond(sorted),
        low1Fps = framesPerSecond(slowest),
        // Over one and a half periods of 1000 / hz, written so that no division is rounded.
        lateFrames = refreshHz?.let { hz: Double ->
            sorted.count { ms: Double -> ms * hz > 1500.0 }
        },
    )
}

/** The nearest-rank percentile: the smallest value that at least this share do not exceed. */
private fun valueAt(sorted: DoubleArray, percent: Int): Double =
    sorted[(percent * sorted.size + 99) / 100 - 1]

private fun framesPerSecond(intervalsMs: DoubleArray): Double =
    1000.0 * intervalsMs.size / intervalsMs.sum()
