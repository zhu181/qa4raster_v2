//! Schema-consistency smoke test.
//!
//! Verifies that the metric schema exposed by `rust-core` is
//! internally consistent and matches the authoritative inventory in
//! [`specs/SCHEMA.md`] (the source of truth per
//! `docs/intent/deprecate-neo_qa4raster.md` § "Success criteria 4").
//!
//! Concretely:
//!
//! - **Internal consistency.** Every variant of `PairwiseMetric`,
//!   `TcolMetric`, and `StabilityMetric` has a unique, non-empty
//!   `metric_name()`; every name round-trips through `Display` +
//!   `FromStr`; `kind()` is internally consistent (pairwise scalars
//!   except `mse_decomposition` which is a tuple4; all tcol are vec3;
//!   all stability are scalar); and the public `metric_kind(name)`
//!   dispatcher returns the same answer for every variant.
//! - **`specs/SCHEMA.md` cross-check.** Every metric name produced by
//!   the Rust schema appears in the authoritative spec, and the
//!   spec's "Inventory shape summary" table agrees with the Rust
//!   inventory one-for-one (so a metric added to either side without
//!   the other fails the build).
//!
//! There is intentionally **no** filesystem walk to a sibling repo
//! and **no** skip-if-missing fallback. The test is self-contained:
//! the only file read is `specs/SCHEMA.md`, embedded at compile time
//! via `include_str!`, which lives inside the workspace and is
//! therefore always available.
//!
//! Per `specs/SPEC-rust-core.md` § Acceptance criteria and § Testing
//! Strategy. Drift between the Rust schema and the spec — in either
//! direction — fails the build.

use std::collections::BTreeSet;

use rust_core::dataset::schema::{
    metric_kind, PairwiseMetric, SchemaKind, StabilityMetric, TcolMetric, UnknownMetric,
};

/// The authoritative metric inventory spec, embedded at compile time
/// so the test stays self-contained (no runtime filesystem walk).
const SCHEMA_SPEC: &str = include_str!("../../../specs/SCHEMA.md");

/// The three metric families the spec's inventory tables use, in
/// `(family, name, shape_tag)` row order.
const METRIC_FAMILIES: [&str; 3] = ["pairwise", "tcol", "stability"];

/// Every metric name produced by the Rust schema (in schema-stable
/// order, for nicer failure messages).
fn rust_metric_names() -> Vec<&'static str> {
    let mut names: Vec<&'static str> = Vec::new();
    names.extend(PairwiseMetric::all().iter().map(|m| m.metric_name()));
    names.extend(TcolMetric::all().iter().map(|m| m.metric_name()));
    names.extend(StabilityMetric::all().iter().map(|m| m.metric_name()));
    names
}

/// Every (family, metric_name) tuple produced by the Rust schema.
fn rust_inventory() -> Vec<(&'static str, &'static str)> {
    let mut inv = Vec::new();
    for m in PairwiseMetric::all() {
        inv.push(("pairwise", m.metric_name()));
    }
    for m in TcolMetric::all() {
        inv.push(("tcol", m.metric_name()));
    }
    for m in StabilityMetric::all() {
        inv.push(("stability", m.metric_name()));
    }
    inv
}

#[test]
fn pairwise_metric_names_are_unique_and_non_empty() {
    let names: Vec<&str> = PairwiseMetric::all()
        .iter()
        .map(|m| m.metric_name())
        .collect();
    // None of the existing names is the empty string, but we want the
    // build to fail loudly if a future variant accidentally returns
    // one rather than silently passing `BTreeSet` deduplication.
    for n in &names {
        assert!(
            !n.is_empty(),
            "PairwiseMetric::metric_name() returned an empty string"
        );
    }
    let unique: BTreeSet<&str> = names.iter().copied().collect();
    assert_eq!(
        unique.len(),
        names.len(),
        "PairwiseMetric::metric_name() returned duplicate values: {names:?}",
    );
}

