from dotenv import load_dotenv
load_dotenv()

from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi import UploadFile, File, BackgroundTasks
from app.services.pdf_utils import TooManyScannedPagesError, extract_pages, extract_text_from_pdf
from app.services.ocr import IMAGE_EXTENSIONS, image_to_pdf
import chromadb
from app.services.brief import write_brief
from app.services.chunking_tokens import chunk_pages
from app.services.citations import check_quotes
from app.services.calendar_export import build_calendar
from app.services.compare import DocumentsTooLongError, compare_documents
from app.services.deadlines import DocumentTooLongError, extract_deadlines
from app.services.embeddings import get_embedding_function
from app.services.web_to_pdf import convert_webpage_to_pdf
from pydantic import BaseModel, HttpUrl, field_validator
from app.services.generate import (
    answer_with_quotes,
    explain_text,
    translate_for_search,
    MissingAPIKeyError,
    RateLimitError,
    QuotaExceededError,
    LLMError,
)
from app.services.language import AUTO, LANGUAGES, languages_differ, normalize_language
import json
import uuid
import re
import os
from pathlib import Path
import requests
from fastapi import HTTPException, Query, Response
from datetime import datetime, timezone
from app.core.database import (
    init_db,
    save_session_sync as save_session,
    get_session_sync as get_session,
    list_sessions_sync as list_sessions,
    update_history_sync as update_history,
    close_db,
    delete_session_sync,
    fail_interrupted_briefs,
    get_brief,
    start_brief,
    get_deadlines_sync,
    save_deadlines_sync,
)
from app.core.config import settings, get_cors_origins
from app.core.logging_config import get_logger
from app.core.security import require_access_key

logger = get_logger(__name__)


def sanitize_collection_name(name: str) -> str:
    """Sanitize a string to be safe for Chroma collection names."""
    sanitized = re.sub(r'[^a-zA-Z0-9_-]', '_', name)
    sanitized = sanitized[:63]
    if not sanitized or not sanitized[0].isalnum():
        sanitized = 'c_' + sanitized
    if not sanitized[-1].isalnum():
        sanitized = sanitized + 'c'
    return sanitized


COLLECTION_NAME = settings.collection_name


def upload_path(session_id: str) -> Path:
    """Where a session's PDF (or photo, saved as a PDF) is stored. Never built from the client's filename."""
    return Path(settings.upload_dir) / f"{session_id}.pdf"


class LanguageChoice(BaseModel):
    """Shared by requests whose answer can come back in a chosen language."""
    language: str = AUTO

    @field_validator("language")
    @classmethod
    def _supported_language(cls, value: str) -> str:
        return normalize_language(value)


class ChatRequest(LanguageChoice):
    question: str
    session_id: str


class ExplainRequest(LanguageChoice):
    text: str


class CompareRequest(BaseModel):
    session_id_a: str
    session_id_b: str


class WebToPDFRequest(BaseModel):
    url: HttpUrl
    title: str | None = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    fail_interrupted_briefs()
    Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    yield
    await close_db()


# App-wide, so routes added later are protected too.
app = FastAPI(lifespan=lifespan, dependencies=[Depends(require_access_key)])
client = chromadb.PersistentClient(path=settings.chroma_path)
embedding_fn = get_embedding_function()
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_cors_origins(),
    allow_origin_regex=settings.cors_origin_regex,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health_check():
    chroma_status = "unknown"
    try:
        client.heartbeat()
        chroma_status = "healthy"
    except Exception:
        chroma_status = "unhealthy"
    return {"status": "ok", "chromadb": chroma_status, "private_mode": settings.private_mode}


@app.get("/languages")
def get_languages():
    return {
        "languages": [
            {"code": code, "name": name, "native_name": native_name}
            for code, (name, native_name) in LANGUAGES.items()
        ]
    }


def build_search_query(collection, question: str, session_id: str) -> str:
    """The question in the document's language, or as asked if that is not possible."""
    sample = collection.get(where={"session_id": session_id}, limit=1)["documents"]
    if not sample or not languages_differ(question, sample[0]):
        return question
    try:
        return translate_for_search(question, sample[0][:1000])
    except LLMError as e:
        logger.warning("query_translation_failed", session_id=session_id, error=str(e))
        return question


