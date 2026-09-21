//! Fixture loaders for the committed small zarr stores.
//!
//! Per `specs/SPEC-ref-tests.md` § Tech Stack the integration gate
//! consumes one pair-aligned zarr (`tiny_synthetic.zarr/`) plus
//! the reference values the equivalence tests compare against.
//! This module owns the **reading** half of that contract:
//!
//! - [`AlignedFixture::open`] opens the committed
//!   `fixtures/tiny_synthetic.zarr/` group via `zarrs`.
//! - [`AlignedFixture::reference_columns`] /
//!   [`AlignedFixture::comparison_columns`] return per-pixel
//!   `Vec<f64>` columns that the `rust_core::metrics::*` kernels
//!   consume directly (the same shape the streaming runner reads
//!   in Task 7d, so the equivalence test exercises the exact
//!   per-pixel data path).
//!
//! ## Fixture provenance
//!
//! The committed `tiny_synthetic.zarr/` was produced by
//!
//! ```text
//! python tests/align/build_fixtures.py --force
//! python scripts/build_references.py     # writes the same align output too
//! ```
//!
//! i.e. the same `tests/align/build_fixtures.py` script Task 12
//! wrote for unit tests, followed by one `align.reference_driven`
//! invocation to produce the pair-aligned zarr. Hand-editing
//! the committed fixture tree is forbidden by AGENTS.md "Never:
//! hand-edit zarr fixtures" — regenerate via the script if a
//! metric or the writer changes.

use std::path::{Path, PathBuf};
use std::sync::Arc;

use zarrs::array::{Array, ArraySubset};
use zarrs::filesystem::FilesystemStore;
use zarrs::group::Group;

use crate::error::FixtureError;

/// Resolved location of a committed fixture directory.
///
/// Newer fixture types (Task 15's per-dataset zarrs, the
/// `smap_one_year.zarr` / `ismn_one_year.zarr` deferred to when
/// real data lands) add new variants here rather than opening
/// raw paths at call sites.
#[derive(Debug, Clone)]
pub enum FixturePath {
    /// The committed pair-aligned synthetic fixture
    /// (`fixtures/tiny_synthetic.zarr/`). 30 days × 4 pixels,
    /// half the comparison timesteps dropped, 6-hour drift on
    /// the comparison so every ref row matches within the
    /// default 12-hour window.
    TinySynthetic,
    /// The committed `convert` per-dataset output fixture
    /// (`fixtures/convert_synthetic.zarr/`). 10 days × 5 pixels
    /// from `neo_qa4raster`'s synthetic reader, written by the real
    /// `next_qa4raster_convert` CLI (Task 15). Used by the schema
    /// compatibility tests to pin that a real `convert` output
    /// opens in both `zarrs` and `zarr-python`. No reference
    /// values exist for this fixture — it is schema-only, so
    /// `scripts/build_references.py` does not need to run when it
    /// is regenerated (SPEC-ref-tests.md § Boundaries "Ask first:
    /// Bumping fixture data" applies only to fixtures with
    /// reference values).
    ConvertSynthetic,
}

impl FixturePath {
    /// Absolute on-disk path to this fixture.
    ///
    /// Resolved relative to the workspace root (the directory
    /// holding `Cargo.toml`), which is two parents up from this
    /// crate's `CARGO_MANIFEST_DIR`. We resolve via the
    /// environment rather than `env!("CARGO_MANIFEST_DIR")` so
    /// tests can rebind the workspace via `WORKSPACE_ROOT` for
    /// out-of-tree builds (the e2e pipeline test in Task 15
    /// uses this).
    #[must_use]
    pub fn resolve(&self) -> PathBuf {
        let root = workspace_root();
        let rel = match self {
            Self::TinySynthetic => "crates/ref-tests/fixtures/tiny_synthetic.zarr",
            Self::ConvertSynthetic => "crates/ref-tests/fixtures/convert_synthetic.zarr",
        };
        root.join(rel)
    }
}

/// One opened pair-aligned fixture.
#[derive(Debug)]
pub struct AlignedFixture {
    /// The path we opened (useful for diagnostics).
    pub root: PathBuf,
    /// Time axis, nanoseconds since the Unix epoch, length `T`.
    pub time_ns: Vec<i64>,
    /// Per-pixel latitude, length `N`.
    pub lat: Vec<f64>,
    /// Per-pixel longitude, length `N`.
    pub lon: Vec<f64>,
    /// Per-pixel grid-point identifier, length `N`.
    pub gpi: Vec<i64>,
    /// Per-pixel reference column (length `T`), one per pixel.
    pub reference: Vec<Vec<f64>>,
    /// Per-pixel comparison column (length `T`), one per pixel.
    pub comparison: Vec<Vec<f64>>,
}