#[test]
fn tcol_metric_names_are_unique_and_non_empty() {
    let names: Vec<&str> = TcolMetric::all().iter().map(|m| m.metric_name()).collect();
    for n in &names {
        assert!(
            !n.is_empty(),
            "TcolMetric::metric_name() returned an empty string"
        );
    }
    let unique: BTreeSet<&str> = names.iter().copied().collect();
    assert_eq!(
        unique.len(),
        names.len(),
        "TcolMetric::metric_name() returned duplicate values: {names:?}",
    );
}

#[test]
fn stability_metric_names_are_unique_and_non_empty() {
    let names: Vec<&str> = StabilityMetric::all()
        .iter()
        .map(|m| m.metric_name())
        .collect();
    for n in &names {
        assert!(
            !n.is_empty(),
            "StabilityMetric::metric_name() returned an empty string"
        );
    }
    let unique: BTreeSet<&str> = names.iter().copied().collect();
    assert_eq!(
        unique.len(),
        names.len(),
        "StabilityMetric::metric_name() returned duplicate values: {names:?}",
    );
}

#[test]
fn no_metric_name_collides_across_families() {
    // `metric_kind`'s dispatcher tries Stability first, then
    // Pairwise, then Tcol. A name that exists in two families would
    // resolve to the wrong `SchemaKind` for one of them. Catching
    // this at test time keeps the dispatch order honest.
    let pairwise: BTreeSet<&str> = PairwiseMetric::all()
        .iter()
        .map(|m| m.metric_name())
        .collect();
    let tcol: BTreeSet<&str> = TcolMetric::all().iter().map(|m| m.metric_name()).collect();
    let stability: BTreeSet<&str> = StabilityMetric::all()
        .iter()
        .map(|m| m.metric_name())
        .collect();

    for name in &pairwise {
        assert!(
            !tcol.contains(name),
            "metric name {name:?} appears in both PairwiseMetric and TcolMetric \
             (metric_kind() dispatch order would resolve it to the wrong family)",
        );
        // Stability names carry the `bulk|` prefix, so a raw
        // pairwise/tcol name shouldn't appear in the stability set —
        // but we still check in case the prefix convention is
        // ever relaxed.
        assert!(
            !stability.contains(name),
            "metric name {name:?} appears in both PairwiseMetric and StabilityMetric \
             (metric_kind() dispatch order would resolve it to the wrong family)",
        );
    }
    for name in &tcol {
        assert!(
            !stability.contains(name),
            "metric name {name:?} appears in both TcolMetric and StabilityMetric",
        );
    }
}

#[test]
fn pairwise_kind_distribution_is_correct() {
    // Mirror of the schema intent: every pairwise metric except
    // `mse_decomposition` is a scalar; `mse_decomposition` is the
    // lone tuple4.
    for m in PairwiseMetric::all() {
        let name = m.metric_name();
        let kind = m.kind();
        if *m == PairwiseMetric::MseDecomposition {
            assert_eq!(
                kind,
                SchemaKind::Tuple4,
                "pairwise metric {name:?} expected Tuple4, got {kind}",
            );
        } else {
            assert_eq!(
                kind,
                SchemaKind::Scalar,
                "pairwise metric {name:?} expected Scalar, got {kind}",
            );
        }
    }
}

#[test]
fn tcol_kind_distribution_is_correct() {
    for m in TcolMetric::all() {
        assert_eq!(
            m.kind(),
            SchemaKind::Vec3,
            "tcol metric {:?} expected Vec3, got {}",
            m.metric_name(),
            m.kind(),
        );
    }
}

#[test]
fn stability_kind_distribution_is_correct() {
    for m in StabilityMetric::all() {
        assert_eq!(
            m.kind(),
            SchemaKind::Scalar,
            "stability metric {:?} expected Scalar, got {}",
            m.metric_name(),
            m.kind(),
        );
    }
}

