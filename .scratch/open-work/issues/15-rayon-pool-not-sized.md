# 15: The rayon pool is not sized to physical cores, contrary to `SPEC-rust-core.md`

**Found:** 2026-10-18, by auditing the code against the specs while building
`docs/next_qa4raster-design-figure.tex`. Not a migration from `tasks/todo.md` —
a new finding.

**What is wrong:** `specs/SPEC-rust-core.md:167-168` (Tech Stack table) says:

> | Parallelism | `rayon` thread pool, **sized to physical cores** |

There is **no `ThreadPoolBuilder` and no `RAYON_NUM_THREADS` anywhere in
`crates/`**. Grep for `ThreadPoolBuilder|RAYON_NUM_THREADS|ThreadPool` returns
no construction site. The pool is rayon's default, which is
`std::thread::available_parallelism()` — i.e. **logical** CPUs.

A second, smaller mismatch: `SPEC-rust-core.md:553` and
`specs/SPEC-rust-core.md:599-615` state the default batch size as
`num_cpus`, while `crates/rust-core/src/stream/mod.rs:368` uses
`rayon::current_num_threads()`. Those differ whenever the machine has SMT.

Note the direction of the error: the **documented** setting (physical) is the
more conservative one. The code is less conservative than the spec claims.

**Status:** needs-triage — undischarged **Ask first** gate. Two resolutions,
and the choice has a cost:

- (a) construct a `rayon::ThreadPoolBuilder` with `num_cpus()` (physical
  cores) so the code matches the spec, or
- (b) amend `SPEC-rust-core.md:168` to say the pool is rayon's default
  (logical CPUs) and that the physical/logical distinction is unhandled.

(a) is a real behaviour change on SMT machines and needs a performance
measurement to justify it — and no such measurement exists (§ see below).
(b) is a one-line correction.

⚠️ **Do not "fix" this by adding a thread pool without measuring.** The only
parallelism change ever measured in this repository came out at **1.0×** and
was removed: `docs/performance-envelope.md:315-331` records 43 MB/s at one
thread against 42 MB/s at four on the network-backed volume, and
`TestTheWalkIsNotOversold` in
`tools/convert/tests/test_provenance_hash_progress.py` pins those numbers "so
the idea is not re-added on intuition".

**Specs:** `specs/SPEC-rust-core.md` § Tech Stack, § Success criteria,
§ Resolved Decisions #4
**Related:** ticket `14` — both concern the same `batch_size` line.

## Acceptance criteria

- [ ] Decision recorded: build the pool as documented, or correct the spec
- [ ] If (a): a measurement on real hardware justifies physical-core sizing
      before it lands; `docs/performance-envelope.md` updated with the result
- [ ] If (b): `SPEC-rust-core.md:168` and the `num_cpus` /
      `rayon::current_num_threads()` mismatch at `:553` corrected, spec Changelog
      updated

**Blocked by:** nothing for (b). (a) is blocked on hardware with a known
SMT topology — `docs/performance-envelope.md:18-23` records the box as
"8 logical CPUs" without stating physical count.
