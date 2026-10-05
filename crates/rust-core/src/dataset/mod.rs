//! Dataset handle layer.
//!
//! Populated across Tasks 5–7:
//!
//! - [`reader`] — zarr-rs read of a single dataset (Task 7d).
//! - [`schema`] — metric schema mirroring
//!   `neo_qa4raster/src/neo_qa4raster/io/schema.py` (Task 6).
//!
//! The [`DatasetStore`] owns the opened zarr handles + small metadata
//! arrays. The streaming runner iterates pixel-by-pixel and reads
//! per-pixel slices via [`DatasetStore::read_full_pixel`] or
//! [`DatasetStore::read_pixel_column`].
//!
//! **Not `Send`**: per AGENTS.md "Never: unsafe in library code",
//! `DatasetStore` is intentionally `!Send` so the streaming runner
//! reads it sequentially and passes `Vec<f64>` buffers across rayon
//! workers (which are trivially `Send`).

use zarrs::array::{Array, ArraySubset};
use zarrs::storage::ReadableStorageTraits;

pub mod reader;
pub mod schema;

/// Typed handle over an open dataset zarr group.
pub struct DatasetStore {
    /// Variable array name (e.g. `"soil_moisture"`).
    pub variable: String,
    /// Number of timesteps (`T`).
    pub n_timesteps: u64,
    /// Number of pixels (`N`). For sparse-form datasets this is
    /// `N_land_pixels`; for dense-form datasets it is the full grid.
    pub n_pixels: u64,
    /// Handle to the `(T, N)` variable array. Read lazily by the
    /// streaming runner.
    pub var_array: Array<dyn ReadableStorageTraits>,
    /// Time axis, in nanoseconds since Unix epoch, length `T`.
    pub time_ns: Vec<i64>,
    /// Per-pixel latitude, length `N`.
    pub lat: Vec<f64>,
    /// Per-pixel longitude, length `N`.
    pub lon: Vec<f64>,
    /// Per-pixel grid-point identifier, length `N`.
    pub gpi: Vec<i64>,
    /// Sparse→full-grid pixel index mapping, read from the input
    /// zarr's `.q4r/land_mask.json` sidecar (per ADR-0031 #7 /
    /// SPEC-rust-core.md § Sparse land-pixel form).
    ///
    /// - Sparse form (sidecar present): length `N` (==
    ///   `n_pixels`); entry `k` is the full-grid SMAP pixel index of
    ///   the column at sparse position `k`. The values are ascending.
    /// - Dense form / sidecar absent: **empty** `Vec`. `N` is then
    ///   the full grid and the sparse→full mapping is the identity.
    ///
    /// The kernel does **not** branch on this field; it exists so the
    /// result-store writer can emit full-grid coordinates in its
    /// auxiliary arrays (per ADR-0027).
    pub land_pixel_id: Vec<i64>,
}

fn path_to_buf(p: &zarrs::node::NodePath) -> std::path::PathBuf {
    p.as_path().to_path_buf()
}

impl DatasetStore {
    /// Approximate seconds per Julian year (365.25 days). Used to map
    /// nanosecond timestamps onto a year axis for the Theil-Sen /
    /// stability metrics. Precision is ±1 calendar year per sample,
    /// which is sufficient for slopes expressed per decade.
    const SECONDS_PER_YEAR: f64 = 31_557_600.0_f64;
    /// Unix-epoch reference year for the year-decoding helper.
    const EPOCH_YEAR: f64 = 1970.0_f64;

    /// Decode `self.time_ns` (length `T`, nanoseconds since Unix
    /// epoch) into fractional calendar years using the
    /// `1970 + epoch_seconds / SECONDS_PER_YEAR` approximation.
    ///
    /// The Theil-Sen slope (`theil_sen_per_decade`) operates on a
    /// year axis and returns slope × 10; the year values need to be
    /// close enough that the median-of-slopes is stable to within
    /// the metric's stated tolerance (1e-6 absolute / 1e-9
    /// relative). ±1-year approximation error is well within that
    /// tolerance for any realistic slope.
    pub fn decode_years(&self) -> Vec<f64> {
        decode_years_from_ns(&self.time_ns)
    }

