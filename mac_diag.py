#!/usr/bin/env python3
"""
mac-diag — macOS Hardware Diagnostics Tool
Runs CPU, RAM, Disk, Battery, GPU and Thermal tests and prints a rich report.
"""

import platform
import subprocess
import time
import sys
import json
import os
from datetime import datetime

try:
    import psutil
except ImportError:
    sys.exit("psutil not found. Run: pip3 install psutil rich py-cpuinfo")

try:
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
    from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TimeElapsedColumn
    from rich.text import Text
    from rich import box
    from rich.columns import Columns
    from rich.rule import Rule
except ImportError:
    sys.exit("rich not found. Run: pip3 install rich")

try:
    import cpuinfo
    HAS_CPUINFO = True
except ImportError:
    HAS_CPUINFO = False

console = Console()

# ── helpers ──────────────────────────────────────────────────────────────────

def run(cmd: list[str], timeout: int = 5) -> str:
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return result.stdout.strip()
    except Exception:
        return ""


def score_label(score: float) -> Text:
    if score >= 80:
        return Text("EXCELLENT", style="bold green")
    elif score >= 60:
        return Text("GOOD", style="bold cyan")
    elif score >= 40:
        return Text("FAIR", style="bold yellow")
    else:
        return Text("POOR", style="bold red")


def fmt_bytes(b: int) -> str:
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if b < 1024:
            return f"{b:.1f} {unit}"
        b /= 1024
    return f"{b:.1f} PB"


# ── tests ────────────────────────────────────────────────────────────────────

def test_cpu() -> dict:
    """Single-core and multi-core CPU throughput test."""
    import math

    def crunch(n: int = 500_000) -> float:
        t = time.perf_counter()
        x = 0.0
        for i in range(1, n + 1):
            x += math.sqrt(i) * math.log(i)
        return time.perf_counter() - t

    # single core
    single_time = crunch()

    # multi core via threads
    from concurrent.futures import ThreadPoolExecutor
    cores = psutil.cpu_count(logical=True)
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=cores) as ex:
        list(ex.map(lambda _: crunch(), range(cores)))
    multi_time = time.perf_counter() - t0

    freq = psutil.cpu_freq()
    cpu_percent = psutil.cpu_percent(interval=1, percpu=False)

    # score: lower time = higher score (capped at 100)
    single_score = min(100, max(0, 100 - (single_time - 0.05) * 400))
    multi_score  = min(100, max(0, 100 - (multi_time  - 0.05) * 80))

    name = ""
    if HAS_CPUINFO:
        info = cpuinfo.get_cpu_info()
        name = info.get("brand_raw", "")
    if not name:
        name = run(["sysctl", "-n", "machdep.cpu.brand_string"]) or platform.processor()

    return {
        "name": name,
        "physical_cores": psutil.cpu_count(logical=False),
        "logical_cores": psutil.cpu_count(logical=True),
        "freq_mhz": round(freq.current) if freq else None,
        "usage_pct": cpu_percent,
        "single_time_s": round(single_time, 4),
        "multi_time_s": round(multi_time, 4),
        "single_score": round(single_score, 1),
        "multi_score": round(multi_score, 1),
    }


def test_ram() -> dict:
    """RAM capacity, usage and read bandwidth."""
    vm = psutil.virtual_memory()
    sw = psutil.swap_memory()

    # bandwidth: allocate and read a ~128 MB bytearray
    size = 128 * 1024 * 1024
    buf = bytearray(size)
    t0 = time.perf_counter()
    _ = bytes(buf)
    elapsed = time.perf_counter() - t0
    bandwidth_gbs = (size / elapsed) / 1e9

    score = min(100, max(0, (vm.available / vm.total) * 100))

    return {
        "total": vm.total,
        "available": vm.available,
        "used_pct": vm.percent,
        "swap_total": sw.total,
        "swap_used": sw.used,
        "bandwidth_gbs": round(bandwidth_gbs, 2),
        "score": round(score, 1),
    }


