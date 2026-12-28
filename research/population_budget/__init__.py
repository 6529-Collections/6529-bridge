"""Cost components of the isolated BLS population trials."""

from pathlib import Path

INPUT = Path(__file__).with_name("receipts.json")
SIZES = (1000, 11781, 13796)
FILES = {
    "UnitVote": "scale-test-{}-4.json",
    "PageVote": "cached-{}-1.json",
    "FastVote": "fast-{}-1.json",
}