#[test]
fn metric_kind_dispatcher_matches_enum_kind_for_every_variant() {
    // Mirrors the no-longer-existing `python_schema_path()` check:
    // for every enum variant, `metric_kind(name)` must return the
    // same `SchemaKind` as the variant's own `kind()` method. This
    // is the contract `metric_kind()` is documented to fulfil.
    for m in PairwiseMetric::all() {
        let name = m.metric_name();
        let dispatched =
            metric_kind(name).unwrap_or_else(|| panic!("metric_kind({name}) returned None"));
        assert_eq!(
            dispatched,
            m.kind(),
            "metric_kind({name}) returned {dispatched} but PairwiseMetric::kind() says {}",
            m.kind(),
        );
    }
    for m in TcolMetric::all() {
        let name = m.metric_name();
        let dispatched =
            metric_kind(name).unwrap_or_else(|| panic!("metric_kind({name}) returned None"));
        assert_eq!(
            dispatched,
            m.kind(),
            "metric_kind({name}) returned {dispatched} but TcolMetric::kind() says {}",
            m.kind(),
        );
    }
    for m in StabilityMetric::all() {
        let name = m.metric_name();
        let dispatched =
            metric_kind(name).unwrap_or_else(|| panic!("metric_kind({name}) returned None"));
        assert_eq!(
            dispatched,
            m.kind(),
            "metric_kind({name}) returned {dispatched} but StabilityMetric::kind() says {}",
            m.kind(),
        );
    }
}

#[test]
fn metric_kind_dispatcher_returns_none_for_unknown_names() {
    // The dispatcher's contract is `None` for unknown names (not
    // panicking). Guard with a few representative bad inputs that
    // would previously have come from the Python schema's `KeyError`
    // path.
    assert_eq!(metric_kind("not_a_metric"), None);
    assert_eq!(metric_key_for_pairwise_unknown(), None);
    // Empty string is the canonical "missing key" failure mode.
    assert_eq!(metric_kind(""), None);
    // `FromStr` on the bad input should produce the same
    // `UnknownMetric { family: "pairwise", .. }` error so callers
    // can render a useful message.
    let err: UnknownMetric = "not_a_metric"
        .parse::<PairwiseMetric>()
        .expect_err("`not_a_metric` must not parse as a PairwiseMetric variant");
    assert_eq!(err.family, "pairwise");
}

/// Helper: exercises the dispatcher via the `FromStr` path that
/// mirrors the Python dispatcher's `KeyError` on lookup miss.
fn metric_key_for_pairwise_unknown() -> Option<SchemaKind> {
    let parsed: Result<PairwiseMetric, _> = "definitely_not_a_real_metric".parse();
    parsed.ok().map(|m| m.kind())
}

#[test]
fn display_and_fromstr_round_trip_for_every_variant() {
    for m in PairwiseMetric::all() {
        let s = m.to_string();
        let parsed: PairwiseMetric = s
            .parse()
            .unwrap_or_else(|e| panic!("PairwiseMetric round-trip failed for {s:?}: {e}"));
        assert_eq!(*m, parsed, "PairwiseMetric round-trip drifted for {s:?}");
    }
    for m in TcolMetric::all() {
        let s = m.to_string();
        let parsed: TcolMetric = s
            .parse()
            .unwrap_or_else(|e| panic!("TcolMetric round-trip failed for {s:?}: {e}"));
        assert_eq!(*m, parsed, "TcolMetric round-trip drifted for {s:?}");
    }
    for m in StabilityMetric::all() {
        let s = m.to_string();
        let parsed: StabilityMetric = s
            .parse()
            .unwrap_or_else(|e| panic!("StabilityMetric round-trip failed for {s:?}: {e}"));
        assert_eq!(*m, parsed, "StabilityMetric round-trip drifted for {s:?}");
    }
}

#[test]
fn schema_kinds_have_canonical_as_str_values() {
    // The shape tags (Scalar / Vec3 / Tuple4) are part of the public
    // surface — downstream Python readers and zarr writers compare
    // against these strings. Pin them so an accidental rename breaks
    // the build rather than quietly desynchronising downstream.
    assert_eq!(SchemaKind::Scalar.as_str(), "scalar");
    assert_eq!(SchemaKind::Vec3.as_str(), "vec3");
    assert_eq!(SchemaKind::Tuple4.as_str(), "tuple4");
    assert_eq!(SchemaKind::Scalar.to_string(), "scalar");
    assert_eq!(SchemaKind::Vec3.to_string(), "vec3");
    assert_eq!(SchemaKind::Tuple4.to_string(), "tuple4");
}