    /// Filtered row indices for an inclusive `(start_ns, end_ns)`
    /// window over the time axis, or `0..T` when no filter is given.
    ///
    /// Because the time axis is monotonically increasing, the result
    /// is always a contiguous ascending run — which is exactly the
    /// subset [`Self::read_pixel_column`] gathers. Shared by that
    /// reader and by [`Self::decode_years_filtered`] so a filtered
    /// run's value columns and year axis are always the same length.
    fn time_row_indices(&self, time_range: Option<(i64, i64)>) -> Vec<u64> {
        match time_range {
            Some((start_ns, end_ns)) => self
                .time_ns
                .iter()
                .enumerate()
                .filter_map(|(i, &t)| {
                    if t >= start_ns && t <= end_ns {
                        Some(i as u64)
                    } else {
                        None
                    }
                })
                .collect(),
            None => (0..self.n_timesteps).collect(),
        }
    }

    /// Decode the fractional year axis aligned to the values that
    /// [`Self::read_pixel_column`] would return under `time_range`.
    ///
    /// Uses the same row-index mask as the reader so the returned
    /// `years` slice always matches a filtered value column's length.
    /// When `time_range` is `None`, equivalent to [`Self::decode_years`].
    pub fn decode_years_filtered(&self, time_range: Option<(i64, i64)>) -> Vec<f64> {
        let indices = self.time_row_indices(time_range);
        let secs_per_year = Self::SECONDS_PER_YEAR;
        let epoch_year = Self::EPOCH_YEAR;
        indices
            .iter()
            .map(|&i| {
                let t_ns = self.time_ns[i as usize];
                let t_secs = (t_ns as f64) / 1.0e9_f64;
                epoch_year + t_secs / secs_per_year
            })
            .collect()
    }
}

/// Map a slice of nanosecond timestamps onto fractional calendar
/// years via `1970 + epoch_seconds / SECONDS_PER_YEAR`. Length must
/// match `ns.len()`.
fn decode_years_from_ns(ns: &[i64]) -> Vec<f64> {
    let secs_per_year = DatasetStore::SECONDS_PER_YEAR;
    let epoch_year = DatasetStore::EPOCH_YEAR;
    ns.iter()
        .map(|&t_ns| {
            let t_secs = (t_ns as f64) / 1.0e9_f64;
            epoch_year + t_secs / secs_per_year
        })
        .collect()
}

/// Read one pixel's full time series, restricted to `time_range`.
impl DatasetStore {
    pub fn read_full_pixel(
        &self,
        pixel_idx: u64,
        time_range: Option<(i64, i64)>,
    ) -> Result<Vec<f64>, crate::error::CoreError> {
        self.read_pixel_column(pixel_idx, time_range)
    }

    /// Read one pixel's column with optional `time_range` filter.
    pub fn read_pixel_column(
        &self,
        pixel_idx: u64,
        time_range: Option<(i64, i64)>,
    ) -> Result<Vec<f64>, crate::error::CoreError> {
        if pixel_idx >= self.n_pixels {
            return Err(crate::error::CoreError::MissingDatasetField {
                path: std::path::PathBuf::from(format!("pixel {pixel_idx}")),
                field: format!("pixel_idx {pixel_idx} >= n_pixels {}", self.n_pixels),
            });
        }

        let row_indices: Vec<u64> = self.time_row_indices(time_range);
        if row_indices.is_empty() {
            return Ok(Vec::new());
        }

        let t_start = row_indices[0];
        let t_end = row_indices.last().expect("non-empty") + 1;
        let subset = ArraySubset::new_with_start_end_inc(
            vec![t_start, pixel_idx],
            vec![t_end - 1, pixel_idx],
        )
        .map_err(|e| crate::error::CoreError::ZarrRead {
            path: path_to_buf(self.var_array.path()),
            source: format!("build subset: {e}").into(),
        })?;

        let bytes = self.var_array.retrieve_array_subset(&subset).map_err(|e| {
            crate::error::CoreError::ZarrRead {
                path: path_to_buf(self.var_array.path()),
                source: format!("retrieve pixel: {e}").into(),
            }
        })?;

        let n = row_indices.len();
        reader::decode_numeric(
            Some(self.var_array.data_type()),
            &bytes,
            n,
            path_to_buf(self.var_array.path()),
        )
    }

    /// Read the full `(T, N)` variable array as a `Vec<f64>` of length
    /// `T * N`, row-major (time-major).
    pub fn read_full(&self) -> Result<Vec<f64>, crate::error::CoreError> {
        let subset = ArraySubset::new_with_shape(self.var_array.shape().to_vec());
        let bytes = self.var_array.retrieve_array_subset(&subset).map_err(|e| {
            crate::error::CoreError::ZarrRead {
                path: path_to_buf(self.var_array.path()),
                source: format!("retrieve full: {e}").into(),
            }
        })?;
        let n = (self.n_timesteps * self.n_pixels) as usize;
        reader::decode_numeric(
            Some(self.var_array.data_type()),
            &bytes,
            n,
            path_to_buf(self.var_array.path()),
        )
    }

