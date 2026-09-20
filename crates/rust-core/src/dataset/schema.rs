//! Metric schema — mirrors `neo_qa4raster/src/neo_qa4raster/io/schema.py`.
//!
//! Per `specs/SPEC-rust-core.md` § Project Structure, this file owns the
//! typed mirror of `PAIRWISE_METRICS`, `TCOL_METRICS`, and
//! `STABILITY_METRICS`. The Python source is the bug-for-bug ground truth
//! for metric names and shapes (see `AGENTS.md` "Authoritative external
//! reference"); a test in this file (`schema_equivalence_test`) reads
//! the Python source at test time and asserts every Rust enum value's
//! `metric_name()` round-trips to a Python key, and vice versa.
//!
//! The enums are `#[non_exhaustive]` so future schema additions land
//! without breaking the FFI surface; downstream pattern matches must
//! keep a `_` arm.

use std::fmt;
use std::str::FromStr;

/// One pairwise metric, named to match the keys in
/// `neo_qa4raster/src/neo_qa4raster/io/schema.py::PAIRWISE_METRICS`.
///
/// `#[non_exhaustive]` so adding a metric to the Python schema and
/// dropping it here later doesn't break downstream `match` arms. New
/// variants must implement [`PairwiseMetric::metric_name`] and
/// [`PairwiseMetric::kind`] returning the matching [`SchemaKind`].
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
#[non_exhaustive]
pub enum PairwiseMetric {
    /// Pearson product-moment correlation coefficient.
    PearsonR,
    /// Spearman rank correlation coefficient.
    SpearmanR,
    /// Kendall rank correlation coefficient (τ).
    KendallTau,
    /// Mean error (comparison − reference).
    Bias,
    /// Root-mean-square deviation.
    RMSD,
    /// Unbiased root-mean-square deviation (after bias removal).
    UBRMSD,
    /// MSE decomposition: `(mse, bias², variance, correlation²)`.
    MseDecomposition,
    /// Normalised RMSD (RMSD / range of reference).
    NRMSD,
    /// Average absolute deviation.
    AAD,
    /// Median absolute deviation.
    MAD,
    /// Median signed deviation.
    MSD,
    /// Nash–Sutcliffe model efficiency.
    NashSutcliffe,
    /// Index of agreement (Willmott).
    IndexOfAgreement,
}

impl PairwiseMetric {
    /// Canonical Python schema key. Must match `PAIRWISE_METRICS[name]`
    /// in `neo_qa4raster/src/neo_qa4raster/io/schema.py` byte-for-byte.
    #[must_use]
    pub const fn metric_name(self) -> &'static str {
        match self {
            Self::PearsonR => "pearson_r",
            Self::SpearmanR => "spearman_r",
            Self::KendallTau => "kendall_tau",
            Self::Bias => "bias",
            Self::RMSD => "rmsd",
            Self::UBRMSD => "ubrmsd",
            Self::MseDecomposition => "mse_decomposition",
            Self::NRMSD => "nrmsd",
            Self::AAD => "aad",
            Self::MAD => "mad",
            Self::MSD => "msd",
            Self::NashSutcliffe => "nash_sutcliffe",
            Self::IndexOfAgreement => "index_of_agreement",
        }
    }

    /// Output shape kind, matching the Python schema's value column.
    #[must_use]
    pub const fn kind(self) -> SchemaKind {
        // Matches `PAIRWISE_METRICS` in schema.py as of this writing.
        // Single source of truth — keep in sync with the Python file.
        match self {
            Self::MseDecomposition => SchemaKind::Tuple4,
            Self::PearsonR
            | Self::SpearmanR
            | Self::KendallTau
            | Self::Bias
            | Self::RMSD
            | Self::UBRMSD
            | Self::NRMSD
            | Self::AAD
            | Self::MAD
            | Self::MSD
            | Self::NashSutcliffe
            | Self::IndexOfAgreement => SchemaKind::Scalar,
        }
    }

    /// Every pairwise metric in schema-stable order. Used by the
    /// streaming runner when `MetricSpec::All` is requested.
    #[must_use]
    pub const fn all() -> &'static [Self] {
        &[
            Self::PearsonR,
            Self::SpearmanR,
            Self::KendallTau,
            Self::Bias,
            Self::RMSD,
            Self::UBRMSD,
            Self::MseDecomposition,
            Self::NRMSD,
            Self::AAD,
            Self::MAD,
            Self::MSD,
            Self::NashSutcliffe,
            Self::IndexOfAgreement,
        ]
    }
}