/// Pull every backtick-quoted string that the spec uses as a code
/// identifier, deduplicate, and return as a sorted `BTreeSet`. The
/// spec uses `` `name` `` for metric names, shape tags, and families,
/// so this is a reasonable (if liberal) "name universe" to cross-
/// check against.
///
/// We intentionally do **not** try to parse Markdown tables; the
/// spec's prose is descriptive enough that the names appear in code
/// quotes throughout, and the table-parser would be brittle.
fn spec_name_universe() -> BTreeSet<String> {
    let mut names = BTreeSet::new();
    let mut chars = SCHEMA_SPEC.chars().peekable();
    while let Some(c) = chars.next() {
        if c != '`' {
            continue;
        }
        let mut buf = String::new();
        for inner in chars.by_ref() {
            if inner == '`' {
                break;
            }
            buf.push(inner);
        }
        // Drop empties and overly long "code" tokens that aren't
        // metric names; the metric inventory itself is the lower-
        // bound cross-check.
        if buf.is_empty() || buf.len() > 64 {
            continue;
        }
        names.insert(buf);
    }
    names
}

#[test]
fn every_rust_metric_name_appears_in_spec() {
    // Forward direction: the Rust schema cannot have a metric that
    // the spec doesn't list. This is the loud-failure path for
    // "added to Rust, forgot to update spec/SCHEMA.md".
    let names = spec_name_universe();
    for m in rust_metric_names() {
        assert!(
            names.contains(m),
            "rust-core metric {m:?} does not appear in specs/SCHEMA.md. \
             Add a row to the relevant table in the spec, then bump the inventory here.",
        );
    }
}

#[test]
fn total_metric_count_matches_spec_inventory_table() {
    // The spec's "Inventory shape summary" table lists every metric
    // exactly once, split across three rows of the markdown table
    // where the lines look like:
    //   | `pearson_r` | pairwise | `scalar` |
    // We count those rows (regardless of table position) and assert
    // the totals agree with the Rust schema.
    //
    // 13 pairwise + 3 tcol + 3 stability = 19 metrics total per
    // the spec's "Counts" footer.

    let pairwise_rows = count_table_rows_for_family("pairwise");
    let tcol_rows = count_table_rows_for_family("tcol");
    let stability_rows = count_table_rows_for_family("stability");

    assert_eq!(
        pairwise_rows,
        PairwiseMetric::all().len(),
        "specs/SCHEMA.md inventory table lists {pairwise_rows} pairwise metrics; \
         rust-core has {}. Update one to match the other.",
        PairwiseMetric::all().len(),
    );
    assert_eq!(
        tcol_rows,
        TcolMetric::all().len(),
        "specs/SCHEMA.md inventory table lists {tcol_rows} tcol metrics; \
         rust-core has {}.",
        TcolMetric::all().len(),
    );
    assert_eq!(
        stability_rows,
        StabilityMetric::all().len(),
        "specs/SCHEMA.md inventory table lists {stability_rows} stability metrics; \
         rust-core has {}.",
        StabilityMetric::all().len(),
    );

    let total = pairwise_rows + tcol_rows + stability_rows;
    let rust_total = rust_metric_names().len();
    assert_eq!(
        total, rust_total,
        "specs/SCHEMA.md inventory total ({total}) differs from rust-core \
         total ({rust_total})",
    );
}

/// Split a markdown table row into its trimmed cell values.
///
/// A plain `split('|')` is wrong for this spec: the stability metric
/// names contain a literal `|` inside a code span
/// (`` `bulk|slopeR` ``), which would otherwise be read as a cell
/// boundary and shift every later column. Track backtick spans and
/// only treat a `|` outside a span as a separator.
///
/// The empty leading / trailing cells produced by the row's outer
/// `|` characters are dropped; interior empty cells are preserved.
fn split_table_cells(line: &str) -> Vec<String> {
    let mut cells: Vec<String> = Vec::new();
    let mut buf = String::new();
    let mut in_code = false;
    for c in line.trim().chars() {
        match c {
            '`' => {
                in_code = !in_code;
                buf.push(c);
            }
            '|' if !in_code => {
                cells.push(buf.trim().to_string());
                buf.clear();
            }
            _ => buf.push(c),
        }
    }
    cells.push(buf.trim().to_string());

    while cells.first().is_some_and(|c| c.is_empty()) {
        cells.remove(0);
    }
    while cells.last().is_some_and(|c| c.is_empty()) {
        cells.pop();
    }
    cells
}

