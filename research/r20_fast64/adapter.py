"""Same signed inputs and receipt checks, with only the verifier discriminator changed."""

import sys
from importlib.util import module_from_spec, spec_from_file_location

from reader.codec import check

from .build import dependencies, replace, v25


def adapter(work):
    """Generate two local harness modules from immutable, digest-checked sources."""
    dependencies()
    adapters = []
    for module in ("r20_medium", "r20_turn64"):
        source = (v25.ROOT / "research" / module / "replay.py").read_text(
            encoding="utf-8"
        )
        source = replace(source, "[-1] == 25", "[-1] == 26")
        if module == "r20_medium":
            source = replace(source, "            25,", "            26,")
        else:
            source = replace(
                source,
                "from research.r20_medium.replay import Session",
                "from research.r20_medium._v26 import Session",
            )
        path = work / (module + "_v26.py")
        check(not path.exists(), "fresh directory required")
        path.write_bytes(source.encode())
        name = "research." + module + "._v26"
        spec = spec_from_file_location(name, path)
        result = module_from_spec(spec)
        sys.modules[name] = result
        spec.loader.exec_module(result)
        adapters.append(result)
    return tuple(adapters)
