// Answers each case on standard input with the Kotlin reader.
package framereport

fun main(): Unit {
    for (line: String in generateSequence(::readlnOrNull)) {
        val words: List<String> = line.split(" ")
        val intervals: List<Double> = words.drop(1).flatMap { run: String ->
            val (count: String, ms: String) = run.split(":")
            List(count.toInt()) { ms.toDouble() }
        }
        val refreshHz: Double? = if (words[0] == "null") null else words[0].toDouble()
        try {
            println(reportFrames(intervals.toDoubleArray(), refreshHz).toJson())
        } catch (error: IllegalArgumentException) {
            println("""{"error":"${error.message}"}""")
        }
    }
}