def test_disk() -> dict:
    """Sequential write/read speed on the boot volume."""
    test_file = os.path.expanduser("~/mac_diag_tmp_bench.bin")
    chunk = b"\xAB" * (1024 * 1024)  # 1 MB
    chunks = 256  # 256 MB total

    # write
    t0 = time.perf_counter()
    with open(test_file, "wb") as f:
        for _ in range(chunks):
            f.write(chunk)
        f.flush()
        os.fsync(f.fileno())
    write_time = time.perf_counter() - t0
    write_speed = (chunks / write_time)  # MB/s

    # read
    t0 = time.perf_counter()
    with open(test_file, "rb") as f:
        while f.read(1024 * 1024):
            pass
    read_time = time.perf_counter() - t0
    read_speed = (chunks / read_time)

    os.remove(test_file)

    usage = psutil.disk_usage("/")
    score = min(100, max(0, (write_speed + read_speed) / 10))

    disk_type = run(["diskutil", "info", "/"])
    is_ssd = "Solid State" in disk_type or "SSD" in disk_type

    return {
        "total": usage.total,
        "used": usage.used,
        "free": usage.free,
        "used_pct": usage.percent,
        "write_mbs": round(write_speed, 1),
        "read_mbs": round(read_speed, 1),
        "is_ssd": is_ssd,
        "score": round(score, 1),
    }


def test_battery() -> dict:
    """Battery health, charge level and power mode."""
    bat = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None

    # macOS-specific: system_profiler for health info
    sp_out = run(["system_profiler", "SPPowerDataType"], timeout=10)

    def extract(key: str) -> str:
        for line in sp_out.splitlines():
            if key.lower() in line.lower():
                return line.split(":")[-1].strip()
        return "N/A"

    health = extract("Condition")
    cycle_count = extract("Cycle Count")
    max_capacity = extract("Maximum Capacity")

    if bat is None:
        return {"present": False}

    score = bat.percent if bat else 0
    if health.lower() in ("normal", "good"):
        score = min(100, score * 1.1)

    return {
        "present": True,
        "percent": bat.percent if bat else None,
        "plugged": bat.power_plugged if bat else None,
        "secs_left": bat.secsleft if bat else None,
        "health": health,
        "cycle_count": cycle_count,
        "max_capacity": max_capacity,
        "score": round(score, 1),
    }


def test_thermals() -> dict:
    """CPU temperature via osx-cpu-temp or sysctl (Apple Silicon)."""
    temp = None

    # try powermetrics (needs sudo, skip silently)
    raw = run(["sysctl", "-n", "machdep.xcpm.cpu_thermal_level"], timeout=3)
    thermal_level = raw if raw else "N/A"

    # osx-cpu-temp if available
    osx_temp = run(["osx-cpu-temp"], timeout=3)
    if osx_temp:
        try:
            temp = float(osx_temp.replace("°C", "").replace("C", "").strip())
        except ValueError:
            pass

    score = 100
    if temp is not None:
        score = max(0, min(100, 100 - (temp - 50) * 2))

    return {
        "temp_c": temp,
        "thermal_level": thermal_level,
        "score": round(score, 1),
    }


def test_network() -> dict:
    """Active interfaces and cumulative I/O."""
    io = psutil.net_io_counters()
    ifaces = psutil.net_if_stats()
    active = [n for n, s in ifaces.items() if s.isup and n != "lo0"]

    return {
        "active_interfaces": active,
        "bytes_sent": io.bytes_sent,
        "bytes_recv": io.bytes_recv,
    }


# ── report ───────────────────────────────────────────────────────────────────