@app.post("/upload")
async def upload_pdf(background_tasks: BackgroundTasks, file: UploadFile = File(...)):
    filename = file.filename.lower()
    if not filename.endswith((".pdf", *IMAGE_EXTENSIONS)):
        raise HTTPException(status_code=400, detail="ONLY PDF FILES AND PHOTOS ARE ACCEPTED")

    contents = await file.read()
    if filename.endswith(IMAGE_EXTENSIONS):
        try:
            contents = await run_in_threadpool(image_to_pdf, contents)
        except ValueError as e:
            logger.error("photo_conversion_failed", error=repr(e), filename=file.filename)
            raise HTTPException(status_code=400, detail="COULD NOT READ THIS PHOTO")

    session_id = uuid.uuid4().hex
    save_path = upload_path(session_id)
    save_path.parent.mkdir(parents=True, exist_ok=True)
    save_path.write_bytes(contents)

    try:
        # In a thread, because OCR is slow and would stall every other request.
        pages = await run_in_threadpool(extract_pages, str(save_path))
    except TooManyScannedPagesError:
        save_path.unlink(missing_ok=True)
        raise HTTPException(
            status_code=400,
            detail=f"TOO MANY SCANNED PAGES. THE LIMIT IS {settings.ocr_max_pages}",
        )
    except Exception as e:
        logger.error("pdf_extraction_failed", error=repr(e), filename=file.filename)
        save_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="COULD NOT READ THIS PDF")

    chunks = chunk_pages(pages, chunk_size=settings.chunk_size, overlap=settings.chunk_overlap)
    if not chunks:
        save_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="NO READABLE TEXT FOUND IN THIS DOCUMENT")

    collection = client.get_or_create_collection(
        name=COLLECTION_NAME,
        embedding_function=embedding_fn,
    )

    ids = [f"{session_id}-chunk-{i}" for i in range(len(chunks))]
    metadatas = [
        {
            "source": file.filename, "chunk_index": i, "session_id": session_id,
            "page": chunk["page"], "page_end": chunk["page_end"],
            "page_offsets": json.dumps(chunk["page_offsets"]),
        }
        for i, chunk in enumerate(chunks)
    ]
    collection.add(documents=[chunk["text"] for chunk in chunks], ids=ids, metadatas=metadatas)

    save_session(
        session_id=session_id,
        filename=file.filename,
        chunk_count=len(chunks),
        uploaded_at=datetime.now(timezone.utc).isoformat(),
    )

    # Written after the response is sent, so the upload doesn't wait for it
    start_brief(session_id)
    background_tasks.add_task(write_brief, session_id, lambda: pages)

    logger.info("pdf_uploaded", session_id=session_id, filename=file.filename, chunks=len(chunks))
    return {"filename": file.filename, "chunk_count": len(chunks), "session_id": session_id}


@app.post("/chat")
def chat(request: ChatRequest):
    try:
        collection = client.get_collection(
            name=COLLECTION_NAME,
            embedding_function=embedding_fn,
        )

    except Exception as e:
        logger.error("chromadb_collection_error", error=repr(e), session_id=request.session_id)
        raise HTTPException(status_code=400, detail="NO DOCUMENT LOADED FOR THIS SESSION")

    results = collection.query(
        query_texts=[build_search_query(collection, request.question, request.session_id)],
        n_results=settings.default_n_results,
        where={"session_id": request.session_id},
    )

    chunks = results["documents"][0] if results["documents"] else []
    metadatas = results["metadatas"][0] if results.get("metadatas") else [{}] * len(chunks)
    if not chunks:
        logger.warning("no_chunks_found", session_id=request.session_id, question=request.question)
        raise HTTPException(status_code=404, detail="NO RELEVANT CHUNKS FOUND FOR THIS SESSION")

    session_data = get_session(request.session_id)
    history = session_data["history"] if session_data else []
    history_text = ""
    for turn in history:
        history_text += f"{turn['role']}:{turn['content']}\n"

    try:
        answer, quotes = answer_with_quotes(request.question, chunks, request.language, history_text)
        logger.info("chat_response_generated", session_id=request.session_id, question_length=len(request.question))
    except MissingAPIKeyError as e:
        logger.error("llm_missing_api_key", session_id=request.session_id)
        raise HTTPException(status_code=503, detail="LLM service not configured")
    except RateLimitError as e:
        logger.warning("llm_rate_limited", session_id=request.session_id)
        raise HTTPException(status_code=429, detail="LLM rate limit exceeded, please try again")
    except QuotaExceededError as e:
        logger.error("llm_quota_exceeded", session_id=request.session_id)
        raise HTTPException(status_code=503, detail="LLM quota exceeded")
    except LLMError as e:
        logger.error("llm_error", session_id=request.session_id, error=str(e))
        raise HTTPException(status_code=502, detail=f"LLM error: {e}")

    history.append({"role": "user", "content": request.question})
    citations = check_quotes(quotes, chunks, metadatas)
    history.append({"role": "assistant", "content": answer, "citations": citations})
    update_history(request.session_id, history)
    return {"answer": answer, "sources": metadatas, "citations": citations}


