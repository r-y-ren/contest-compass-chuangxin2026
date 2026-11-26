# UAV Link Electromagnetic Interference Testbed

An automated RF electromagnetic interference (EMI) testing, offline SigMF replay, and link-resilience evaluation platform built around USRP B210 SDR hardware, simulated/replay backends, self-built NRF24/ESP32 serial DUT links, and a local web console.

## What It Does and Does NOT Do

### What it does
- **Controlled waveform synthesis & stepped testing**: Generates six interference waveforms (`tone`, `sweep`, `chirp`, `pulse`, `partial_band`, `bandlimited_noise`) over `sim` (loopback simulation) or `b210` (USRP B210 via UHD), and executes GB 42590-style stepped ladders, distance-loss profiles, custom power ladders, and simulated EMC workflows (`conduction`, `radiation`, `sweep`).
- **Deterministic offline SigMF replay**: Replays recorded `.sigmf-meta` / `.sigmf-data` (`cf32_le`) IQ timelines via the `replay` backend (`open_replay_backend`) without requiring SDR hardware.
- **Compliance guard enforcement**: Validates every scenario before execution against a hard power ceiling, ISM band whitelist, and mandatory safety declarations (`shielded_box: true`, `dut_scope: self_built`).
- **Traceability-verified reporting & style classification**: Records `kpi.csv`, `events.jsonl`, `result.json`, and `report.md` with post-run numeric traceability verification (`verify_report_traceability`), plus spectral-template interference classification (`predict_style` / `spectral_template_match`) and temperature-scaled confidence calibration (`calibrate_confidence`).
- **Local web console & DUT firmware**: Includes a 7-page FastAPI/Vue web console (`serve_console`) and PlatformIO firmware (`fn_work/firmware/nrf24_link`, `fn_work/firmware/esp32_wifi`) for controlled serial telemetry.

### What it does NOT do
- **Not an over-the-air jammer**: Refuses non-whitelisted frequency bands, unwaived over-power requests, or missing shielded-box/self-built DUT declarations.
- **Does NOT include raw lab run archives**: Raw lab captures (`fn_work/runs/`) and internal engineering logs (`fn_docs/`) are excluded from release exports; paired RF datasets are released separately under CC-BY-4.0 (`LICENSE-DATA`).
- **Does NOT perform absolute EIRP/ERP calibration or support commercial RC protocols**: Hardware power steps are nominal relative TX-gain steps unless site-specific calibration tables are measured; DUT links target self-built NRF24/ESP32 testbeds rather than proprietary commercial UAV RC protocols.
- **Does NOT provide an English UI**: All web console pages, CLI prompts, report templates, and error messages are in Chinese and intentionally kept untranslated.

## Quick Start (3-Step Offline Replay)

Run the following three steps from `fn_work/` in a clean environment (no SDR hardware or external `runs/` directory required):

### 1. Install dependencies
```bash
cd fn_work
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
```
*(Optional: add `--system-site-packages` when creating `.venv` if you need system-installed UHD / GNU Radio bindings for live USRP B210 hardware.)*

### 2. Inspect the bundled sample SigMF recording and replay scenario
```bash
ls tests/fixtures/sample_replay/sample_tone.sigmf-meta tests/fixtures/sample_replay/sample_tone.sigmf-data tests/fixtures/sample_replay/sample_replay.yaml
```

### 3. Run offline replay with `run_demo`
```bash
.venv/bin/python -m src.run_demo tests/fixtures/sample_replay/sample_replay.yaml --backend replay --no-ledger
```
This exits with `0` and writes `kpi.csv`, `events.jsonl`, `result.json`, and `report.md` under a new directory in `fn_work/runs/`.

To run the offline unit/regression test suite without Chromium browser E2E or slow hardware-recording benchmarks:
```bash
.venv/bin/pytest -m "not slow and not e2e" -q
```
*(To include browser E2E tests, install Playwright Chromium first via `.venv/bin/playwright install chromium`; to include slow held-out regression locks, drop `not slow`.)*

## Scenario Example

Scenarios are YAML files validated by `load_scenario` (`validate_scenario_schema` + `guard_compliance`). Example replay scenario (`fn_work/tests/fixtures/sample_replay/sample_replay.yaml`):

```yaml
style: tone
fs: 1000000
freq_hz: 2450000000
power_dbm: -15
duration_s: 0.005
scenario_type: custom
judge_min_samples: 2
judge_per_threshold: 0.999
dwell_s: 0.0
record: false
backend: replay
sigmf_path: tests/fixtures/sample_replay/sample_tone.sigmf-meta
speed: 1.0
bands:
  - [2400, 2483.5]
shielded_box: true
dut_scope: self_built
```

## Known Limitations

1. **Nominal, uncalibrated attenuation and power steps**: Step levels in `sim`/`replay` and default hardware TX gains (`30`–`60` dB relative steps on B210) are nominal values, not absolute calibrated dBm/EIRP outputs. Absolute link loss and antenna correction tables remain unmeasured placeholders unless populated in `fn_work/calibrations/`.
2. **Non-mainstream RC DUT links**: Serial telemetry drivers (`drive_nrf24_link`, `drive_esp32_link`) target self-built nRF24L01 and ESP32 Wi-Fi test firmware (`fn_work/firmware/`) rather than commercial/mainstream UAV control links.
3. **Chinese UI and error messages**: The web console (`serve_console`), CLI diagnostics, generated reports (`report.md`), and exception messages are written in Chinese and are not localized to English.
4. **Cross-configuration classification generalization**: Frozen spectral-template models (`fn_work/artifacts/models/`) are lightweight baseline classifiers trained on constrained lab configurations; see dataset/model evaluation notes before generalizing across unseen waveforms or SNRs.

## Licensing

- **Code & Firmware**: Licensed under the Apache License, Version 2.0 ([LICENSE](LICENSE)).
- **Data, Recordings, Scenarios & Documentation Artifacts**: Licensed under Creative Commons Attribution 4.0 International ([LICENSE-DATA](LICENSE-DATA)).
