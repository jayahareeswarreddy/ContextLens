"""Requires a running local Ollama server and a downloaded model."""
import os

from contextlens import ContextLens

if __name__ == "__main__":
    import ollama

    lens = ContextLens("Local Ollama", capture_content=True)
    lens.auto_instrument(["ollama"])
    try:
        client = ollama.Client(host="http://127.0.0.1:11434")
        with lens.run() as uid:
            print("Trace:", uid)
            stream = client.chat(
                model=os.getenv("OLLAMA_MODEL", "llama3.2"),
                messages=[{"role":"user", "content":"Explain a database index in two sentences."}],
                stream=True,
            )
            for chunk in stream:
                print(chunk.message.content, end="", flush=True)
            print()
    finally:
        lens.close()
        if lens.dropped:
            print("Trace events dropped:", lens.dropped)