    /// Per-chunk pixel iteration. Yields `(chunk_t_start, chunk_data)`
    /// where `chunk_data` is `(chunk_t_size, n_pixels)` row-major.
    pub fn for_each_pixel_chunk(
        &self,
        mut f: impl FnMut(u64, &[f64]) -> Result<(), crate::error::CoreError>,
    ) -> Result<(), crate::error::CoreError> {
        let chunk_grid_shape = self.var_array.chunk_grid_shape();
        if chunk_grid_shape.len() != 2 {
            return Err(crate::error::CoreError::Internal(format!(
                "expected 2-D chunk grid, got shape {chunk_grid_shape:?}"
            )));
        }
        let chunks_per_t = chunk_grid_shape[0];
        let chunks_per_n = chunk_grid_shape[1];
        // For a regular chunk grid, every chunk has the same shape —
        // query the [0, 0] chunk to get it.
        let chunk_size =
            self.var_array
                .chunk_shape(&[0, 0])
                .map_err(|e| crate::error::CoreError::ZarrRead {
                    path: path_to_buf(self.var_array.path()),
                    source: format!("chunk_shape: {e}").into(),
                })?;
        let chunk_t_size = chunk_size[0].get();
        let chunk_n_size = chunk_size[1].get();
        for tci in 0..chunks_per_t {
            for nci in 0..chunks_per_n {
                let t_start = tci * chunk_t_size;
                let n_start = nci * chunk_n_size;
                let t_end = (t_start + chunk_t_size).min(self.n_timesteps);
                let n_end = (n_start + chunk_n_size).min(self.n_pixels);
                let subset = ArraySubset::new_with_start_end_inc(
                    vec![t_start, n_start],
                    vec![t_end - 1, n_end - 1],
                )
                .map_err(|e| crate::error::CoreError::ZarrRead {
                    path: path_to_buf(self.var_array.path()),
                    source: format!("chunk subset: {e}").into(),
                })?;
                let bytes = self.var_array.retrieve_array_subset(&subset).map_err(|e| {
                    crate::error::CoreError::ZarrRead {
                        path: path_to_buf(self.var_array.path()),
                        source: format!("retrieve chunk: {e}").into(),
                    }
                })?;
                let row_count = (t_end - t_start) as usize;
                let col_count = (n_end - n_start) as usize;
                let n_elements = row_count * col_count;
                let buf = reader::decode_numeric(
                    Some(self.var_array.data_type()),
                    &bytes,
                    n_elements,
                    path_to_buf(self.var_array.path()),
                )?;
                f(t_start, &buf)?;
            }
        }
        Ok(())
    }

    /// Read one time-aligned chunk of the variable array: the
    /// `chunk_rows` time-slices starting at `t_start`, across the
    /// full pixel range. Returns a `Vec<f64>` of length
    /// `chunk_rows * n_pixels` (row-major, time-major).
    ///
    /// Used by the streaming runner to fetch comparison chunks
    /// aligned with the reference chunk currently in memory.
    pub fn read_pixel_column_chunk(
        &self,
        t_start: u64,
        chunk_rows: usize,
    ) -> Result<Vec<f64>, crate::error::CoreError> {
        let t_end_inclusive = t_start + chunk_rows as u64 - 1;
        let n_pix_minus_1 = self.n_pixels.saturating_sub(1);
        let subset = ArraySubset::new_with_start_end_inc(
            vec![t_start, 0],
            vec![t_end_inclusive, n_pix_minus_1],
        )
        .map_err(|e| crate::error::CoreError::ZarrRead {
            path: path_to_buf(self.var_array.path()),
            source: format!("pixel column chunk subset: {e}").into(),
        })?;
        let bytes = self.var_array.retrieve_array_subset(&subset).map_err(|e| {
            crate::error::CoreError::ZarrRead {
                path: path_to_buf(self.var_array.path()),
                source: format!("retrieve pixel column chunk: {e}").into(),
            }
        })?;
        let n_elements = chunk_rows * self.n_pixels as usize;
        reader::decode_numeric(
            Some(self.var_array.data_type()),
            &bytes,
            n_elements,
            path_to_buf(self.var_array.path()),
        )
    }
}
