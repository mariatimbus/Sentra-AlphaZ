"""Local, allowlisted validation for the frozen person-count protocol."""
import json
import ntpath
import re
import stat
from collections import Counter
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

from .counter import PROVENANCES
from .image import MAX_ENCODED_BYTES

VISION_ROOT = Path(__file__).absolute().parents[2] / "data" / "vision"
PROTOCOL = "sentra-vision-b3-v1"
FINAL_QUOTAS = {"empty": 5, "sparse": 8, "moderate": 8, "dense": 4, "challenging_lighting": 5}
CONDITION_TAGS = frozenset({
    "backlight", "silhouette", "night", "stage_lighting", "occlusion", "distant_people",
    "elevated_view", "low_resolution", "motion_blur", "reflections", "depicted_people",
})
LIGHTING_TAGS = {"backlight", "silhouette", "night", "stage_lighting"}
SMOKE_NAMES = ("one_person.jpg", "three_person.jpg", "5_person.jpg")
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_PATH = re.compile(r"(smoke|development|final)/([A-Za-z0-9_-][A-Za-z0-9_.-]{0,120}\.(?:jpg|jpeg|png))",
                   re.IGNORECASE | re.ASCII)


@dataclass(frozen=True)
class Uncertainty:
    minimum: int
    maximum: int
    note: str


@dataclass(frozen=True)
class ImageLabel:
    image_id: str
    path: str
    partition: str
    scene_family_id: str
    provenance: str
    authorization_ref: str
    expected_count: int
    uncertainty: Uncertainty | None
    primary_stratum: str
    condition_tags: tuple[str, ...]
    annotation_status: str


@dataclass(frozen=True)
class ImageRecord:
    label: ImageLabel
    sha256: str


@dataclass(frozen=True)
class Dataset:
    images: tuple[ImageRecord, ...]

    @property
    def final_digest(self) -> str:
        final = sorted((row for row in self.images if row.label.partition == "final"),
                       key=lambda row: row.label.image_id)
        canonical = json.dumps({"protocol": PROTOCOL, "images": [asdict(row) for row in final]},
                               sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        return sha256(canonical.encode("ascii")).hexdigest()

    def ready_for_final(self) -> bool:
        counts = Counter(row.label.primary_stratum for row in self.images
                         if row.label.partition == "final")
        development = sum(row.label.partition == "development" for row in self.images)
        return development == 20 and counts == FINAL_QUOTAS


def _text(value, label) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > 512:
        raise ValueError(f"{label} must be present and at most 512 characters")


def _count(value) -> bool:
    # Integer counts are bounded by the maximum decoded pixel count.
    return type(value) is int and 0 <= value <= 20_000_000


def _path_parts(value: str) -> tuple[str, str]:
    match = _PATH.fullmatch(value) if isinstance(value, str) else None
    if match is None or ntpath.isreserved(match[2]):
        raise ValueError("unsafe vision image path or unsupported file type")
    return match[1], match[2]


def _parse(row) -> ImageLabel:
    if not isinstance(row, dict) or set(row) != set(ImageLabel.__dataclass_fields__):
        raise ValueError("missing or unexpected image manifest fields")
    for field in ("image_id", "scene_family_id"):
        if not isinstance(row[field], str) or not _ID.fullmatch(row[field]):
            raise ValueError(f"invalid opaque {field}")
    folder, filename = _path_parts(row["path"])
    partition = row["partition"]
    if partition not in ("development", "final") or folder not in (partition, "smoke"):
        raise ValueError("image path does not match partition")
    smoke_name = filename.lower() in SMOKE_NAMES
    if (folder == "smoke" and not smoke_name) or (partition == "final" and
                                                 (folder == "smoke" or smoke_name)):
        raise ValueError("reserved smoke images are development only")
    if row["provenance"] not in PROVENANCES:
        raise ValueError("invalid image provenance")
    _text(row["authorization_ref"], "authorization reference")
    count = row["expected_count"]
    if not _count(count):
        raise ValueError("invalid expected count")
    status, uncertain = row["annotation_status"], row["uncertainty"]
    low = high = count
    if status == "uncertain" and isinstance(uncertain, dict) and set(uncertain) == {
        "minimum", "maximum", "note",
    }:
        low, high = uncertain["minimum"], uncertain["maximum"]
        if not (_count(low) and _count(high) and low < high and low <= count <= high):
            raise ValueError("invalid uncertainty range")
        _text(uncertain["note"], "uncertainty note")
        uncertain = Uncertainty(**uncertain)
    elif status != "verified" or uncertain is not None:
        raise ValueError("annotation must be verified with null uncertainty or explicitly uncertain")
    if filename.lower() == "5_person.jpg" and (status != "uncertain" or (count, low, high) != (5, 5, 6)):
        raise ValueError("the five-person smoke image requires the documented 5–6 uncertainty")
    tags = row["condition_tags"]
    if (not isinstance(tags, list) or any(not isinstance(tag, str) or tag not in CONDITION_TAGS
                                         for tag in tags) or len(tags) != len(set(tags))):
        raise ValueError("invalid or duplicate condition tags")
    stratum = row["primary_stratum"]
    if not isinstance(stratum, str) or stratum not in FINAL_QUOTAS:
        raise ValueError("invalid primary stratum")
    if stratum == "challenging_lighting":
        if not LIGHTING_TAGS.intersection(tags):
            raise ValueError("challenging lighting requires a lighting tag")
    else:
        minimum, maximum = {"empty": (0, 0), "sparse": (1, 10), "moderate": (11, 30),
                            "dense": (31, 20_000_000)}[stratum]
        if low < minimum or high > maximum:
            raise ValueError("count or uncertainty range does not fit the primary stratum")
    return ImageLabel(**{**row, "condition_tags": tuple(sorted(tags)), "uncertainty": uncertain})


def _regular_local(path: Path, *, optional: bool) -> bool:
    # Check every component, including Windows junctions, before opening bytes.
    for part in (*reversed(path.parents), path):
        try:
            info = part.lstat()
        except FileNotFoundError:
            if optional:
                return False
            raise ValueError("manifest image missing") from None
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError("linked vision path is forbidden")
        if part == path and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1):
            raise ValueError("vision image must be an unlinked regular file")
    return True


