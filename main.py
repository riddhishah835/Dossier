from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi import UploadFile, File
from pdf_utils import extract_text_from_pdf
import chromadb
from chunking import chunk_text
from embeddings import get_embedding_function
from pydantic import BaseModel
from generate import generate_answer,explain_text
import uuid
from fastapi import HTTPException
from datetime import datetime, timezone
from database import init_db, save_session, get_session, list_sessions, update_history

class chatRequest(BaseModel):
    question:str # every request needs questions and a session_id 
    session_id:str # baseModel code .. fast api will automatically validate any request agaist this so u dont ahave to manually validate it 
class ExplainRequest(BaseModel):
    text:str
app= FastAPI()
init_db()
client=chromadb.PersistentClient(path="./chroma_db")
embedding_fn=get_embedding_function()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
) 
@app.get("/health") # used to receive data 
def health_check():
    return {"status":"ok"} # checking the staus of the file 

@app.post("/upload") # used to send data 
async def upload_pdf(file:UploadFile=File(...)): # this is needed ther is no default 
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400,detail="ONLY PDF FILES ARE ACCEPTED")
    contents=await file.read()
    save_path=f"data/{file.filename}"# create a filepath in datausing the original name of the file 
    with open(save_path,"wb") as f: # wb means write in  binary 
        f.write(contents)
    session_id=uuid.uuid4().hex
    try:
        text=extract_text_from_pdf(save_path)
    except Exception as e:
        print("PDF EXTRACTION ERROR:",repr(e))
        raise HTTPException(status_code=400, detail="COULD NOT READ THIS PDF")
    
    chunks=chunk_text(text,chunk_size=100, overlap=20)
    if not chunks:
        raise HTTPException(status_code=400, detail="NO READABLE TEXT FOUND IN PDF")
    collection=client.get_or_create_collection(
        name=f"doc_{session_id}",
        embedding_function=embedding_fn,
    )
    ids=[f"{file.filename}-chunk-{i}" for i in range(len (chunks))]
    metadatas=[{"source":file.filename,"chunk_index":i} for i in range(len(chunks)) ]
    collection.add(documents=chunks, ids=ids,metadatas=metadatas)
    save_session(
        session_id=session_id,
        filename=file.filename,
        chunk_count=len(chunks),
        uploaded_at=datetime.now(timezone.utc).isoformat(),

    )
    return {"filename":file.filename,"chunk_count":len(chunks),"session_id":session_id}

@app.post("/chat")
async def chat (request:chatRequest):
    try:
         collection=client.get_collection(
        name=f"doc_{request.session_id}",
        embedding_function=embedding_fn,
        )
       
    except Exception as e:
        print("REAL ERROR:", repr(e))
        raise HTTPException(status_code=400, detail="NO DOCUMENT LOADED FOR THIS SESSION")
    # request malformed error 
    results=collection.query(
        query_texts=[request.question],
        n_results=2,
    )
    chunks=results["documents"][0]
    session_data=get_session(request.session_id)
    history=session_data["history"] if session_data else []
    history_text=""
    for turn in history:
        history_text+=f"{turn['role']}:{turn['content']}\n"
    combined_context=chunks+[f"conversation so far:\n{history_text}"]
    answer=generate_answer(request.question,combined_context)
    history.append({"role":"user","content":request.question})
    history.append({"role":"assistant","content":answer})
    update_history(request.session_id,history)
    return {"answer":answer}
@app.get("/sessions") # for the side like chatbar 
def get_sessions_route():
    return {"sessions":list_sessions()}
   
@app.get("/sessions/{session_id}")
def get_session_route(session_id:str):
    session_data=get_session(session_id)
    if session_data is None:
        raise HTTPException(status_code=404,detail="SESSION NOT FOUND")# request not found 
    return {
        "filename":session_data["filename"],
        "history":session_data["history"],# get (value,default )
        "chunk_count":session_data["chunk_count"],
    }
@app.post("/explain")
async def explain (request:ExplainRequest):
    if not request.text.strip():
        raise HTTPException(status_code=400,detail="NO TEXT PROVIDED")
    
   
    answer=explain_text(request.text)
    return {"answer":answer}

import os
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

STATIC_DIR = "./static"
if os.path.exists(STATIC_DIR):
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")

