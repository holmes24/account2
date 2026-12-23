"""Run in the isolated PaddleOCR environment. Finds the ruled table on a photographed sheet and reads it cell by cell.

Writes the cells with their text, confidence and place on the photo. It decides nothing about money: paper_sheet.py does.
"""
import json
import os
import sys

os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")  # The reader works without the internet.
from pathlib import Path

import cv2
import numpy as np


def rules(gray):
    """Masks of the long horizontal and vertical lines."""
    ink = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, 31, 12)
    h, w = gray.shape
    def lines(size, grow):
        found = cv2.morphologyEx(ink, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, size))
        return cv2.dilate(found, cv2.getStructuringElement(cv2.MORPH_RECT, grow))
    return ink, lines((max(18, w // 60), 1), (13, 3)), lines((1, max(18, h // 50)), (3, 13))


def corners(mask):
    """The four corners of the biggest ruled table."""
    joined = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    shapes, _ = cv2.findContours(joined, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = max(shapes, key=lambda c: cv2.boundingRect(c)[2] * cv2.boundingRect(c)[3], default=None)
    if best is None or cv2.contourArea(cv2.convexHull(best)) < mask.size * .08:
        return None
    p = cv2.convexHull(best).reshape(-1, 2).astype(np.float32)
    s, d = p.sum(1), p[:, 0] - p[:, 1]
    return np.array([p[s.argmin()], p[d.argmax()], p[s.argmax()], p[d.argmin()]], np.float32)


def tracks(mask, along, minimum):
    """Positions of rules after the page is straightened: strips are summed so a slightly bent line still counts."""
    if along == "rows":
        mask = mask.T
    # mask: axis 0 runs along the rule, axis 1 across it.
    cover = (cv2.dilate(mask, np.ones((1, 7), np.uint8)) > 0).mean(0)
    out, start = [], None
    for i, v in enumerate(np.append(cover, 0)):
        if v >= minimum and start is None:
            start = i
        elif v < minimum and start is not None:
            part = cover[start:i]
            out.append(start + int(np.average(np.arange(len(part)), weights=part)))
            start = None
    return out


def straighten(image, quad):
    a, b, c, d = quad
    w = int(max(np.linalg.norm(b - a), np.linalg.norm(c - d)))
    h = int(max(np.linalg.norm(d - a), np.linalg.norm(c - b)))
    scale = max(1.0, 2000 / w)
    w, h, pad = int(w * scale), int(h * scale), 12
    to = np.array([[pad, pad], [w + pad, pad], [w + pad, h + pad], [pad, h + pad]], np.float32)
    m = cv2.getPerspectiveTransform(quad, to)
    return cv2.warpPerspective(image, m, (w + 2 * pad, h + 2 * pad), borderValue=(255, 255, 255)), m


def reader():
    from paddleocr import PaddleOCR
    return PaddleOCR(device="cpu", enable_mkldnn=False,
                     text_detection_model_name="PP-OCRv5_mobile_det", text_recognition_model_name="en_PP-OCRv5_mobile_rec",
                     text_det_limit_side_len=2400, text_det_limit_type="max",
                     use_doc_orientation_classify=False, use_doc_unwarping=False, use_textline_orientation=False)


def words(engine, image):
    page = next(iter(engine.predict(image)))
    return [dict(text=str(t), confidence=round(float(s), 3), box=[int(n) for n in b])
            for t, s, b in zip(page["rec_texts"], page["rec_scores"], page["rec_boxes"])]


def split(image, found, cols):
    """A line written across several columns is read as one piece. Read it again column by column to find its amounts."""
    from paddleocr import TextRecognition
    jobs = []
    for word in found:
        x1, y1, x2, y2 = word["box"]
        inside = [c for c in cols[2:-1] if x1 + 14 < c < x2 - 14]
        if not inside or not any(ch.isdigit() for ch in word["text"]):
            continue
        # Text before the first type column is a description, not an amount.
        edges = ([x1] if x1 >= cols[2] - 14 else []) + inside + [x2]
        for a, b in zip(edges, edges[1:]):
            # The drawn line itself looks like a 1, so leave it out.
            a, b = a + (5 if a in inside else 0), b - (5 if b in inside else 0)
            if b - a >= 24:
                jobs.append((word, [int(a), y1, int(b), y2]))
    jobs = jobs[:140]
    if jobs:
        engine = TextRecognition(model_name="en_PP-OCRv5_mobile_rec", device="cpu", enable_mkldnn=False)
        crops = [image[max(0, b[1]):b[3], max(0, b[0]):b[2]].copy() for _, b in jobs]
        for (word, box), got in zip(jobs, engine.predict(crops, batch_size=8)):
            word.setdefault("pieces", []).append(dict(text=str(got["rec_text"]), confidence=round(float(got["rec_score"]), 3), box=box))


PRINTED = ("petrol", "xerox", "courier", "descri", "travel", "statio", "parking", "bottle", "mobile", "medic", "hotel", "expense")


def upright(engine, image):
    """Quarter turns to make the page upright, found from its printed words on a small copy."""
    scale = min(1.0, 1300 / max(image.shape[:2]))
    small = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    best = (0, 0)
    for turns in (0, 1, 3, 2):
        text = " ".join(w["text"].lower() for w in words(engine, np.rot90(small, turns).copy()))
        hits = sum(p in text for p in PRINTED)
        best = max(best, (hits, -turns))
        if hits >= 3:
            return turns
    return -best[1]


def grid(image):
    quad = corners(np.maximum(*rules(cv2.cvtColor(image, cv2.COLOR_BGR2GRAY))[1:]))
    if quad is None:
        return image, [], []
    flat, _ = straighten(image, quad)
    _, across, down = rules(cv2.cvtColor(flat, cv2.COLOR_BGR2GRAY))
    return flat, tracks(across, "rows", .45), tracks(down, "cols", .45)


def read(path):
    image = cv2.imdecode(np.fromfile(str(path), np.uint8), cv2.IMREAD_COLOR)
    engine = reader()
    flat, rows, cols = grid(image)
    found = words(engine, flat)
    if sum(any(p in w["text"].lower() for w in found) for p in PRINTED) < 3:
        turns = upright(engine, image)
        if turns:
            flat, rows, cols = grid(np.rot90(image, turns).copy())
            found = words(engine, flat)
    if len(cols) > 3:
        split(flat, found, cols)
    return flat, dict(width=flat.shape[1], height=flat.shape[0], rows=rows, cols=cols, words=found)


if __name__ == "__main__":
    source, output, picture = map(Path, sys.argv[1:])
    flat, result = read(source)
    cv2.imencode(".jpg", flat, [cv2.IMWRITE_JPEG_QUALITY, 82])[1].tofile(str(picture))
    output.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
