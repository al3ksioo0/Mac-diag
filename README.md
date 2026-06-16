# mac-diag 🖥️

**macOS Hardware Diagnostics Tool** — a terminal-based benchmark and health checker for your Mac (or Hackintosh).

Runs CPU, RAM, Disk, Battery, Thermal and Network tests in one go and prints a clean, color-coded report right in your terminal.

![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)
![macOS](https://img.shields.io/badge/platform-macOS-lightgrey)
![License: MIT](https://img.shields.io/badge/license-MIT-green)

---

## Features

- **CPU** — single-core and multi-core throughput benchmark with scoring
- **RAM** — capacity, usage, swap stats and read-bandwidth measurement
- **Disk** — sequential write/read speed test (256 MB), free space, SSD detection
- **Battery** — charge level, health condition, cycle count and estimated time remaining
- **Thermals** — CPU temperature (requires `osx-cpu-temp`) and thermal pressure level
- **Network** — active interfaces and cumulative I/O stats
- **Overall score** — weighted summary with EXCELLENT / GOOD / FAIR / POOR ratings
- Optional `--save` flag exports the full report to `~/mac_diag_report.json`

---

## Requirements

- macOS 12 Monterey or later (tested on Ventura and Sonoma)
- Python 3.10+
- pip packages:

```bash
pip3 install psutil rich py-cpuinfo
```

Optional (for CPU temperature):

```bash
brew install osx-cpu-temp
```

---

## Installation

```bash
git clone https://github.com/YOUR_USERNAME/mac-diag.git
cd mac-diag
pip3 install psutil rich py-cpuinfo
```

---

## Usage

```bash
# Run diagnostics
python3 mac_diag.py

# Run and save JSON report to ~/mac_diag_report.json
python3 mac_diag.py --save
```

---

## Score scale

| Rating    | Score  |
|-----------|--------|
| EXCELLENT | 80–100 |
| GOOD      | 60–79  |
| FAIR      | 40–59  |
| POOR      | 0–39   |

---

## Hackintosh notes

mac-diag works great on Hackintosh builds running macOS via OpenCore or Clover. Battery and thermal readings may be unavailable depending on your ACPI patches and kext configuration — this is expected.

---

## License

MIT — do whatever you want with it.
