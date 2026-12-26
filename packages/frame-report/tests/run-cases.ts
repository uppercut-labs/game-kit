// Answers each case on standard input with the TypeScript reader.
import { readFileSync } from "node:fs";
import { reportFrames } from "../typescript/frame-report.ts";

for (const line of readFileSync(0, "utf8").trimEnd().split("\n")) {
  const [rate, ...runs]: readonly string[] = line.split(" ");
  const intervals: readonly number[] = runs.flatMap((run: string): readonly number[] => {
    const [count, ms]: readonly string[] = run.split(":");
    return new Array<number>(Number(count)).fill(Number(ms));
  });
  try {
    console.log(JSON.stringify(reportFrames(intervals, rate === "null" ? null : Number(rate))));
  } catch (error) {
    if (!(error instanceof RangeError)) throw error;
    console.log(JSON.stringify({ error: error.message }));
  }
}