/// Count markdown table rows whose second column equals `family`.
/// The spec's pairwise / tcol / stability tables all use a
/// "Name | Family | Shape tag" layout, but they each appear in two
/// places — the per-family table and the consolidated "Inventory
/// shape summary" table — so we collapse both occurrences.
fn count_table_rows_for_family(family: &str) -> usize {
    SCHEMA_SPEC
        .lines()
        .filter(|line| {
            let trimmed = line.trim_start();
            // Skip the table-separator rows (`|---|---|---|`).
            if trimmed.starts_with("|---") {
                return false;
            }
            if !trimmed.starts_with('|') || !trimmed.ends_with('|') {
                return false;
            }
            let cells = split_table_cells(trimmed);
            cells.get(1).map(String::as_str) == Some(family)
        })
        .count()
}

#[test]
fn inventory_table_rows_match_rust_metric_names_one_for_one() {
    // Per-row cross-check: the consolidated "Inventory shape
    // summary" table lists every metric by (family, name, shape
    // tag). Each row's `name` cell must equal a Rust metric name;
    // each Rust metric name must appear in exactly one row with the
    // correct family.

    // Collect (family, name) pairs from the consolidated table only
    // (the per-family tables also have rows, but they happen to
    // duplicate the summary). We identify the consolidated table by
    // a signature line: it lives under "## Inventory shape summary".
    let marker = "## Inventory shape summary";
    let after_marker = SCHEMA_SPEC
        .find(marker)
        .unwrap_or_else(|| panic!("`{marker}` heading missing from specs/SCHEMA.md"));
    let after = &SCHEMA_SPEC[after_marker..];

    let mut spec_rows: Vec<(String, String)> = Vec::new();
    for line in after.lines() {
        let trimmed = line.trim_start();
        if trimmed.starts_with("|---") || !trimmed.starts_with('|') {
            continue;
        }
        if !trimmed.ends_with('|') {
            continue;
        }
        let cells: Vec<String> = split_table_cells(trimmed)
            .into_iter()
            .map(|s| s.trim_matches('`').to_string())
            .collect();
        // Expected layout: `| `name` | family | `shape` |`. Restrict
        // to rows whose family cell is one of the three metric
        // families so the table header (`| Name | Family | Shape tag |`)
        // and any unrelated 3-column table further down the spec
        // cannot inflate the inventory count.
        if cells.len() == 3 && METRIC_FAMILIES.contains(&cells[1].as_str()) {
            spec_rows.push((cells[1].clone(), cells[0].clone()));
        }
    }

    let rust: std::collections::BTreeSet<(&'static str, &'static str)> =
        rust_inventory().into_iter().collect();
    let spec_set: std::collections::BTreeSet<(String, String)> =
        spec_rows.iter().cloned().collect();

    assert_eq!(
        spec_rows.len(),
        rust_metric_names().len(),
        "specs/SCHEMA.md inventory summary table has {} rows; rust-core has {}. \
         Add or remove a row in the spec's `Inventory shape summary` section to match.",
        spec_rows.len(),
        rust_metric_names().len(),
    );

    for entry in &rust {
        let (family, name) = entry;
        // `spec_set` holds owned `String`s (the spec is only available
        // as `&str` at compile time), so materialise the lookup key.
        assert!(
            spec_set.contains(&((*family).to_string(), (*name).to_string())),
            "rust-core metric ({family}, {name}) is missing from the \
             `Inventory shape summary` table in specs/SCHEMA.md",
        );
    }
    for (family, name) in &spec_set {
        assert!(
            rust.contains(&(family.as_str(), name.as_str())),
            "specs/SCHEMA.md inventory summary table lists ({family}, {name}) \
             which has no matching variant in rust-core",
        );
    }
}
