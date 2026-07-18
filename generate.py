"""
generate.py

WHY this file exists: this is the "Generation" half of RAG - the G in RAG.
ask.py proved retrieval works (finding the right chunks). This file takes
those chunks plus the original question, and asks an actual LLM to turn
them into a real, readable answer - instead of just dumping raw chunks
at the user.
"""

import os
from google import genai

def generate_answer(question: str, context_chunks: list[str]) -> str:
    # Combine all the retrieved chunks into one block of text, with a
    # blank line between each one so the model can tell them apart.
    context = "\n\n".join(context_chunks)

    # This is the actual instruction we send to the model. We're telling
    # it explicitly to use ONLY the context we give it - not its own
    # general knowledge. This is the single most important idea in RAG:
    # we're not asking the model "what do you know about photosynthesis,"
    # we're asking it "given THIS specific text, answer THIS question."
    prompt = f"""Answer the question using the context below.
If the context mentions the function, library, or topic (such as numpy, pandas, pd.cut, etc.) but does not fully define or explain it, you should supplement with your own knowledge of Python, NumPy, and Pandas to provide a helpful, clear explanation for a student.
Otherwise, if the question is completely unrelated to the topics or context, say "I don't have enough information to answer that."
Respond in a complete sentence or two.

Context:
{context}

Question: {question}

Answer:"""

    # Client() with no arguments automatically looks for the
    # GEMINI_API_KEY environment variable we set in Step 3 - this is why
    # we didn't need to pass the key directly into our code.
    client = genai.Client()

    # This is the actual network call to Google's servers. We send the
    # model name and our prompt, and the model sends back a response.
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )

    # response.text is where the actual generated answer text lives.
    return response.text


if __name__ == "__main__":
    test_context = [
        "Chlorophyll is the green pigment found inside chloroplasts. "
        "It absorbs sunlight, mainly in the red and blue wavelengths, "
        "and reflects green light, which is why plants appear green."
    ]
    answer = generate_answer("What pigment makes plants look green?", test_context)
    print(answer)

def explain_text(text: str) -> str:
    prompt = f"""Explain the following text clearly and concisely, as if to someone unfamiliar with the topic:

{text}

Explanation:"""

    client = genai.Client()
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
    )
    return response.text