impl fmt::Display for PairwiseMetric {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.metric_name())
    }
}

impl FromStr for PairwiseMetric {
    type Err = UnknownMetric;
    fn from_str(s: &str) -> Result<Self, Self::Err> {
        Self::all()
            .iter()
            .copied()
            .find(|m| m.metric_name() == s)
            .ok_or_else(|| UnknownMetric {
                family: "pairwise",
                name: s.to_string(),
            })
    }
}

/// One triple-collocation metric, named to match the keys in
/// `neo_qa4raster/src/neo_qa4raster/io/schema.py::TCOL_METRICS`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
#[non_exhaustive]
pub enum TcolMetric {
    /// Signal-to-noise ratio per dataset of the triple.
    Snr,
    /// Error standard deviation per dataset.
    ErrStd,
    /// Sensitivity (β) per dataset.
    Beta,
}

impl TcolMetric {
    /// Canonical Python schema key.
    #[must_use]
    pub const fn metric_name(self) -> &'static str {
        match self {
            Self::Snr => "snr",
            Self::ErrStd => "err_std",
            Self::Beta => "beta",
        }
    }

    /// Output shape kind — `Vec3`, one value per dataset in the triple.
    #[must_use]
    pub const fn kind(self) -> SchemaKind {
        match self {
            Self::Snr | Self::ErrStd | Self::Beta => SchemaKind::Vec3,
        }
    }

    /// Every tcol metric in schema-stable order.
    #[must_use]
    pub const fn all() -> &'static [Self] {
        &[Self::Snr, Self::ErrStd, Self::Beta]
    }
}

impl fmt::Display for TcolMetric {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.metric_name())
    }
}

impl FromStr for TcolMetric {
    type Err = UnknownMetric;
    fn from_str(s: &str) -> Result<Self, Self::Err> {
        Self::all()
            .iter()
            .copied()
            .find(|m| m.metric_name() == s)
            .ok_or_else(|| UnknownMetric {
                family: "tcol",
                name: s.to_string(),
            })
    }
}

/// One stability metric, named to match the keys in
/// `neo_qa4raster/src/neo_qa4raster/io/schema.py::STABILITY_METRICS`.
///
/// Stability metric names carry a `bulk|` prefix per the schema (see
/// `schema.py` `STABILITY_METRICS`); the enum variant is bare and the
/// `metric_name()` method returns the full prefixed key.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
#[non_exhaustive]
pub enum StabilityMetric {
    /// Slope of the reference itself (`bulk|slopeR`).
    BulkSlopeR,
    /// Slope of the bias series (`bulk|slopeBIAS`).
    BulkSlopeBias,
    /// Slope of the unbiased RMSD series (`bulk|slopeurmsd`).
    BulkSlopeUrmsd,
}

impl StabilityMetric {
    /// Canonical Python schema key (with `bulk|` prefix per
    /// `STABILITY_METRICS` in schema.py).
    #[must_use]
    pub const fn metric_name(self) -> &'static str {
        match self {
            Self::BulkSlopeR => "bulk|slopeR",
            Self::BulkSlopeBias => "bulk|slopeBIAS",
            Self::BulkSlopeUrmsd => "bulk|slopeurmsd",
        }
    }

    /// Output shape kind. All three stability metrics are scalars.
    #[must_use]
    pub const fn kind(self) -> SchemaKind {
        match self {
            Self::BulkSlopeR | Self::BulkSlopeBias | Self::BulkSlopeUrmsd => SchemaKind::Scalar,
        }
    }

    /// Every stability metric in schema-stable order.
    #[must_use]
    pub const fn all() -> &'static [Self] {
        &[Self::BulkSlopeR, Self::BulkSlopeBias, Self::BulkSlopeUrmsd]
    }
}

