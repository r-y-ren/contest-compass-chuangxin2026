# SigMF Extension Proposal Draft (`jam:` Namespace)

> **Status**: Draft issue text prepared for `sigmf/community-extensions` (not yet submitted; external submission requires explicit approval).
>
> **Companion Example**: [`docs/sigmf_jam_example.sigmf-meta`](sigmf_jam_example.sigmf-meta)

---

## Proposed GitHub Issue

**Target Repository**: `sigmf/community-extensions`  
**Title**: `[Extension Proposal] jam: Metadata Namespace for Controlled RF Jamming & Link-Impact Recordings`

### Issue Body

#### Motivation

Existing SigMF core namespaces (`core:`, `antenna:`, `capture_details:`, `signal:`, `spatial:`, `traceability:`) describe RF capture geometry, signal classification, and emitter details, but no existing SigMF core or community extension captures **controlled electromagnetic jamming experiments paired with victim-link KPI measurements**.

When recording IQ data during stepped-power jamming resilience tests against live wireless links (e.g., 2.4 GHz UAV C2/telemetry links), consumers need a standardized way to co-locate:

1. **Run & instrumentation provenance** (`jam:backend`, `jam:clock_ref`, `jam:run_id`, `jam:invalid_samples`) and capture window timing (`jam:window_start_ts`).
2. **Per-step jamming waveform truth** (`jam:style`, `jam:power_db`, `jam:params`, `jam:params_note`).
3. **Emission-to-recording alignment & quality flags** (`jam:annotation_status`, `jam:annotation_clamped`, `jam:annotation_quality`, `jam:energy_ratio`) so downstream ML classifiers and dataset curators can distinguish verified high-duty emission segments from truncated, unconfirmed, or non-overlapping windows.
4. **Co-windowed link-layer KPI measurements** (`jam:kpi_source`, `jam:per`, `jam:n_judged`, `jam:n_frames`, `jam:n_sent`, `jam:n_lost`, `jam:comparable`) aligned by stepped level index, while strictly separating hardware serial measurements from simulation runs.

We would like to gauge interest in contributing a `jam` extension specification (and JSON Schema) to `sigmf/community-extensions` before opening a formal PR.

---

#### Complete `jam:` Namespace Field Table

##### 1. `global` Object Fields

| Field | Type | Required | Description |
|---|---|---|---|
| `jam:backend` | `string` | Yes | SDR/generator backend identifier used for the run (e.g., `"b210"`, `"sim"`, `"replay"`). |
| `jam:clock_ref` | `string \| null` | No | Clock reference used during capture/annotation alignment (e.g., `"software"`, `"gpsdo"`, or `null`). |
| `jam:run_id` | `string` | Yes | Unique run identifier linking the recording to run-level telemetry and protocol logs. |
| `jam:invalid_samples` | `integer` | No | Count of non-complex input elements replaced with `0+0j` placeholders during `cf32_le` archival (`>= 0`). |
| `jam:annotation_status` | `string` | No | Recording-level annotation degradation status when per-step spans cannot be computed: `"no_steps"` or `"no_window"`. |

##### 2. `captures` Array Element Fields

| Field | Type | Required | Description |
|---|---|---|---|
| `jam:window_start_ts` | `number \| null` | No | Host monotonic clock timestamp (milliseconds) at the start of the recording capture window, used as the time origin for emission-span sample conversion. |

##### 3. `annotations` Array Element Fields