@app.get("/sessions")
def get_sessions_route():
    return {"sessions": list_sessions()}


@app.get("/sessions/{session_id}")
def get_session_route(session_id: str):
    session_data = get_session(session_id)
    if session_data is None:
        raise HTTPException(status_code=404, detail="SESSION NOT FOUND")
    return {
        "filename": session_data["filename"],
        "history": session_data["history"],
        "chunk_count": session_data["chunk_count"],
    }


@app.get("/sessions/{session_id}/brief")
def get_brief_route(session_id: str):
    if get_session(session_id) is None:
        raise HTTPException(status_code=404, detail="SESSION NOT FOUND")
    return get_brief(session_id)


@app.post("/sessions/{session_id}/brief", status_code=202)
def create_brief_route(session_id: str, background_tasks: BackgroundTasks):
    """Write the brief again, or for the first time for older documents."""
    if get_session(session_id) is None:
        raise HTTPException(status_code=404, detail="SESSION NOT FOUND")
    path = upload_path(session_id)
    if not path.exists():
        # Sessions from before PDFs were stored by session ID
        raise HTTPException(status_code=409, detail="UPLOAD THIS DOCUMENT AGAIN TO GET A BRIEF")
    if start_brief(session_id):
        background_tasks.add_task(write_brief, session_id, lambda: extract_pages(str(path)))
    return get_brief(session_id)


@app.delete("/sessions/{session_id}")
def delete_session_route(session_id: str):
    deleted = delete_session_sync(session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="SESSION NOT FOUND")

    upload_path(session_id).unlink(missing_ok=True)

    try:
        collection = client.get_collection(name=COLLECTION_NAME, embedding_function=embedding_fn)
        collection.delete(where={"session_id": session_id})
        logger.info("session_deleted", session_id=session_id, chroma_cleanup="success")
    except Exception as e:
        logger.warning("chroma_cleanup_failed", session_id=session_id, error=str(e))

    return {"deleted": True, "session_id": session_id}


@app.post("/explain")
def explain(request: ExplainRequest):
    if not request.text.strip():
        raise HTTPException(status_code=400, detail="NO TEXT PROVIDED")

    try:
        answer = explain_text(request.text, request.language)
    except MissingAPIKeyError as e:
        raise HTTPException(status_code=503, detail="LLM service not configured")
    except RateLimitError as e:
        raise HTTPException(status_code=429, detail="LLM rate limit exceeded, please try again")
    except QuotaExceededError as e:
        raise HTTPException(status_code=503, detail="LLM quota exceeded")
    except LLMError as e:
        raise HTTPException(status_code=502, detail=f"LLM error: {e}")

    return {"answer": answer}


def load_document_for_comparison(session_id: str) -> tuple[str, list[str]]:
    """Return a session's filename and page texts."""
    session_data = get_session(session_id)
    if session_data is None:
        raise HTTPException(status_code=404, detail="SESSION NOT FOUND")
    filename = session_data["filename"]

    path = upload_path(session_id)
    if not path.exists():
        # Sessions from before PDFs were stored by session ID
        raise HTTPException(status_code=409, detail=f"UPLOAD {filename} AGAIN TO COMPARE IT")
    try:
        pages = extract_pages(str(path))
    except Exception as e:
        logger.error("pdf_extraction_failed", error=repr(e), session_id=session_id)
        raise HTTPException(status_code=400, detail=f"COULD NOT READ {filename}")
    if not any(page.strip() for page in pages):
        raise HTTPException(status_code=400, detail=f"NO READABLE TEXT FOUND IN {filename}")
    return filename, pages


# A plain function, so that OCR and the slow model call run outside the event loop
@app.post("/compare")
def compare(request: CompareRequest):
    if request.session_id_a == request.session_id_b:
        raise HTTPException(status_code=400, detail="CHOOSE TWO DIFFERENT DOCUMENTS")

    filename_a, pages_a = load_document_for_comparison(request.session_id_a)
    filename_b, pages_b = load_document_for_comparison(request.session_id_b)

    try:
        result = compare_documents(pages_a, pages_b)
    except DocumentsTooLongError:
        raise HTTPException(status_code=413, detail="THESE DOCUMENTS ARE TOO LONG TO COMPARE")
    except MissingAPIKeyError:
        raise HTTPException(status_code=503, detail="LLM service not configured")
    except RateLimitError:
        raise HTTPException(status_code=429, detail="LLM rate limit exceeded, please try again")
    except QuotaExceededError:
        raise HTTPException(status_code=503, detail="LLM quota exceeded")
    except LLMError as e:
        logger.error("comparison_failed", error=str(e))
        raise HTTPException(status_code=502, detail=f"LLM error: {e}")

    logger.info("documents_compared", differences=len(result["differences"]))
    return {"filename_a": filename_a, "filename_b": filename_b, **result}


