"""
chat.py

WHY this file exists: ask.py proves the RAG pipeline works for ONE question,
run once, then the program ends. A real assistant should let you keep
asking questions in the same session, and should remember what you already
asked - so if you say "what about the second one?" it knows what "the
second one" refers to.
"""

import chromadb
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.config import settings
from app.services.embeddings import get_embedding_function
from app.services.generate import generate_answer


def retrieve_chunks(collection, question: str, n_results: int = 2):
    """
    Pulled out of ask.py's logic into its own small function, because we're
    about to call this same retrieval step over and over in a loop, and
    repeating the same 4 lines every loop iteration would be messy.
    """
    results = collection.query(
        query_texts=[question],
        n_results=n_results,
    )
    return results["documents"][0]


def run_chat():
    # Connect once, outside the loop. WHY outside: connecting to the
    # database and loading the embedding model both take a little time.
    # We only want to pay that cost ONCE per session, not every single
    # time you ask a question.
    client = chromadb.PersistentClient(path=settings.chroma_path)
    collection = client.get_or_create_collection(
        name=settings.collection_name,
        embedding_function=get_embedding_function(),
    )

    # This list is our "memory" - every question you ask and every answer
    # you get back gets added here, in order. WHY a list of dictionaries:
    # each entry needs two pieces of information (who said it, what they
    # said), and a dictionary is the natural way to pair a label with a
    # value: {"role": "user", "content": "..."}.
    conversation_history = []

    print("Chat with your PDF. Type 'quit' to exit.\n")

    # WHY an infinite loop (`while True`) instead of a `for` loop:
    # we have no idea in advance how many questions you'll ask - could be
    # 1, could be 50. `while True` keeps going forever UNTIL something
    # inside it explicitly tells it to stop (the `break` below).
    while True:
        question = input("You: ")

        # WHY check for "quit" before doing anything else: otherwise we'd
        # waste time retrieving chunks and calling the LLM for a message
        # that isn't actually a real question.
        if question.strip().lower() == "quit":
            print("Goodbye!")
            break  # break immediately exits the while loop

        # Step 1: retrieve relevant chunks for THIS question.
        chunks = retrieve_chunks(collection, question)

        # Step 2: build a version of the question that includes recent
        # conversation history, so the model has context on what you've
        # already discussed.
        history_text = ""
        for turn in conversation_history:
            history_text += f"{turn['role']}: {turn['content']}\n"

        # We pass the history as EXTRA context, on top of the retrieved
        # PDF chunks, so generate_answer sees both: what the document says,
        # and what's already been discussed in this conversation.
        combined_context = chunks + [f"Conversation so far:\n{history_text}"]

        # Step 3: generate the actual answer.
        answer = generate_answer(question, combined_context)

        print(f"Assistant: {answer}\n")

        # Step 4: save this exchange into memory, so the NEXT loop
        # iteration (the next question) has access to it.
        conversation_history.append({"role": "user", "content": question})
        conversation_history.append({"role": "assistant", "content": answer})


if __name__ == "__main__":
    run_chat()