impl AlignedFixture {
    /// Open a committed pair-aligned fixture.
    ///
    /// # Errors
    ///
    /// Returns [`FixtureError::Open`] if the path doesn't exist
    /// or `zarrs` cannot parse the group metadata,
    /// [`FixtureError::Array`] if a required array is missing or
    /// has the wrong shape, [`FixtureError::Shape`] if the
    /// reference / comparison / time / coord arrays disagree on
    /// the `T × N` dimensions.
    pub fn open(path: &Path) -> Result<Self, FixtureError> {
        let store = Arc::new(FilesystemStore::new(path).map_err(|e| FixtureError::Open {
            path: path.to_path_buf(),
            source: format!("create filesystem store: {e}").into(),
        })?);

        // Open the root group; we don't read its metadata, just
        // use it as a sanity check that the path is a real zarr.
        Group::open(store.clone(), "/").map_err(|e| FixtureError::Open {
            path: path.to_path_buf(),
            source: format!("open group: {e}").into(),
        })?;

        let time_ns = read_1d::<i64>(&store, "time", path)?;
        let lat = read_1d::<f64>(&store, "lat", path)?;
        let lon = read_1d::<f64>(&store, "lon", path)?;
        let gpi = read_1d::<i64>(&store, "gpi", path)?;
        let (ref_2d, ref_shape) = read_2d::<f64>(&store, "reference", path)?;
        let (cmp_2d, cmp_shape) = read_2d::<f64>(&store, "comparison", path)?;

        if ref_shape != cmp_shape {
            return Err(FixtureError::Shape {
                path: path.to_path_buf(),
                detail: format!("reference shape {ref_shape:?} != comparison shape {cmp_shape:?}"),
            });
        }
        let (t, n) = (ref_shape[0], ref_shape[1]);

        if time_ns.len() as u64 != t {
            return Err(FixtureError::Shape {
                path: path.to_path_buf(),
                detail: format!(
                    "time length {} != first dim of reference {t}",
                    time_ns.len()
                ),
            });
        }
        if lat.len() as u64 != n || lon.len() as u64 != n || gpi.len() as u64 != n {
            return Err(FixtureError::Shape {
                path: path.to_path_buf(),
                detail: format!(
                    "coord length(s) lat={} lon={} gpi={} != pixel dim {n}",
                    lat.len(),
                    lon.len(),
                    gpi.len(),
                ),
            });
        }

        // Transpose row-major (T, N) → per-pixel columns.
        let reference = columns_from_2d(&ref_2d, t, n);
        let comparison = columns_from_2d(&cmp_2d, t, n);

        Ok(Self {
            root: path.to_path_buf(),
            time_ns,
            lat,
            lon,
            gpi,
            reference,
            comparison,
        })
    }

    /// Convenience constructor that opens
    /// [`FixturePath::TinySynthetic`].
    ///
    /// # Errors
    ///
    /// Same as [`Self::open`].
    pub fn open_tiny() -> Result<Self, FixtureError> {
        Self::open(&FixturePath::TinySynthetic.resolve())
    }

    /// Number of pixels `N`.
    #[must_use]
    pub fn n_pixels(&self) -> usize {
        self.reference.len()
    }

    /// Number of timesteps `T` (constant across all pixels).
    #[must_use]
    pub fn n_timesteps(&self) -> usize {
        self.reference.first().map(Vec::len).unwrap_or(0)
    }
}

// ---------------------------------------------------------------------------
// Helpers — `zarrs` does most of the heavy lifting; these wrappers
// normalise the API surface we need.
// ---------------------------------------------------------------------------

/// Open a 1-D array and read the entire column as a typed `Vec<T>`.
fn read_1d<T>(
    store: &Arc<FilesystemStore>,
    name: &str,
    fixture_path: &Path,
) -> Result<Vec<T>, FixtureError>
where
    T: zarrs::array::ElementOwned + Clone,
    Vec<T>: zarrs::array::FromArrayBytes,
{
    // `Array::open` expects a Zarr `NodePath` (always starts with
    // `/`); the bare array name without the leading slash is
    // rejected with `invalid node path`. Prepend it here.
    let node_path = format!("/{name}");
    let array = Array::open(store.clone(), &node_path).map_err(|e| FixtureError::Array {
        path: fixture_path.to_path_buf(),
        name: name.to_string(),
        source: format!("open array: {e}").into(),
    })?;
    let shape = array.shape().to_vec();
    if shape.len() != 1 {
        return Err(FixtureError::Shape {
            path: fixture_path.to_path_buf(),
            detail: format!("{name}: expected 1-D array, got shape {shape:?}"),
        });
    }
    let subset = ArraySubset::new_with_shape(vec![shape[0]]);
    array
        .retrieve_array_subset::<Vec<T>>(&subset)
        .map_err(|e| FixtureError::Array {
            path: fixture_path.to_path_buf(),
            name: name.to_string(),
            source: format!("retrieve: {e}").into(),
        })
}

