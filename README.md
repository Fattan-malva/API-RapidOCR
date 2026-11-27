# API-RapidOCR

Stateless OCR API untuk Vercel Python Functions, memakai RapidOCR (model PP-OCR dalam ONNX Runtime). Tidak ada kuota harian.

## Endpoint

| Method | Path | Keterangan |
| --- | --- | --- |
| GET | `/api/health` | Cek hidup, tanpa auth |
| POST | `/api/ocr` | OCR satu gambar. Butuh header `x-api-key` |

`POST /api/ocr` menerima salah satu dari dua bentuk:

```bash
# 1. URL gambar (server yang mengunduh)
curl -X POST https://<project>.vercel.app/api/ocr \
  -H "x-api-key: $OCR_API_KEY" -H "Content-Type: application/json" \
  -d '{"url": "https://example.com/flyer.jpg"}'

# 2. Upload langsung
curl -X POST https://<project>.vercel.app/api/ocr \
  -H "x-api-key: $OCR_API_KEY" -F "file=@flyer.jpg"
```

Respons:

```json
{ "text": "baris 1\nbaris 2", "lines": [{ "text": "...", "score": 0.99, "box": [[x, y], ...] }], "elapsedMs": 940 }
```

## Environment variable

| Nama | Wajib | Keterangan |
| --- | --- | --- |
| `OCR_API_KEY` | Ya | Kunci untuk header `x-api-key`. Jika kosong, semua request OCR ditolak (503/401). |

Atur di Vercel: Project → Settings → Environment Variables.

## Batas

- Ukuran gambar maksimal 12 MB. Sisi terpanjang diperkecil ke 2000 px sebelum OCR.
- Unduhan dari URL berhenti setelah 15 detik.

## Deploy ke Vercel

1. Import repo ini di Vercel (Add New → Project → pilih `API-RapidOCR`). Framework tidak perlu diubah.
2. Isi `OCR_API_KEY` di Environment Variables, lalu deploy.
3. Cek `https://<project>.vercel.app/api/health`.

Dependensi dikunci di `uv.lock`. `opencv-python` (versi GUI) sengaja di-override ke versi headless karena Vercel tidak menyediakan libGL.

## Menjalankan lokal

```bash
uv sync
OCR_API_KEY=dev uv run uvicorn app:app --reload
```