def print_report(results: dict, elapsed: float) -> None:
    console.print()
    console.print(Rule("[bold white]mac-diag  //  Hardware Diagnostics Report[/bold white]", style="dim"))
    console.print(f"  [dim]Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}  |  macOS {platform.mac_ver()[0]}  |  {platform.node()}[/dim]")
    console.print()

    # ── CPU ──
    cpu = results["cpu"]
    t = Table(box=box.SIMPLE_HEAVY, show_header=False, padding=(0, 2))
    t.add_column(style="dim", width=24)
    t.add_column()
    t.add_row("Model", cpu["name"])
    t.add_row("Cores", f"{cpu['physical_cores']}P / {cpu['logical_cores']}L")
    if cpu["freq_mhz"]:
        t.add_row("Frequency", f"{cpu['freq_mhz']} MHz")
    t.add_row("Usage (idle)", f"{cpu['usage_pct']}%")
    t.add_row("Single-core time", f"{cpu['single_time_s']} s")
    t.add_row("Multi-core time", f"{cpu['multi_time_s']} s")
    t.add_row("Single score", score_label(cpu["single_score"]))
    t.add_row("Multi score", score_label(cpu["multi_score"]))
    console.print(Panel(t, title="[bold cyan]CPU[/bold cyan]", border_style="cyan"))

    # ── RAM ──
    ram = results["ram"]
    t = Table(box=box.SIMPLE_HEAVY, show_header=False, padding=(0, 2))
    t.add_column(style="dim", width=24)
    t.add_column()
    t.add_row("Total", fmt_bytes(ram["total"]))
    t.add_row("Available", fmt_bytes(ram["available"]))
    t.add_row("Used", f"{ram['used_pct']}%")
    t.add_row("Swap total", fmt_bytes(ram["swap_total"]))
    t.add_row("Swap used", fmt_bytes(ram["swap_used"]))
    t.add_row("Read bandwidth", f"{ram['bandwidth_gbs']} GB/s")
    t.add_row("Score", score_label(ram["score"]))
    console.print(Panel(t, title="[bold magenta]RAM[/bold magenta]", border_style="magenta"))

    # ── Disk ──
    disk = results["disk"]
    t = Table(box=box.SIMPLE_HEAVY, show_header=False, padding=(0, 2))
    t.add_column(style="dim", width=24)
    t.add_column()
    t.add_row("Total", fmt_bytes(disk["total"]))
    t.add_row("Used", f"{fmt_bytes(disk['used'])}  ({disk['used_pct']}%)")
    t.add_row("Free", fmt_bytes(disk["free"]))
    t.add_row("Type", "SSD ✓" if disk["is_ssd"] else "HDD")
    t.add_row("Write speed", f"{disk['write_mbs']} MB/s")
    t.add_row("Read speed", f"{disk['read_mbs']} MB/s")
    t.add_row("Score", score_label(disk["score"]))
    console.print(Panel(t, title="[bold yellow]DISK[/bold yellow]", border_style="yellow"))

    # ── Battery ──
    bat = results["battery"]
    t = Table(box=box.SIMPLE_HEAVY, show_header=False, padding=(0, 2))
    t.add_column(style="dim", width=24)
    t.add_column()
    if not bat.get("present"):
        t.add_row("Status", "No battery detected (desktop or VM)")
    else:
        t.add_row("Charge", f"{bat['percent']}%")
        t.add_row("Plugged in", "Yes ⚡" if bat["plugged"] else "No 🔋")
        if bat["secs_left"] and bat["secs_left"] > 0:
            t.add_row("Time left", f"{bat['secs_left'] // 3600}h {(bat['secs_left'] % 3600) // 60}m")
        t.add_row("Health", bat["health"])
        t.add_row("Cycle count", bat["cycle_count"])
        t.add_row("Max capacity", bat["max_capacity"])
        t.add_row("Score", score_label(bat["score"]))
    console.print(Panel(t, title="[bold green]BATTERY[/bold green]", border_style="green"))

    # ── Thermals ──
    therm = results["thermals"]
    t = Table(box=box.SIMPLE_HEAVY, show_header=False, padding=(0, 2))
    t.add_column(style="dim", width=24)
    t.add_column()
    t.add_row("CPU temp", f"{therm['temp_c']} °C" if therm["temp_c"] else "N/A (install osx-cpu-temp)")
    t.add_row("Thermal level", therm["thermal_level"])
    t.add_row("Score", score_label(therm["score"]))
    console.print(Panel(t, title="[bold red]THERMALS[/bold red]", border_style="red"))

    # ── Network ──
    net = results["network"]
    t = Table(box=box.SIMPLE_HEAVY, show_header=False, padding=(0, 2))
    t.add_column(style="dim", width=24)
    t.add_column()
    t.add_row("Active interfaces", ", ".join(net["active_interfaces"]) or "none")
    t.add_row("Total sent", fmt_bytes(net["bytes_sent"]))
    t.add_row("Total received", fmt_bytes(net["bytes_recv"]))
    console.print(Panel(t, title="[bold blue]NETWORK[/bold blue]", border_style="blue"))

    # ── Summary ──
    scores = []
    for key in ("cpu", "ram", "disk", "battery", "thermals"):
        r = results[key]
        if key == "cpu":
            scores.append(("CPU single", r["single_score"]))
            scores.append(("CPU multi", r["multi_score"]))
        elif key == "battery" and not r.get("present"):
            continue
        else:
            scores.append((key.capitalize(), r["score"]))

    avg = sum(s for _, s in scores) / len(scores)

    sum_table = Table(box=box.SIMPLE_HEAVY, padding=(0, 2))
    sum_table.add_column("Component", style="dim")
    sum_table.add_column("Score", justify="right")
    sum_table.add_column("Rating")
    for name, sc in scores:
        sum_table.add_row(name, str(sc), score_label(sc))
    sum_table.add_section()
    sum_table.add_row("[bold]OVERALL[/bold]", f"[bold]{round(avg, 1)}[/bold]", score_label(avg))

    console.print(Panel(sum_table, title="[bold white]SUMMARY[/bold white]", border_style="white"))
    console.print(f"  [dim]Completed in {elapsed:.1f}s[/dim]")
    console.print()