# A plain function, so that OCR and the slow model call run outside the event loop
@app.post("/sessions/{session_id}/deadlines")
def find_deadlines(session_id: str, refresh: bool = False):
    """Return a document's deadlines, searching for them the first time."""
    session_data = get_session(session_id)
    if session_data is None:
        raise HTTPException(status_code=404, detail="SESSION NOT FOUND")

    deadlines = None if refresh else get_deadlines_sync(session_id)
    if deadlines is None:
        path = upload_path(session_id)
        if not path.exists():
            # Sessions from before PDFs were stored by session ID
            raise HTTPException(status_code=409, detail="UPLOAD THIS DOCUMENT AGAIN TO FIND ITS DEADLINES")
        try:
            pages = extract_pages(str(path))
        except Exception as e:
            logger.error("pdf_extraction_failed", error=repr(e), session_id=session_id)
            raise HTTPException(status_code=400, detail="COULD NOT READ THIS DOCUMENT")

        try:
            deadlines = extract_deadlines(session_id, pages)
        except DocumentTooLongError:
            raise HTTPException(status_code=413, detail="THIS DOCUMENT IS TOO LONG TO SEARCH FOR DEADLINES")
        except MissingAPIKeyError:
            raise HTTPException(status_code=503, detail="LLM service not configured")
        except RateLimitError:
            raise HTTPException(status_code=429, detail="LLM rate limit exceeded, please try again")
        except QuotaExceededError:
            raise HTTPException(status_code=503, detail="LLM quota exceeded")
        except LLMError as e:
            logger.error("deadline_search_failed", session_id=session_id, error=str(e))
            raise HTTPException(status_code=502, detail=f"LLM error: {e}")
        save_deadlines_sync(session_id, deadlines)
        logger.info("deadlines_found", session_id=session_id, count=len(deadlines))

    return {"filename": session_data["filename"], "deadlines": deadlines}


@app.get("/sessions/{session_id}/deadlines.ics")
def export_deadlines(session_id: str, ids: list[str] | None = Query(default=None)):
    """Download saved deadlines as a calendar file: the chosen ones, or all with a date."""
    session_data = get_session(session_id)
    deadlines = get_deadlines_sync(session_id)
    if session_data is None or deadlines is None:
        raise HTTPException(status_code=404, detail="NO DEADLINES SAVED FOR THIS SESSION")

    chosen = [d for d in deadlines if d["date"] and (ids is None or d["id"] in ids)]
    if not chosen:
        raise HTTPException(status_code=400, detail="NO DATED DEADLINES TO EXPORT")
    return Response(
        content=build_calendar(chosen, session_data["filename"]),
        media_type="text/calendar",
        headers={"Content-Disposition": 'attachment; filename="deadlines.ics"'},
    )


@app.post("/web-to-pdf")
async def web_to_pdf(request: WebToPDFRequest, background_tasks: BackgroundTasks):
    """Convert a web page to a clean, printable PDF."""
    import tempfile
    
    try:
        # Create temp file for PDF output
        with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
            temp_path = tmp.name
        
        # Convert in background
        result = convert_webpage_to_pdf(str(request.url), temp_path, request.title)
        
        # Return the file
        from fastapi.responses import FileResponse
        filename = f"{result['title'].replace(' ', '_')}.pdf"
        
        # Schedule cleanup
        background_tasks.add_task(lambda: Path(temp_path).unlink(missing_ok=True))
        
        return FileResponse(
            temp_path,
            media_type="application/pdf",
            filename=filename,
        )
    except requests.RequestException as e:
        logger.error("web_to_pdf_fetch_failed", url=str(request.url), error=str(e))
        raise HTTPException(status_code=400, detail=f"Failed to fetch URL: {e}")
    except Exception as e:
        logger.error("web_to_pdf_conversion_failed", url=str(request.url), error=str(e))
        raise HTTPException(status_code=500, detail=f"Conversion failed: {e}")


import os
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

STATIC_DIR = "./static"
if os.path.exists(STATIC_DIR):
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")