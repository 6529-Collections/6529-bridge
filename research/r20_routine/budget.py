"""Bound new offline measurements separately from the historical builds."""

import os
import shutil

from reader.codec import check
from research.r20_large.build import ROOT


def space(work):
    check(shutil.disk_usage(work).free > 16 * 2**30, "scratch free space")
    check(
        sum(f.stat().st_size for f in work.rglob("*") if f.is_file()) < 80 * 2**20,
        "output bound",
    )


def fresh(work, dependencies):
    check(
        not any(work.is_relative_to(dep.resolve()) for dep in (ROOT, *dependencies)),
        "outside input tree",
    )
    work.mkdir()
    space(work)
    tmp = work / "temp"
    tmp.mkdir()
    os.environ.update(TMP=str(tmp), TEMP=str(tmp))
