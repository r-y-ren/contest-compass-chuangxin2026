# Datasheet for `uav-link-jamming-paired` (v0.1)

*Structured following [Datasheets for Datasets](https://arxiv.org/abs/1803.09010) (Gebru et al., 2021).*

---

## 1. Motivation

`uav-link-jamming-paired` (v0.1) is a benchmark RF-IQ and link-KPI dataset for studying electromagnetic jamming effects on self-built UAV control/telemetry radio links and classifying jamming waveform styles from raw complex baseband recordings.

Previously, hardware recordings and serial link packet-error-rate (PER) logs were stored separately or annotated with post-hoc step heuristics, resulting in zero paired real-device recordings with synchronized per-step link KPIs and misaligned annotation windows. Version 0.1 addresses this gap by organizing hardware recordings into three explicitly scoped subsets (`paired`, `corpus`, and `legacy`), trimmed strictly to annotated emission windows with machine-readable `index.json` and `SHA256SUMS` integrity manifests.

---

## 2. Composition

Each instance in the dataset is a SigMF v1.2 recording pair (`.sigmf-meta` JSON metadata + `.sigmf-data` binary complex IQ samples, `cf32_le` little-endian interleaved float32 I/Q), accompanied by a root `index.json`, `SHA256SUMS`, and this `DATASHEET.md`.

The release comprises three subsets (simulation / `sim` domain recordings are strictly excluded):

1. **`paired`**: Real-hardware (USRP B210) recordings acquired under the synchronized emission-window protocol, where every SigMF annotation carries aligned per-step link KPIs (`jam:kpi_source` in `{"nrf24", "esp32"}`, `jam:per`, `jam:n_judged`, `jam:n_frames`, `jam:n_sent`, `jam:n_lost`, `jam:comparable`) alongside `jam:annotation_quality` and `jam:energy_ratio`.
2. **`corpus`**: Multi-configuration waveform recognition corpus covering six jamming styles (`sweep`, `tone`, `chirp`, `bandlimited_noise`, `partial_band`, `pulse`) across multiple parameter configurations per style for configuration-grouped cross-validation. Per-step link KPIs are not required on `corpus` recordings.
3. **`legacy`**: Archival set of **41** real-device USRP B210 recordings collected under the earlier stepped-sweep protocol. **Important subset properties:** single-configuration per recording, annotations derived by legacy heuristic (extrapolated from `power_step` timestamps rather than direct transmission-span timestamps), and the highest attenuation step window is nearly empty (short-burst protocol where ~0.45 s bursts or 10 ms tones preceded a 10-frame judgment window and stopped upon link failure).

**v0.1 realized counts** (local build via `build_dataset_release`, validated by `validate_dataset_release` on 2026-11-26): **paired=17**, **corpus=42**, **legacy=41**, **total=100**. `paired` covers R190 non-corpus joint-capture rounds (ESP32×3 + NRF24 matrix / failure / D2 retries); `corpus` covers R190 six-style × multi-config recognition rounds (including pulse A/B/C after knob correction).

`index.json` provides random-access metadata for every entry: `run_id`, `subset` (`paired` | `corpus` | `legacy`), `style`, `config_signature`, `kpi_source`, `sha256`, `meta_path`, and `data_path`.

---

## 3. Collection Process

- **Hardware & Environment**: Recordings were captured in a shielded RF laboratory enclosure using an Ettus USRP B210 SDR (`core:datatype: "cf32_le"`) connected to self-built prototype links (NRF24L01+ 2.4 GHz link and ESP32 Wi-Fi/UDP link). No commercial UAVs or over-the-air transmissions were used.
- **Compliance Guardrails**: All scenarios enforce hardware power limits, ISM band whitelists (2.4 GHz / 5.8 GHz), and mandatory laboratory-shielding declarations prior to execution.
- **Synchronization**: For `paired` runs, actual transmission intervals `[tx_start_ts, tx_stop_ts]` recorded on the host monotonic clock are mapped onto the SDR sample timeline (`core:sample_start`, `core:sample_count`), and serial link `judge_window` events are joined by step index (`level_index`) without rounding or re-averaging raw counts.

---

## 4. Preprocessing / Cleaning / Labeling

- **Window Trimming (`trim_to_annotations`)**: To keep release size compact while preserving transition context, raw IQ streams are trimmed strictly to the union of annotated sample intervals expanded by `±0.1 s` margin on each side and clamped to `[0, total_samples)`. Overlapping or adjacent padded windows are merged, `core:num_samples` in `global` is updated, and `core:sample_start` / `core:sample_count` on `annotations` and `captures` are translated to match the trimmed sample offsets without altering sample scaling or `jam:*` metadata.
- **Domain Filtering**: Simulation (`sim` domain / `SimBackend`) recordings are excluded during dataset assembly so real-hardware measurements and synthetic loopback data are never mixed.
- **Annotation Namespace (`jam:`)**:
  - `global`: `jam:backend`, `jam:clock_ref`, `jam:run_id`, `jam:invalid_samples`, `jam:annotation_status`.
  - `captures`: `jam:window_start_ts`.
  - `annotations`: `jam:style`, `jam:power_db`, `jam:params`, `jam:annotation_quality`, `jam:energy_ratio`, and (for `paired` entries) `jam:kpi_source`, `jam:per`, `jam:n_judged`, `jam:n_frames`, `jam:n_sent`, `jam:n_lost`, `jam:comparable`.

---

## 5. Uses

### Intended Uses
- Benchmarking jamming waveform classification models under both recording-level and configuration-level leave-one-out cross-validation (`corpus` and `paired`).
- Modeling the relationship between physical SDR interference spectra/power levels and link-layer PER degradation (`paired`).
- Reproducible offline SDR replay via `read_sigmf_timeline` (`--backend replay`).

### Out-of-Scope / Non-Intended Uses
- Direct comparison of PER or failure-level thresholds between `legacy` short-burst runs and `paired` full-sweep runs (the two protocols measure different duty-cycle regimes).
- Treating nominal attenuation/gain step settings (`jam:power_db`) as calibrated absolute radiated EIRP in dBm without external path-loss characterization.
- Extrapolating link failure thresholds from self-built NRF24/ESP32 links directly to proprietary commercial UAV control protocols.

---

## 6. Distribution

- **License**: All data, SigMF recordings, metadata, and index files in this dataset release are distributed under **Creative Commons Attribution 4.0 International (CC-BY-4.0)** (see `LICENSE-DATA` in the code repository).
- **Local Release & Publication Status**: This v0.1 release bundle is built and validated locally via `build_dataset_release` and `validate_dataset_release`. **No Zenodo upload or public release has been performed**; external upload requires explicit user approval.

---

## 7. Maintenance

- **Integrity Verification**: Every release directory includes `SHA256SUMS` (compatible with `sha256sum -c`) and can be verified locally using `python -m src.validate_dataset_release <dataset_dir>`, which checks meta/data pairing, SHA-256 digests, `index.json` schema completeness, and numeric KPI presence across all `paired` annotations.
- **Versioning**: Releases follow semantic versioning (`v0.1`). Future updates adding newly collected paired rounds or calibrated gain tables will increment minor/patch versions without silently mutating historical `legacy` spans.

---

## 8. Limitations

1. **`legacy` Subset Limitations**: The `legacy` subset consists of single-configuration recordings whose annotations were derived by a legacy heuristic (`power_step` timestamp extrapolation), leaving the highest attenuation step window nearly empty and unsuitable for direct quantitative comparison with `paired` runs.
2. **Uncalibrated Nominal Levels**: `jam:power_db` reflects nominal SDR/attenuator step targets rather than NIST-traceable absolute RF power at the receiver input.
3. **DUT Protocol Scope**: Evaluated links are self-built NRF24L01+ and ESP32 prototypes in a shielded box rather than commercial UAV flight-controller protocols.
4. **No Simulation Data Included**: `sim` domain recordings are intentionally omitted; cross-domain sim-to-real transfer requires separate simulation runs.
5. **Local-Only Release State**: Zenodo DOI assignment and remote upload have not been executed in v0.1 pending explicit approval.