| Field | Type | Required | Description |
|---|---|---|---|
| `jam:style` | `string` | Yes | Jamming waveform class label (e.g., `"tone"`, `"bandlimited_noise"`, `"sweep"`, `"chirp"`, `"pulse"`, `"partial_band"`). |
| `jam:power_db` | `number \| null` | No | Nominal stepped power or TX gain setting (in dB or dBm per backend convention) for this annotation segment. |
| `jam:params` | `object` | Yes | Waveform-specific parameter dictionary (e.g., `bandwidth_hz`, `pulse_width_s`, `repeat_hz`). |
| `jam:params_note` | `string` | No | Set to `"stringified"` when `jam:params` contained non-JSON-native objects that were converted via `str()`. |
| `jam:annotation_status` | `string` | No | Segment-level alignment status: `"no_overlap"` (span outside recording or zero length) or `"tx_stop_unconfirmed"` (missing TX stop timestamp; end falls back to capture window end). |
| `jam:annotation_clamped` | `boolean` | No | Set to `true` when `core:sample_start` or `core:sample_count` was clamped to `[0, core:num_samples]`. |
| `jam:annotation_quality` | `string` | No | Emission-window quality indicator: `"good"` or `"low"` (`"low"` when `core:sample_count == 0`, `jam:energy_ratio < 0.8`, `jam:energy_ratio` is `null`, or `tx_stop_unconfirmed`). |
| `jam:energy_ratio` | `number \| null` | No | Measured fraction of active emission blocks / energy within `[core:sample_start, core:sample_start + core:sample_count)` (`[0.0, 1.0]`, rounded to 4 decimal places), or `null` if unmeasurable. |
| `jam:kpi_source` | `string` | No | Victim link KPI source for this step: hardware link (`"nrf24"`, `"esp32"`) or `"sim"`. When `"sim"`, numeric KPI fields below are omitted to avoid conflating simulated and hardware link metrics. |
| `jam:per` | `number \| null` | No | Mean packet error rate (`per_mean`) measured over the step's judged KPI window (hardware sources only). |
| `jam:n_judged` | `integer \| null` | No | Number of valid judged KPI frames/rows in the step window (hardware sources only). |
| `jam:n_frames` | `integer \| null` | No | Total link acquisition frames observed in the step window (hardware sources only). |
| `jam:n_sent` | `integer \| null` | No | Total victim link packets transmitted across the step window (hardware sources only). |
| `jam:n_lost` | `integer \| null` | No | Total victim link packets lost or errored across the step window (hardware sources only). |
| `jam:comparable` | `boolean \| null` | No | Whether the step window satisfies the minimum valid-frame threshold for cross-step comparison (hardware sources only). |

---

#### Minimal Example (`.sigmf-meta`)

See [`docs/sigmf_jam_example.sigmf-meta`](sigmf_jam_example.sigmf-meta):

```json
{
  "global": {
    "core:datatype": "cf32_le",
    "core:sample_rate": 1000000.0,
    "core:version": "1.2.0",
    "core:num_samples": 1000000,
    "jam:backend": "b210",
    "jam:clock_ref": "software",
    "jam:run_id": "20261126-example-01",
    "jam:invalid_samples": 0
  },
  "captures": [
    {
      "core:sample_start": 0,
      "core:frequency": 2476000000.0,
      "jam:window_start_ts": 1000.0
    }
  ],
  "annotations": [
    {
      "core:sample_start": 50000,
      "core:sample_count": 500000,
      "jam:style": "bandlimited_noise",
      "jam:power_db": -10.0,
      "jam:params": {
        "bandwidth_hz": 500000.0
      },
      "jam:annotation_quality": "good",
      "jam:energy_ratio": 0.9642,
      "jam:kpi_source": "nrf24",
      "jam:per": 0.0,
      "jam:n_judged": 10,
      "jam:n_frames": 10,
      "jam:n_sent": 200,
      "jam:n_lost": 0,
      "jam:comparable": true
    }
  ]
}
```

#### Questions for Maintainers

1. Is `sigmf/community-extensions` the right home for `jam:`, given that `jam:kpi_source` / `jam:per` pair RF captures with link-layer KPIs?
2. Should `jam:params` allow arbitrary waveform parameter keys as a free-form `object`, or should we define a stricter sub-schema per `jam:style`?
3. Are there any naming conventions we should align with existing `capture_details` / `signal` / `traceability` extensions before preparing the PR and JSON Schema?
