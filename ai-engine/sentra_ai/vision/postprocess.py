"""YOLOX-Tiny output to person boxes. NumPy only.

The pinned ONNX file returns (1, 3549, 85): raw box offsets, then objectness
and 80 class scores that already have the sigmoid applied. The grid and stride
decoding is not in the graph, so it is done here, once.
"""
import numpy as np

from .image import INPUT_SIZE

STRIDES = (8, 16, 32)
PERSON_CLASS = 0  # first COCO class
OUTPUT_SHAPE = (1, sum((INPUT_SIZE // s) ** 2 for s in STRIDES), 85)


class InvalidOutput(Exception):
    pass


def _grid() -> tuple[np.ndarray, np.ndarray]:
    cells, strides = [], []
    for stride in STRIDES:
        size = INPUT_SIZE // stride
        xs, ys = np.meshgrid(np.arange(size), np.arange(size))
        cells.append(np.stack((xs, ys), axis=2).reshape(-1, 2))
        strides.append(np.full((size * size, 1), stride))
    return (np.concatenate(cells).astype(np.float64),
            np.concatenate(strides).astype(np.float64))


_CELLS, _STRIDES = _grid()


def validate_output(output) -> np.ndarray:
    array = np.asarray(output)
    if array.shape != OUTPUT_SHAPE or not np.issubdtype(array.dtype, np.floating):
        raise InvalidOutput("shape_or_type")
    array = array[0].astype(np.float64)
    if not np.isfinite(array).all():
        raise InvalidOutput("not_finite")
    if array[:, 4:].min() < 0.0 or array[:, 4:].max() > 1.0:
        raise InvalidOutput("score_range")
    return array


def decode_boxes(raw: np.ndarray) -> np.ndarray:
    """(x1, y1, x2, y2) in model-input pixels for all anchors."""
    with np.errstate(over="ignore", invalid="ignore"):
        centre = (raw[:, :2] + _CELLS) * _STRIDES
        size = np.exp(raw[:, 2:4]) * _STRIDES
        boxes = np.concatenate((centre - size / 2, centre + size / 2), axis=1)
    if not np.isfinite(boxes).all():
        raise InvalidOutput("box_not_finite")
    return boxes


def nms(boxes: np.ndarray, scores: np.ndarray, iou_threshold: float) -> list[int]:
    """Greedy NMS with the upstream +1 pixel area convention.

    Equal scores are ordered by coordinates, so the result does not depend on
    the order of the anchors.
    """
    x1, y1, x2, y2 = boxes.T
    areas = (x2 - x1 + 1) * (y2 - y1 + 1)
    order = np.lexsort((y2, x2, y1, x1, -scores))
    kept = []
    while order.size:
        best, rest = order[0], order[1:]
        kept.append(int(best))
        width = np.maximum(0.0, np.minimum(x2[best], x2[rest])
                           - np.maximum(x1[best], x1[rest]) + 1)
        height = np.maximum(0.0, np.minimum(y2[best], y2[rest])
                            - np.maximum(y1[best], y1[rest]) + 1)
        overlap = width * height
        iou = overlap / (areas[best] + areas[rest] - overlap)
        order = rest[iou <= iou_threshold]
    return kept


def person_detections(output, ratio: float, width: int, height: int,
                      confidence: float, iou_threshold: float) -> list[tuple]:
    """[(x1, y1, x2, y2, score)] in image pixels, highest score first.

    An anchor counts only if "person" is its strongest class and objectness
    times the person score reaches `confidence`. The class filter comes before
    NMS, so a box of another class can never suppress a person.
    """
    array = validate_output(output)
    classes = array[:, 5:]
    scores = array[:, 4] * classes[:, PERSON_CLASS]
    keep = (classes.argmax(axis=1) == PERSON_CLASS) & (scores >= confidence)
    boxes = decode_boxes(array)[keep]
    scores = scores[keep]
    # Match the integer resize in letterbox. Only the top-left rectangle
    # contains image pixels. Keep eligible boxes unclipped for NMS.
    content_width, content_height = int(width * ratio), int(height * ratio)
    intersects = (
        (np.minimum(boxes[:, 2], content_width) > np.maximum(boxes[:, 0], 0))
        & (np.minimum(boxes[:, 3], content_height) > np.maximum(boxes[:, 1], 0))
    )
    boxes, scores = boxes[intersects] / ratio, scores[intersects]
    detections = []
    for index in nms(boxes, scores, iou_threshold):
        x1, x2 = np.clip(boxes[index, [0, 2]], 0, width)
        y1, y2 = np.clip(boxes[index, [1, 3]], 0, height)
        if x2 > x1 and y2 > y1:  # drop boxes that lie entirely in the padding
            detections.append((float(x1), float(y1), float(x2), float(y2),
                               float(scores[index])))
    return detections