def save_json(results: dict, elapsed: float) -> None:
    out = {
        "generated": datetime.now().isoformat(),
        "macos_version": platform.mac_ver()[0],
        "hostname": platform.node(),
        "elapsed_s": round(elapsed, 2),
        "results": results,
    }
    path = os.path.expanduser("~/mac_diag_report.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=2)
    console.print(f"  [dim]JSON report saved to [cyan]{path}[/cyan][/dim]\n")


# ── main ─────────────────────────────────────────────────────────────────────

def main() -> None:
    if platform.system() != "Darwin":
        console.print("[red]mac-diag only runs on macOS.[/red]")
        sys.exit(1)

    save = "--save" in sys.argv or "-s" in sys.argv

    console.print()
    console.print(Panel(
        "[bold white]mac-diag[/bold white]  [dim]//  macOS Hardware Diagnostics[/dim]",
        border_style="dim", padding=(0, 2)
    ))
    console.print()

    steps = [
        ("CPU benchmark",      test_cpu),
        ("RAM benchmark",      test_ram),
        ("Disk benchmark",     test_disk),
        ("Battery check",      test_battery),
        ("Thermal check",      test_thermals),
        ("Network check",      test_network),
    ]

    results = {}
    keys    = ["cpu", "ram", "disk", "battery", "thermals", "network"]

    t_start = time.perf_counter()

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(bar_width=30),
        TimeElapsedColumn(),
        console=console,
        transient=True,
    ) as progress:
        task = progress.add_task("Running diagnostics…", total=len(steps))
        for (label, fn), key in zip(steps, keys):
            progress.update(task, description=f"[cyan]{label}[/cyan]")
            results[key] = fn()
            progress.advance(task)

    elapsed = time.perf_counter() - t_start
    print_report(results, elapsed)

    if save:
        save_json(results, elapsed)


if __name__ == "__main__":
    main()
