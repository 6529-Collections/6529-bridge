"""Profile a trusted offline witness builder. Keep separate runs and private logs.

Invoke the compiler before profiling. Use an empty destination and pass the
literal {out} in place of the builder's output file or directory argument.
The wrapper uses no shell and copies no command arguments into its report.
"""

import argparse
import json
import os
import platform
import subprocess
import time
from hashlib import sha256
from pathlib import Path
from statistics import median


def usage(path):
    """Logical size of new output files. Excludes logs, scratch and existing inputs."""
    if path.is_symlink():
        raise ValueError("unexpected output link")
    if path.is_file():
        return path.stat().st_size, 1
    if not path.is_dir():
        raise ValueError("builder did not create output")
    size = count = 0
    for child in path.iterdir():
        amount, files = usage(child)
        size += amount
        count += files
    return size, count


def host(psutil):
    cpu = platform.processor()
    if os.name == "nt":
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        ) as key:
            cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    return {
        "cpu": cpu,
        "logical_cpus": psutil.cpu_count(),
        "reported_cores": psutil.cpu_count(logical=False),
        "memory_bytes": psutil.virtual_memory().total,
        "system": platform.system(),
        "psutil": psutil.__version__,
    }


def monitor(psutil, process, interval):
    """Sample live processes only. Short-lived children and between-sample peaks may be missed."""
    root = psutil.Process(process.pid)
    peak = root_peak = readings = 0
    cpu = {}
    while process.poll() is None:
        rss = 0
        try:
            group = [root, *root.children(recursive=True)]
        except psutil.NoSuchProcess:
            break
        for proc in group:
            try:
                with proc.oneshot():
                    mem = proc.memory_info()
                    spent = proc.cpu_times()
                    key = (proc.pid, proc.create_time())
            except psutil.NoSuchProcess:
                continue
            if proc.pid == root.pid:
                root_peak = max(root_peak, getattr(mem, "peak_wset", mem.rss))
            cpu[key] = max(cpu.get(key, 0), spent.system + spent.user)
            rss += mem.rss
        peak = max(peak, rss)
        readings += 1
        time.sleep(interval)
    process.wait()
    return {
        "peak_sampled_tree_rss_bytes": peak,
        "peak_root_rss_bytes": root_peak,
        "samples": readings,
        "processes": len(cpu),
        "sampled_cpu_s": round(sum(cpu.values()), 6),
    }


def run(psutil, command, directory, interval):
    directory.mkdir()
    output = directory / "out"
    args = [str(output) if arg == "{out}" else arg for arg in command]
    with (directory / "stdout.log").open("xb") as stdout, (directory / "stderr.log").open("xb") as stderr:
        started = time.perf_counter_ns()
        with subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr) as child:
            try:
                result = monitor(psutil, child, interval)
            except psutil.NoSuchProcess:
                child.wait()
                raise RuntimeError("profile too short to sample") from None
        wall = time.perf_counter_ns() - started
    if child.returncode:
        raise RuntimeError(f"builder exited with code {child.returncode}")
    if not result["samples"] or not result["peak_sampled_tree_rss_bytes"]:
        raise RuntimeError("no resident-memory samples")
    size, count = usage(output)
    if not size:
        raise RuntimeError("empty output")
    return dict(**result, wall_s=round(wall / 1e9, 6), output_bytes=size, output_files=count)


def profile(directory, command, runs, sample_ms):
    import psutil  # Optional dependency of the profiler only.

    if not 1 <= runs <= 100 or not 1 <= sample_ms <= 1000:
        raise ValueError("invalid repeat count or sample interval")
    if command.count("{out}") != 1 or len(command) < 2 or not Path(command[0]).is_file():
        raise ValueError("expected a file path to a builder and one literal {out}")
    exe = Path(command[0]).resolve(strict=True)
    command = [str(exe), *command[1:]]
    binary = sha256(exe.read_bytes()).hexdigest()
    directory = directory.resolve()
    directory.mkdir()
    data = {"host": host(psutil), "executable_sha256": binary, "sample_ms": sample_ms}
    values = [run(psutil, command, directory / str(i + 1), sample_ms / 1000) for i in range(runs)]
    if sha256(exe.read_bytes()).hexdigest() != binary:
        raise RuntimeError("builder changed")
    metrics = [
        "wall_s",
        "sampled_cpu_s",
        "peak_sampled_tree_rss_bytes",
        "peak_root_rss_bytes",
        "output_bytes",
        "output_files",
    ]
    for metric in metrics:
        readings = [v[metric] for v in values]
        data[metric] = {"median": median(readings), "maximum": max(readings)}
    data["runs"] = values
    (directory / "profile.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--sample-ms", type=int, default=10)
    parser.add_argument("destination", type=Path)
    parser.add_argument("command", nargs=argparse.REMAINDER)
    options = parser.parse_args()
    print(
        json.dumps(profile(options.destination, options.command, options.runs, options.sample_ms), indent=2)
    )