def read_image(relative_path: str, *, optional: bool = False) -> bytes | None:
    folder, name = _path_parts(relative_path)
    path = VISION_ROOT / folder / name
    if not _regular_local(path, optional=optional):
        return None
    with path.open("rb") as handle:
        content = handle.read(MAX_ENCODED_BYTES + 1)
    signature = b"\x89PNG\r\n\x1a\n" if path.suffix.lower() == ".png" else b"\xff\xd8\xff"
    if len(content) > MAX_ENCODED_BYTES or not content.startswith(signature):
        raise ValueError("unexpected vision image type or encoded size")
    return content


def validate_manifest(manifest: dict) -> Dataset:
    """Validate metadata first, then hash only explicitly named local images."""
    if (not isinstance(manifest, dict) or set(manifest) != {"protocol", "images"}
            or manifest["protocol"] != PROTOCOL or not isinstance(manifest["images"], list)
            or len(manifest["images"]) > 50):
        raise ValueError("invalid manifest header or dataset size")
    labels = sorted((_parse(row) for row in manifest["images"]), key=lambda row: row.image_id)
    ids, paths, families = set(), set(), {}
    for label in labels:
        image_id, path = label.image_id.lower(), label.path.lower()
        family = label.scene_family_id.lower()
        if image_id in ids or path in paths:
            raise ValueError("duplicate image identifier or path")
        if families.setdefault(family, label.partition) != label.partition:
            raise ValueError("scene family crosses partitions")
        ids.add(image_id)
        paths.add(path)

    smoke_digests = {}
    if any(label.partition == "final" for label in labels):
        for name in SMOKE_NAMES:
            content = read_image(f"smoke/{name}", optional=True)
            if content is not None:
                smoke_digests[sha256(content).hexdigest()] = name
            else:
                raise ValueError("reserved smoke image missing; cannot verify FINAL exclusion")
    # Also protect the documented uncertain label when the smoke file was copied.
    elif any(label.path.lower().startswith("development/") for label in labels):
        content = read_image("smoke/5_person.jpg", optional=True)
        if content is not None:
            smoke_digests[sha256(content).hexdigest()] = "5_person.jpg"

    records, hashes = [], set()
    for label in labels:
        content = read_image(label.path)
        digest = sha256(content).hexdigest()
        if label.partition == "final" and digest in smoke_digests:
            raise ValueError("FINAL image duplicates reserved smoke bytes")
        if smoke_digests.get(digest) == "5_person.jpg" and (
            label.uncertainty is None or (label.expected_count, label.uncertainty.minimum,
                                          label.uncertainty.maximum) != (5, 5, 6)
        ):
            raise ValueError("copied smoke image requires the documented 5–6 uncertainty")
        if digest in hashes:
            raise ValueError("duplicate image bytes")
        hashes.add(digest)
        records.append(ImageRecord(label, digest))
    return Dataset(tuple(records))
