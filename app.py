"""Stateless OCR API for Vercel Python Functions, powered by RapidOCR (PP-OCR on ONNX Runtime).

Endpoints
- GET  /api/health            -> liveness check, no auth
- POST /api/ocr               -> OCR one image

POST /api/ocr accepts either:
- JSON   {"url": "https://..."}          (the server downloads the image)
- multipart/form-data with field "file"  (direct upload)

Auth: header `x-api-key` must equal the OCR_API_KEY environment variable.
If OCR_API_KEY is unset, every OCR request is refused (fail closed).
"""

import hmac
import os
import time
from io import BytesIO

import httpx
import numpy as np
from fastapi import FastAPI, File, Header, HTTPException, Request, UploadFile
from PIL import Image, ImageOps

app = FastAPI(title="API-RapidOCR", version="0.1.0")

MAX_BYTES = 12_000_000  # refuse larger payloads
MAX_SIDE = 2000  # downscale longer edge above this; keeps CPU time and memory bounded
FETCH_TIMEOUT = 15.0
BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
    "Referer": "https://www.instagram.com/",
}

_engine = None


def get_engine():
    """Create the OCR engine once per warm instance; model loading is the expensive part."""
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR

        _engine = RapidOCR()
    return _engine


def check_api_key(provided: str | None) -> None:
    expected = os.environ.get("OCR_API_KEY", "")
    if not expected:
        raise HTTPException(status_code=503, detail="OCR_API_KEY is not configured")
    if not provided or not hmac.compare_digest(provided.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="invalid api key")


def load_image(data: bytes) -> np.ndarray:
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="image too large")
    try:
        img = Image.open(BytesIO(data))
        img = ImageOps.exif_transpose(img).convert("RGB")
    except Exception as exc:  # PIL raises several unrelated error types
        raise HTTPException(status_code=400, detail="unreadable image") from exc
    if max(img.size) > MAX_SIDE:
        img.thumbnail((MAX_SIDE, MAX_SIDE), Image.Resampling.LANCZOS)
    # RapidOCR expects OpenCV-style BGR arrays.
    return np.asarray(img)[:, :, ::-1].copy()


async def fetch_image(url: str) -> bytes:
    if not url.startswith(("https://", "http://")):
        raise HTTPException(status_code=400, detail="url must be http(s)")
    async with httpx.AsyncClient(follow_redirects=True, timeout=FETCH_TIMEOUT, headers=BROWSER_HEADERS) as client:
        try:
            async with client.stream("GET", url) as res:
                if res.status_code != 200:
                    raise HTTPException(status_code=502, detail=f"download failed: HTTP {res.status_code}")
                declared = int(res.headers.get("content-length") or 0)
                if declared > MAX_BYTES:
                    raise HTTPException(status_code=413, detail="image too large")
                buf = bytearray()
                async for chunk in res.aiter_bytes():
                    buf.extend(chunk)
                    if len(buf) > MAX_BYTES:
                        raise HTTPException(status_code=413, detail="image too large")
                return bytes(buf)
        except httpx.HTTPError as exc:
            raise HTTPException(status_code=502, detail="download failed") from exc


@app.get("/api/health")
def health():
    return {"ok": True}


@app.post("/api/ocr")
async def ocr(request: Request, file: UploadFile | None = File(default=None), x_api_key: str | None = Header(default=None)):
    check_api_key(x_api_key)

    if file is not None:
        data = await file.read()
    else:
        content_type = request.headers.get("content-type", "")
        if "application/json" not in content_type:
            raise HTTPException(status_code=400, detail="send JSON {url} or multipart file")
        body = await request.json()
        url = str(body.get("url", "")).strip() if isinstance(body, dict) else ""
        if not url:
            raise HTTPException(status_code=400, detail="url is required")
        data = await fetch_image(url)

    image = load_image(data)
    started = time.perf_counter()
    result, _elapse = get_engine()(image)
    elapsed_ms = round((time.perf_counter() - started) * 1000)

    lines = []
    for box, text, score in result or []:
        lines.append({"text": text, "score": round(float(score), 4), "box": [[int(x), int(y)] for x, y in box]})
    return {
        "text": "\n".join(line["text"] for line in lines),
        "lines": lines,
        "elapsedMs": elapsed_ms,
    }
