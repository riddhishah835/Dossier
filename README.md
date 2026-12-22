# Dossier

A video and PDF processing agent that enables document ingestion, chunking, embedding, and question-answering capabilities.

## Features

- **Document Processing**: Ingest and process PDFs, web content, and other documents
- **Scans and Photos**: Reads scanned PDFs and phone photos (JPG, PNG, HEIC, WebP, TIFF) on your own computer, in English and other Latin-script languages
- **Smart Chunking**: Token-based and semantic chunking strategies
- **Vector Embeddings**: Generate embeddings for semantic search
- **RAG Pipeline**: Retrieval-Augmented Generation for Q&A
- **Document Comparison**: See what changed between two documents, with the clause and page for each difference
- **Answers in Your Language**: Pick a language, or let Dossier reply in the language of your question, even when the document is in another
- **Page Citations**: Every answer lists the exact lines it is based on and their pages, checked against the document
- **Contract Brief**: One page on what you pay, what you must do, how to cancel and the penalties, plus red flags, each with the exact wording and page
- **Deadlines**: Find renewals, notice periods and payment dates, and export them to your calendar
- **Web Interface**: React-based frontend for interaction
- **Browser Extension**: Quick access via browser extension

## Project Structure

```
├── app/                    # Main application package
│   ├── api/               # API routes
│   ├── core/              # Core configuration and database
│   ├── main.py            # FastAPI application entry point
│   ├── models/            # Data models
│   └── services/          # Business logic services
├── scripts/               # Utility scripts
├── tests/                 # Test suite
├── frontend/              # React frontend application
├── extension/             # Browser extension
├── static/                # Static assets
├── run.py                 # Application runner
└── requirements.txt       # Python dependencies
```

## Getting Started

### Prerequisites

- Python 3.10+
- Node.js 18+ (for frontend)
- Git

### Installation

1. Clone the repository:
```bash
git clone https://github.com/riddhishah835/Dossier.git
cd Dossier
```

2. Create and activate a virtual environment:
```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
```

3. Install Python dependencies:
```bash
pip install -r requirements.txt
```

4. Install frontend dependencies:
```bash
cd frontend
npm install
cd ..
```

5. Set up environment variables:
```bash
cp .env.example .env                    # backend: add your Gemini API key here
cp frontend/.env.example frontend/.env  # frontend: only needed if the backend moves
```

The backend only accepts connections from your own computer by default. To let
other devices in, set both `API_HOST=0.0.0.0` and `DOSSIER_ACCESS_KEY` in `.env`.
Everyone with the key can see every document, so share it only with people you trust.

### Private mode

By default, questions and the relevant parts of your document are sent to Google
Gemini. In private mode a model on your own computer writes the answers instead.

1. Install [Ollama](https://ollama.com/download) and start it.
2. Download a model: `ollama pull gemma3:4b` (about 3.3 GB)
3. Set `PRIVATE_MODE=true` in `.env` and restart the backend.

`GET /health` reports whether private mode is on. If the local model isn't
available you get an error; Dossier never falls back to Gemini. It also refuses
Ollama's online (`cloud`) models and any `LOCAL_LLM_URL` on another machine.

Expect slower and less accurate answers than Gemini's. Optional settings:

| Setting | Default | Purpose |
| --- | --- | --- |
| `LOCAL_LLM_MODEL` | `gemma3:4b` | Any downloaded Ollama model |
| `LOCAL_LLM_CONTEXT` | `8192` | Tokens the model can read at once; raise it if long chats fail |
| `LOCAL_LLM_TIMEOUT` | `300` | Seconds to wait for each answer |
| `LOCAL_LLM_URL` | `http://localhost:11434` | Where Ollama listens on this computer |

The first run still needs internet access to download the search model. Turning a
web page into a PDF always contacts that website.

### Running the Application

Start the backend server:
```bash
python run.py
```

Start the frontend development server:
```bash
cd frontend
npm run dev
```

### Running Tests

```bash
pytest tests/
```

## API Endpoints

- `POST /upload` - Upload and index a PDF or a photo of a page; returns a `session_id`
- `POST /chat` - Ask a question about an uploaded PDF
- `GET /sessions` - List uploaded documents
- `GET /sessions/{session_id}` - Get one document's chat history
- `GET /sessions/{session_id}/brief` - Get the contract brief and red flags; `status` is `none`, `pending`, `ready` or `failed`
- `POST /sessions/{session_id}/brief` - Write the brief again
- `DELETE /sessions/{session_id}` - Delete a document, its file and its chat
- `POST /compare` - Compare two uploaded documents (`session_id_a`, `session_id_b`)
- `POST /sessions/{session_id}/deadlines` - Find a document's deadlines (add `?refresh=true` to search again)
- `GET /sessions/{session_id}/deadlines.ics` - Download them as a calendar file (repeat `ids` to choose some)
- `POST /explain` - Explain a piece of text
- `POST /web-to-pdf` - Convert a web page to a PDF
- `GET /health` - Health check

If `DOSSIER_ACCESS_KEY` is set, send it in the `X-Access-Key` header on every
request except `/health`.

## Browser Extension

The extension is located in the `extension/` directory. Load it as an unpacked extension in Chrome/Edge for quick access.
If your backend uses an access key, enter it in the popup's settings.

## License

MIT License