impl fmt::Display for StabilityMetric {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.metric_name())
    }
}

impl FromStr for StabilityMetric {
    type Err = UnknownMetric;
    fn from_str(s: &str) -> Result<Self, Self::Err> {
        Self::all()
            .iter()
            .copied()
            .find(|m| m.metric_name() == s)
            .ok_or_else(|| UnknownMetric {
                family: "stability",
                name: s.to_string(),
            })
    }
}

/// Output tensor kind, mirroring the value column in
/// `neo_qa4raster/src/neo_qa4raster/io/schema.py`.
///
/// `Vec3` is one value per dataset of a triple-collocation triple.
/// `Tuple4` is the 4-element decomposition `(mse, bias², var, corr²)`
/// from `mse_decomposition`.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub enum SchemaKind {
    /// Single floating-point scalar per pixel.
    Scalar,
    /// Three scalars per pixel — one per dataset in the tcol triple.
    Vec3,
    /// Four scalars per pixel — the `mse_decomposition` tuple.
    Tuple4,
}

impl SchemaKind {
    /// Canonical Python schema value-string. Must match the value
    /// column in `PAIRWISE_METRICS` / `TCOL_METRICS` / `STABILITY_METRICS`.
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Scalar => "scalar",
            Self::Vec3 => "vec3",
            Self::Tuple4 => "tuple4",
        }
    }
}

impl fmt::Display for SchemaKind {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

/// Returned by `FromStr` on the three metric enums when the input
/// string is not a recognised schema key.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct UnknownMetric {
    /// `"pairwise"` / `"tcol"` / `"stability"`.
    pub family: &'static str,
    /// The bad input string.
    pub name: String,
}

impl fmt::Display for UnknownMetric {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(
            f,
            "unknown {} metric name {:?} (expected one of the {} metric names)",
            self.family, self.name, self.family,
        )
    }
}

impl std::error::Error for UnknownMetric {}

/// Resolve a metric name (e.g. `"pearson_r"`, `"bulk|slopeR"`,
/// `"snr"`) to its [`SchemaKind`], mirroring
/// `neo_qa4raster.io.schema.metric_kind`.
///
/// Returns `None` for unknown names. Per the Python source, stability
/// names (`"bulk|..."`) are matched by full key; tcol / pairwise by
/// the base name after the `|` split.
#[must_use]
pub fn metric_kind(name: &str) -> Option<SchemaKind> {
    let base = name.split('|').next_back().unwrap_or(name);
    if let Ok(m) = name.parse::<StabilityMetric>() {
        return Some(m.kind());
    }
    if let Ok(m) = base.parse::<PairwiseMetric>() {
        return Some(m.kind());
    }
    if let Ok(m) = base.parse::<TcolMetric>() {
        return Some(m.kind());
    }
    None
}

#[cfg(test)]
mod tests {
    //! Internal unit tests for the schema mirror. These are pure-logic
    //! tests that don't touch the filesystem.
    //!
    //! The cross-language equivalence test (which reads the Python
    //! schema source) lives in `tests/schema_smoke.rs` so it shows up
    //! under `cargo test --test schema_smoke`, matching
    //! `specs/SPEC-rust-core.md` § Project Structure.

    use super::*;

