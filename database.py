"""
database.py

WHY this file exists: session_metadata and session_histories currently
live only in RAM (plain Python dictionaries), which means they vanish the
moment the server restarts. This file replaces those dictionaries with
real storage on disk, using SQLite - a lightweight, file-based database.

WHY isolate this in its own file: main.py shouldn't need to know HOW data
is stored (SQL queries, table structure) - it should just call simple
functions like save_session(...) or get_history(...). This is the same
separation-of-concerns idea as embeddings.py and pdf_utils.py.
"""
import sqlite3
import json
DB_PATH="app.db"
def init_db():
    """
    Creates the database file and its tables, if they don't already exist.
    WHY call this every time the app starts, instead of once manually:
    "CREATE TABLE IF NOT EXISTS" is safe to run repeatedly - it does
    nothing if the table already exists, and creates it fresh the very
    first time the app ever runs. This means anyone cloning your project
    doesn't need a manual setup step - just run the app.
    """
    conn=sqlite3.connect(DB_PATH)
    cursor=conn.cursor()
    cursor.execute(""" 
    CREATE TABLE IF NOT EXISTS sessions(
                   session_id TEXT PRIMARY KEY,
                   filename TEXT NOT NULL,
                   chunk_count INTEGER NOT NULL,
                   uploaded_at TEXT NOT NULL,
                   history TEXT NOT NULL)""")
    conn.commit()
    conn.close()
def save_session(session_id:str, filename:str,chunk_count:int, uploaded_at:str):
     conn=sqlite3.connect(DB_PATH)
     cursor=conn.cursor()
     cursor.execute(
          """ INSERT INTO sessions (session_id,filename,chunk_count,uploaded_at,history)
             VALUES(?,?,?,?,?) 
          """,
          (session_id,filename,chunk_count,uploaded_at,json.dumps([])),
     )
     conn.commit()
     conn.close()
def get_session(session_id:str):
        conn=sqlite3.connect(DB_PATH)
        cursor=conn.cursor()
        cursor.execute(
              "SELECT filename, chunk_count,uploaded_at, history from sessions where session_id=?",
              (session_id,),
        )
        row=cursor.fetchone()
        conn.close()
        if row is None:
            return None
        filename,chunk_count,uploaded_at,history_json=row
        return {
             "filename":filename,
             "chunk_count":chunk_count,
             "uploaded_at":uploaded_at,
             "history":json.loads(history_json),
        }
def list_sessions():
      conn=sqlite3.connect(DB_PATH)
      cursor=conn.cursor()
      cursor.execute(
           "select session_id ,filename,uploaded_at from sessions order by uploaded_at desc "
             )
      rows=cursor.fetchall()
      conn.close()
      return [{
           "session_id":r[0], "filename":r[1],"uploaded_at":r[2]
      } for r in rows ]

def update_history(session_id:str,history:list):
     conn=sqlite3.connect(DB_PATH)
     cursor=conn.cursor()
     cursor.execute(
          "update sessions set history=? where session_id=?",
          (json.dumps(history),session_id),
     )
     conn.commit()
     conn.close()
     
      
     