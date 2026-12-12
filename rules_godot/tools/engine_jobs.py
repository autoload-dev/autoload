"""Bound engine parallelism by the CPUs visible to the executing process."""

import os
import sys
from pathlib import Path


def _quota(directory):
    try:
        quota, period = (directory / "cpu.max").read_text().split()
        if quota != "max":
            return max(1, int(quota) // int(period))
    except (OSError, ValueError, ZeroDivisionError):
        pass
    return None


def cgroup_limit(root, group):
    """Include the limits inherited from parent cgroups in a unified hierarchy."""
    directory = root
    limits = [_quota(root)]
    for part in Path(group).parts:
        if part in ("/", ".."):
            continue
        directory /= part
        limits.append(_quota(directory))
    return min((limit for limit in limits if limit is not None), default=None)


def _linux_quota():
    try:
        groups = Path("/proc/self/cgroup").read_text().splitlines()
    except OSError:
        return None
    for group in groups:
        if group.startswith("0::"):
            return cgroup_limit(Path("/sys/fs/cgroup"), group[3:])
    return None


def capacity():
    cpus = os.cpu_count() or 1
    if hasattr(os, "sched_getaffinity"):
        cpus = min(cpus, len(os.sched_getaffinity(0)))
    if sys.platform == "linux":
        cpus = min(cpus, _linux_quota() or cpus)
    return max(1, cpus)


def worker_count(request):
    jobs = request.get("jobs", 1)
    if type(jobs) is not int or jobs < 1:
        raise ValueError("engine-build jobs must be a positive integer")
    return min(jobs, capacity())
