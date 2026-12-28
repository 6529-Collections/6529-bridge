"""Run a local, fixed-projection comparison. No provider endpoint or external funds."""

import argparse
from pathlib import Path

from .build import build
from .replay import replay

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("reference", type=Path, help="prior checkout with reweight_prefix")
parser.add_argument("previous_build", type=Path, help="previous reweight_prefix artifact directory")
parser.add_argument("archive", type=Path, help="approved frozen native predecessor archive")
parser.add_argument("companion", type=Path, help="matching height-279 openings")
parser.add_argument("count", type=int, choices=(1000, 2000, 4096))
parser.add_argument("work", type=Path, help="new external output directory")
args = parser.parse_args()
work = args.work.resolve()
if any(work.is_relative_to(p.resolve()) for p in
       (args.archive, args.reference, args.companion.parent, args.previous_build)):
    parser.error("choose a new external work directory outside the inputs")
replay(args.reference, args.previous_build, args.archive, args.companion, args.count,
       build(work), work / "comparison")
