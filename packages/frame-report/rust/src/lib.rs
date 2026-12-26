//! frame-report 1.0.0: one meaning for frame statistics. The rule and the shared cases are in the
//! package's README. Use it as a crate, or copy this file whole. It needs only std.

use std::cmp::Ordering;
use std::fmt;

/// How evenly a program delivered its frames.
#[derive(Clone, Debug, PartialEq)]
pub struct FrameReport {
    pub frames: usize,
    /// `None` when nobody asked the display. Then nothing can be called late.
    pub refresh_hz: Option<f64>,
    pub p50_ms: f64,
    pub p95_ms: f64,
    pub p99_ms: f64,
    pub max_ms: f64,
    pub average_fps: f64,
    pub low1_fps: f64,
    pub late_frames: Option<usize>,
}

/// Why there is no report.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FrameReportError {
    NoFrames,
    NotATime,
    NoTimePassed,
    BadRefreshRate,
}

impl fmt::Display for FrameReportError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(match self {
            Self::NoFrames => "no frames were measured",
            Self::NotATime => "an interval is not a time of 0 ms or more",
            Self::NoTimePassed => "no time passed between the frames",
            Self::BadRefreshRate => {
                "the refresh rate must be above 0, or None when it is not known"
            }
        })
    }
}

impl std::error::Error for FrameReportError {}

impl FrameReport {
    /// Sums up the times between frames, in milliseconds and in any order.
    pub fn from_intervals(
        intervals_ms: &[f64],
        refresh_hz: Option<f64>,
    ) -> Result<Self, FrameReportError> {
        if intervals_ms.is_empty() {
            return Err(FrameReportError::NoFrames);
        }
        if !intervals_ms
            .iter()
            .all(|ms: &f64| -> bool { ms.is_finite() && *ms >= 0.0 })
        {
            return Err(FrameReportError::NotATime);
        }
        if refresh_hz.is_some_and(|hz: f64| -> bool { !hz.is_finite() || hz <= 0.0 }) {
            return Err(FrameReportError::BadRefreshRate);
        }
        let mut sorted: Vec<f64> = intervals_ms.to_vec();
        sorted.sort_by(|left: &f64, right: &f64| -> Ordering { left.total_cmp(right) });
        let frames: usize = sorted.len();
        let max_ms: f64 = sorted[frames - 1];
        if max_ms == 0.0 {
            return Err(FrameReportError::NoTimePassed);
        }
        let slowest: &[f64] = &sorted[frames - (frames / 100).max(1)..];
        Ok(Self {
            frames,
            refresh_hz,
            p50_ms: value_at(&sorted, 50),
            p95_ms: value_at(&sorted, 95),
            p99_ms: value_at(&sorted, 99),
            max_ms,
            average_fps: frames_per_second(&sorted),
            low1_fps: frames_per_second(slowest),
            late_frames: refresh_hz.map(|hz: f64| -> usize { count_late(&sorted, hz) }),
        })
    }

    /// The report as the JSON the schema describes, on one line.
    pub fn to_json(&self) -> String {
        format!(
            concat!(
                r#"{{"schema":"frame-report/1","frames":{},"refreshHz":{},"p50Ms":{},"p95Ms":{},"#,
                r#""p99Ms":{},"maxMs":{},"averageFps":{},"low1Fps":{},"lateFrames":{}}}"#
            ),
            self.frames,
            or_null(self.refresh_hz),
            self.p50_ms,
            self.p95_ms,
            self.p99_ms,
            self.max_ms,
            self.average_fps,
            self.low1_fps,
            or_null(self.late_frames),
        )
    }
}

/// The nearest-rank percentile: the smallest value that at least this share of them do not exceed.
fn value_at(sorted: &[f64], percent: usize) -> f64 {
    sorted[(percent * sorted.len()).div_ceil(100) - 1]
}

fn frames_per_second(intervals_ms: &[f64]) -> f64 {
    // A count of frames is far below 2^53, so it is exact as f64.
    1000.0 * intervals_ms.len() as f64 / intervals_ms.iter().sum::<f64>()
}

fn count_late(intervals_ms: &[f64], refresh_hz: f64) -> usize {
    // Over one and a half periods of 1000 / refresh_hz, written so that no division is rounded.
    intervals_ms
        .iter()
        .filter(|ms: &&f64| -> bool { **ms * refresh_hz > 1500.0 })
        .count()
}

fn or_null<T: ToString>(value: Option<T>) -> String {
    value.map_or_else(
        || -> String { "null".to_string() },
        |known: T| -> String { known.to_string() },
    )
}
