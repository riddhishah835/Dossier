# Dossier

A video and PDF processing agent that enables document ingestion, chunking, embedding, and question-answering capabilities.

## Features

- **Document Processing**: Ingest and process PDFs, web content, and other documents
- **Smart Chunking**: Token-based and semantic chunking strategies
- **Vector Embeddings**: Generate embeddings for semantic search
- **RAG Pipeline**: Retrieval-Augmented Generation for Q&A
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
cp frontend/.env.example frontend/.env
# Edit .env with your configuration
```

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

- `POST /api/ingest` - Ingest documents
- `POST /api/ask` - Ask questions about ingested documents
- `GET /api/health` - Health check

## Browser Extension

The extension is located in the `extension/` directory. Load it as an unpacked extension in Chrome/Edge for quick access.

## License

MIT License