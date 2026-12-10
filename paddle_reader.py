"""Run in the isolated PaddleOCR environment. Only reads a local scan."""
import json
import sys
from pathlib import Path

from paddleocr import PaddleOCR


def read(image):
    engine = PaddleOCR(
        device="cpu", enable_mkldnn=False,
        text_detection_model_name="PP-OCRv5_mobile_det",
        text_recognition_model_name="en_PP-OCRv5_mobile_rec",
        use_doc_orientation_classify=False, use_doc_unwarping=False,
        use_textline_orientation=False,
    )
    blocks = []
    for page in engine.predict(str(image)):
        for text, score, box in zip(page["rec_texts"], page["rec_scores"], page["rec_boxes"]):
            blocks.append(dict(text=str(text), confidence=round(float(score), 3),
                               box=[int(n) for n in box]))
    return blocks


if __name__ == "__main__":
    image, output = map(Path, sys.argv[1:])
    output.write_text(json.dumps(read(image), ensure_ascii=False), encoding="utf-8")