    #[test]
    fn pairwise_names_match_python_keys() {
        // Snapshot of `PAIRWISE_METRICS` keys from
        // neo_qa4raster/src/neo_qa4raster/io/schema.py.
        const PYTHON_KEYS: &[&str] = &[
            "pearson_r",
            "spearman_r",
            "kendall_tau",
            "bias",
            "rmsd",
            "ubrmsd",
            "mse_decomposition",
            "nrmsd",
            "aad",
            "mad",
            "msd",
            "nash_sutcliffe",
            "index_of_agreement",
        ];
        let rust_names: Vec<&str> = PairwiseMetric::all()
            .iter()
            .map(|m| m.metric_name())
            .collect();
        assert_eq!(rust_names, PYTHON_KEYS, "PairwiseMetric names drifted");
    }

    #[test]
    fn tcol_names_match_python_keys() {
        const PYTHON_KEYS: &[&str] = &["snr", "err_std", "beta"];
        let rust_names: Vec<&str> = TcolMetric::all().iter().map(|m| m.metric_name()).collect();
        assert_eq!(rust_names, PYTHON_KEYS, "TcolMetric names drifted");
    }

    #[test]
    fn stability_names_match_python_keys() {
        // Note: Python schema stores the `bulk|` prefix in the key.
        const PYTHON_KEYS: &[&str] = &["bulk|slopeR", "bulk|slopeBIAS", "bulk|slopeurmsd"];
        let rust_names: Vec<&str> = StabilityMetric::all()
            .iter()
            .map(|m| m.metric_name())
            .collect();
        assert_eq!(rust_names, PYTHON_KEYS, "StabilityMetric names drifted");
    }

    #[test]
    fn mse_decomposition_is_tuple4_others_scalar() {
        assert_eq!(PairwiseMetric::MseDecomposition.kind(), SchemaKind::Tuple4);
        for m in PairwiseMetric::all() {
            if *m != PairwiseMetric::MseDecomposition {
                assert_eq!(m.kind(), SchemaKind::Scalar, "{m} should be scalar");
            }
        }
    }

    #[test]
    fn tcol_metrics_are_vec3() {
        for m in TcolMetric::all() {
            assert_eq!(m.kind(), SchemaKind::Vec3, "{m} should be vec3");
        }
    }

    #[test]
    fn stability_metrics_are_scalar() {
        for m in StabilityMetric::all() {
            assert_eq!(m.kind(), SchemaKind::Scalar, "{m} should be scalar");
        }
    }

    #[test]
    fn round_trip_display_parse() {
        for m in PairwiseMetric::all() {
            let s = m.to_string();
            let parsed: PairwiseMetric = s.parse().expect("round-trip");
            assert_eq!(*m, parsed);
        }
        for m in TcolMetric::all() {
            let s = m.to_string();
            let parsed: TcolMetric = s.parse().expect("round-trip");
            assert_eq!(*m, parsed);
        }
        for m in StabilityMetric::all() {
            let s = m.to_string();
            let parsed: StabilityMetric = s.parse().expect("round-trip");
            assert_eq!(*m, parsed);
        }
    }

    #[test]
    fn metric_kind_dispatch_matches_python() {
        // Mirrors the order of lookups in
        // neo_qa4raster.io.schema.metric_kind:
        //   1. stability by full key
        //   2. pairwise by base name
        //   3. tcol by base name
        assert_eq!(
            metric_kind("bulk|slopeR"),
            Some(SchemaKind::Scalar),
            "stability by full key"
        );
        assert_eq!(
            metric_kind("pearson_r"),
            Some(SchemaKind::Scalar),
            "pairwise scalar"
        );
        assert_eq!(
            metric_kind("mse_decomposition"),
            Some(SchemaKind::Tuple4),
            "pairwise tuple4"
        );
        assert_eq!(metric_kind("snr"), Some(SchemaKind::Vec3), "tcol vec3");
        assert_eq!(metric_kind("not_a_metric"), None);
    }

    #[test]
    fn unknown_metric_display_is_helpful() {
        let err = "nope".parse::<PairwiseMetric>().unwrap_err();
        assert!(err.to_string().contains("pairwise"));
        assert!(err.to_string().contains("nope"));
    }
}
