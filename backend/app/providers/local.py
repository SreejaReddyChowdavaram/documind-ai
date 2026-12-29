"""Models that run inside the backend process: OCR and reranking."""

import io
import os
import threading

import numpy as np
from PIL import Image

from app.core.config import get_settings


class RapidOCR:
    name = "rapidocr"

    def __init__(self) -> None:
        from rapidocr_onnxruntime import RapidOCR as Engine

        self._engine = Engine()
        self._lock = threading.Lock()

    def read(self, image: bytes) -> str:
        with Image.open(io.BytesIO(image)) as opened:
            pixels = np.asarray(opened.convert("RGB"))[:, :, ::-1]
        with self._lock:
            result, _ = self._engine(pixels)
        return _to_lines(result or [])


def _to_lines(result: list) -> str:
    """OCR returns separate boxes. Join those on the same visual line and break where lines are far apart."""
    boxes = sorted(
        (
            {
                "top": min(p[1] for p in box),
                "bottom": max(p[1] for p in box),
                "left": min(p[0] for p in box),
                "text": text,
            }
            for box, text, _ in result
        ),
        key=lambda b: b["top"],
    )
    lines: list[list[dict]] = []
    for box in boxes:
        middle = (box["top"] + box["bottom"]) / 2
        if lines and middle < max(b["bottom"] for b in lines[-1]):
            lines[-1].append(box)
        else:
            lines.append([box])
    output = ""
    previous_bottom = None
    for line in lines:
        line.sort(key=lambda b: b["left"])
        top, bottom = min(b["top"] for b in line), max(b["bottom"] for b in line)
        if previous_bottom is not None:
            output += "\n\n" if top - previous_bottom > (bottom - top) * 0.9 else "\n"
        output += " ".join(b["text"] for b in line)
        previous_bottom = bottom
    return output


class CrossEncoderReranker:
    name = "cross-encoder"

    def __init__(self) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        settings = get_settings()
        self._model = TextCrossEncoder(
            settings.rerank_model,
            cache_dir=settings.model_cache_dir,
            # One thread per core is slower on processors that mix fast and slow cores: measured at
            # 2.7 times the time of four threads on a 13th generation Core i7.
            threads=min(4, os.cpu_count() or 1),
        )

    def score(self, query: str, passages: list[str]) -> list[float]:
        return [float(s) for s in self._model.rerank(query, passages)]
