"""Example: Multipart file upload — images, audio, and documents.

Demonstrates the ``@app.upload("name")`` decorator for handling
multipart/form-data requests (file uploads) alongside text fields.

Start the server:
    python examples/multipart_example.py

Test with curl:

    # Upload an image with a prompt
    curl -X POST http://localhost:8080/upload/image \
         -F "file=@photo.jpg" \
         -F "prompt=Describe this image in detail"

    # Upload audio for transcription
    curl -X POST http://localhost:8080/upload/audio \
         -F "file=@recording.wav" \
         -F "language=es"

    # Upload a document for summarisation
    curl -X POST http://localhost:8080/upload/document \
         -F "file=@report.txt" \
         -F "task=summarize"

Test from JavaScript (frontend):
    const form = new FormData();
    form.append("file", fileInput.files[0]);
    form.append("prompt", "Describe this image");

    const res = await fetch("http://localhost:8080/upload/image", {
        method: "POST",
        body: form,
    });
    const data = await res.json();
    console.log(data.output);
"""

import os
from pathlib import Path

from langchain_openai import ChatOpenAI
from langchain_core.messages import HumanMessage

from kibo_fwk import KiboFwkRestApp, ServerLimits
from kibo_fwk.http.domain import UploadStrategy

app = KiboFwkRestApp(
    limits=ServerLimits(
        max_upload_file_mb=32,
        max_upload_total_mb=128,
        upload_strategy=UploadStrategy.TEMPFILE,
        upload_b64=True,
        upload_b64_small_max_mb=2,
    )
)

llm = ChatOpenAI(
    model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
    api_key=os.getenv("OPENAI_API_KEY"),
)


# ---------------------------------------------------------------------------
# Image upload → multimodal LLM
# ---------------------------------------------------------------------------


@app.upload("image")
async def handle_image(payload, context):
    """Receive an image via multipart and describe it with a vision model.

    payload["files"]["file"] contains:
        - path: temporary file with the content (deleted after the handler)
        - data_b64: base64-encoded string (ready for LLM)
        - filename, content_type, size
    payload["fields"] contains any extra text fields (e.g. "prompt").
    """
    file_info = payload["files"]["file"]
    prompt = payload["fields"].get("prompt", "Describe this image")
    content_type = file_info["content_type"] or "image/jpeg"

    message = HumanMessage(
        content=[
            {"type": "text", "text": prompt},
            {
                "type": "image_url",
                "image_url": {"url": f"data:{content_type};base64,{file_info['data_b64']}"},
            },
        ]
    )

    result = await llm.ainvoke([message])
    return {"description": result.content, "filename": file_info["filename"]}


# ---------------------------------------------------------------------------
# Audio upload → transcription via multimodal LLM
# ---------------------------------------------------------------------------


@app.upload("audio")
async def handle_audio(payload, context):
    """Receive audio via multipart and transcribe it."""
    file_info = payload["files"]["file"]
    language = payload["fields"].get("language", "auto")

    # Derive audio format from content type or filename
    filename = (file_info.get("filename") or "").lower()
    content_type = (file_info.get("content_type") or "").lower()
    _MIME_TO_FMT = {
        "audio/wav": "wav",
        "audio/x-wav": "wav",
        "audio/mpeg": "mp3",
        "audio/mp3": "mp3",
        "audio/mp4": "mp4",
        "audio/aac": "aac",
        "audio/ogg": "ogg",
        "audio/webm": "webm",
        "audio/flac": "flac",
        "audio/x-flac": "flac",
        "audio/x-m4a": "m4a",
        "audio/m4a": "m4a",
        "audio/3gpp": "3gp",
    }
    fmt = _MIME_TO_FMT.get(content_type)
    if fmt is None and "." in filename:
        ext = filename.rsplit(".", 1)[-1]
        _EXT_TO_FMT = {
            "wav": "wav",
            "mp3": "mp3",
            "mp4": "mp4",
            "m4a": "m4a",
            "aac": "aac",
            "ogg": "ogg",
            "webm": "webm",
            "flac": "flac",
            "3gp": "3gp",
        }
        fmt = _EXT_TO_FMT.get(ext)
    if fmt is None:
        return {
            "error": (
                f"Unsupported or unknown audio format (content_type='{content_type}', "
                f"filename='{filename}'). Please upload WAV, MP3, MP4/M4A, OGG, WEBM, FLAC or 3GP."
            )
        }

    message = HumanMessage(
        content=[
            {
                "type": "text",
                "text": f"Transcribe this audio. Language hint: {language}",
            },
            {
                "type": "input_audio",
                "input_audio": {
                    "data": file_info["data_b64"],
                    "format": fmt,
                },
            },
        ]
    )

    result = await llm.ainvoke([message])
    return {"transcription": result.content, "filename": file_info["filename"]}


# ---------------------------------------------------------------------------
# Document upload → summarisation (read as text)
# ---------------------------------------------------------------------------


@app.upload("document")
async def handle_document(payload, context):
    """Receive a document and summarise it (text or PDF)."""
    file_info = payload["files"]["file"]
    task = payload["fields"].get("task", "summarize")

    filename = file_info.get("filename") or ""
    content_type = (file_info.get("content_type") or "").lower()
    data = Path(file_info["path"]).read_bytes()

    text_content: str | None = None

    # Simple PDF detection by content type or extension
    is_pdf = content_type == "application/pdf" or filename.lower().endswith(".pdf")

    if is_pdf:
        # Attempt to extract text from PDF
        try:
            from io import BytesIO
            from pypdf import PdfReader  # type: ignore[import-not-found]

            reader = PdfReader(BytesIO(data))
            pages_text = []
            for page in reader.pages:
                try:
                    t = page.extract_text() or ""
                except Exception:
                    t = ""
                if t:
                    pages_text.append(t)
            text_content = "\n\n".join(pages_text).strip()
        except ModuleNotFoundError:
            return {"error": "PDF support requires pypdf. Install with: uv add pypdf"}
        except Exception as exc:
            return {"error": f"Failed to extract text from PDF: {exc}"}
    else:
        # Decode text documents (txt, csv, md, etc.)
        try:
            text_content = data.decode("utf-8")
        except UnicodeDecodeError:
            return {
                "error": (
                    "Cannot read binary file as text. "
                    "For PDFs, upload a .pdf or set content-type=application/pdf."
                )
            }

    if not text_content:
        return {"error": "No text content could be extracted from the document."}

    message = HumanMessage(content=f"Please {task} the following document:\n\n{text_content}")

    result = await llm.ainvoke([message])
    return {"result": result.content, "filename": file_info["filename"]}


# ---------------------------------------------------------------------------
# Standard text entrypoint (still works alongside uploads)
# ---------------------------------------------------------------------------


@app.entrypoint
async def invoke(payload, context):
    """Standard JSON text endpoint — coexists with upload endpoints."""
    text = payload if isinstance(payload, str) else payload.get("prompt", str(payload))
    result = await llm.ainvoke(text)
    return {"response": result.content}


if __name__ == "__main__":
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8080"))
    server = os.getenv("ASGI_SERVER", "uvicorn")
    try:
        app.run(host=host, port=port, server=server)
    except KeyboardInterrupt:
        pass