/// Open a 2-D `(T, N)` array and read it as a typed `Vec<T>`,
/// returning both the flat data and the `(T, N)` shape.
fn read_2d<T>(
    store: &Arc<FilesystemStore>,
    name: &str,
    fixture_path: &Path,
) -> Result<(Vec<T>, [u64; 2]), FixtureError>
where
    T: zarrs::array::ElementOwned + Clone,
    Vec<T>: zarrs::array::FromArrayBytes,
{
    let node_path = format!("/{name}");
    let array = Array::open(store.clone(), &node_path).map_err(|e| FixtureError::Array {
        path: fixture_path.to_path_buf(),
        name: name.to_string(),
        source: format!("open array: {e}").into(),
    })?;
    let shape = array.shape().to_vec();
    if shape.len() != 2 {
        return Err(FixtureError::Shape {
            path: fixture_path.to_path_buf(),
            detail: format!("{name}: expected 2-D array, got shape {shape:?}"),
        });
    }
    let (t, n) = (shape[0], shape[1]);
    let subset = ArraySubset::new_with_shape(vec![t, n]);
    let data = array
        .retrieve_array_subset::<Vec<T>>(&subset)
        .map_err(|e| FixtureError::Array {
            path: fixture_path.to_path_buf(),
            name: name.to_string(),
            source: format!("retrieve: {e}").into(),
        })?;
    Ok((data, [t, n]))
}

/// Transpose a row-major `(T, N)` `Vec<f64>` (flat, time-major)
/// into per-pixel columns. Mirrors what the streaming runner does
/// via `DatasetStore::read_pixel_column` so the equivalence test
/// exercises the same data layout.
fn columns_from_2d(flat: &[f64], t: u64, n: u64) -> Vec<Vec<f64>> {
    let (t, n) = (t as usize, n as usize);
    debug_assert_eq!(flat.len(), t * n);
    let mut cols = Vec::with_capacity(n);
    for p in 0..n {
        let mut col = Vec::with_capacity(t);
        for row in 0..t {
            col.push(flat[row * n + p]);
        }
        cols.push(col);
    }
    cols
}

/// Resolve the workspace root.
///
/// We walk up from `CARGO_MANIFEST_DIR` (the
/// `crates/ref-tests/` directory) two parents, then to the
/// parent that contains `Cargo.toml`. This is robust against
/// being invoked from any cargo workspace member or from a
/// source build outside the sandbox.
fn workspace_root() -> PathBuf {
    let manifest = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    let candidate = manifest.parent().and_then(Path::parent);
    if let Some(root) = candidate {
        if root.join("Cargo.toml").is_file() {
            return root.to_path_buf();
        }
    }
    if let Ok(env_root) = std::env::var("WORKSPACE_ROOT") {
        let p = PathBuf::from(env_root);
        if p.join("Cargo.toml").is_file() {
            return p;
        }
    }
    manifest
        .parent()
        .and_then(Path::parent)
        .map(Path::to_path_buf)
        .unwrap_or(manifest)
}

#[cfg(test)]
mod tests {
    //! Pure-logic tests for the workspace-root resolver. The
    //! round-trip fixture-load test lives in Task 15 once the
    //! `tiny_synthetic.zarr/` is committed; this module just
    //! pins the path-resolution contract.

    use super::*;

    #[test]
    fn workspace_root_resolves_above_crates() {
        let root = workspace_root();
        assert!(
            root.join("Cargo.toml").is_file(),
            "workspace_root must point at a Cargo workspace root; got {}",
            root.display(),
        );
        assert!(
            root.join("crates/ref-tests/Cargo.toml").is_file(),
            "workspace_root must be the parent of crates/ref-tests; got {}",
            root.display(),
        );
    }

    #[test]
    fn fixture_path_resolves_under_workspace() {
        let path = FixturePath::TinySynthetic.resolve();
        assert!(
            path.ends_with("crates/ref-tests/fixtures/tiny_synthetic.zarr"),
            "tiny_synthetic fixture path should live under crates/ref-tests/fixtures/; got {}",
            path.display(),
        );
    }

    #[test]
    fn convert_fixture_path_resolves_under_workspace() {
        let path = FixturePath::ConvertSynthetic.resolve();
        assert!(
            path.ends_with("crates/ref-tests/fixtures/convert_synthetic.zarr"),
            "convert_synthetic fixture path should live under crates/ref-tests/fixtures/; got {}",
            path.display(),
        );
        assert!(
            path.is_dir(),
            "the committed convert fixture must exist; got {}",
            path.display(),
        );
    }
}
