//! Answers each of the package's shared cases on standard input. tests/run.sh runs it.

use frame_report::FrameReport;
use std::error::Error;
use std::io::{stdin, Lines, StdinLock};

fn main() -> Result<(), Box<dyn Error>> {
    let lines: Lines<StdinLock<'static>> = stdin().lines();
    for line in lines {
        let line: String = line?;
        let (rate, runs): (&str, &str) = line.split_once(' ').unwrap_or((&line, ""));
        let refresh_hz: Option<f64> = if rate == "null" {
            None
        } else {
            Some(rate.parse()?)
        };
        let mut intervals: Vec<f64> = Vec::new();
        for run in runs.split_whitespace() {
            let (count, ms): (&str, &str) = run.split_once(':').ok_or("a run is count:ms")?;
            let ms: f64 = ms.parse()?;
            intervals.extend(std::iter::repeat(ms).take(count.parse()?));
        }
        match FrameReport::from_intervals(&intervals, refresh_hz) {
            Ok(report) => println!("{}", report.to_json()),
            Err(error) => println!(r#"{{"error":"{error}"}}"#),
        }
    }
    Ok(())
}
