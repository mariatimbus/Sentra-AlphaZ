"""Count one local image: python -m sentra_ai.vision IMAGE --provenance ... .

Prints the VisionCount as JSON. Nothing is written to disk. Exit code 0 means
a count was produced, 1 that none was.
"""
import argparse
import json
from dataclasses import asdict
from datetime import datetime

from .counter import COUNTED, PROVENANCES, PersonCounter


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="python -m sentra_ai.vision")
    parser.add_argument("image", help="local JPEG or PNG you are authorized to process")
    parser.add_argument("--provenance", required=True, choices=PROVENANCES)
    parser.add_argument("--event-id", required=True, help="UUID of the event")
    parser.add_argument("--zone-id", required=True)
    parser.add_argument("--camera-ref", required=True, help="label, not an address")
    parser.add_argument("--captured-at", required=True,
                        help="ISO 8601 with offset, e.g. 2026-07-01T18:00:00+03:00")
    parser.add_argument("--boxes", action="store_true",
                        help="also print detection boxes")
    args = parser.parse_args(argv)
    try:
        result = PersonCounter().count(
            args.image, event_id=args.event_id, zone_id=args.zone_id,
            camera_ref=args.camera_ref,
            captured_at=datetime.fromisoformat(args.captured_at),
            provenance=args.provenance, include_boxes=args.boxes)
    except ValueError as error:
        parser.error(str(error))
    print(json.dumps(asdict(result), indent=2, default=datetime.isoformat))
    return 0 if result.status in COUNTED else 1


if __name__ == "__main__":
    raise SystemExit(main())
