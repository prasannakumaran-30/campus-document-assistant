"""The assistant: read the PDF, find the right passages, ask a local model.

Everything here runs on your own machine. The only network call is to Ollama
on localhost.
"""
import re
import time
from pathlib import Path

import requests
from pypdf import PdfReader
from rank_bm25 import BM25Okapi

PDF = Path(__file__).parent / "data" / "pondicherry_btech_aiml_syllabus.pdf"
OLLAMA = "http://127.0.0.1:11434"
MODEL = "llama3.2:3b"          # 3.2 billion parameters, about 2 GB on disk
REFUSAL = "NOT IN DOCUMENT"

CHUNK_CHARS = 1200             # size of one passage
OVERLAP_LINES = 3              # lines shared by neighbouring passages
TOP_K = 5                      # passages handed to the model

# A course starts with a line such as "AMPC502 MACHINE LEARNING"
COURSE_HEADING = re.compile(r"^(AM[A-Z]{2,5}\d{3})\s+([A-Z][A-Z &,\-–()]{3,})$")
STOPWORDS = set(
    "a an and are as at be by can do does for from has have how in is it its many much must "
    "of on or per should that the their there this to under used was what when which who will "
    "with b tech according document".split()
)

SYSTEM_PROMPT = f"""You answer questions about a university document.
Use only the passages you are given. Do not use outside knowledge.
If the passages do not contain the answer, reply with exactly: {REFUSAL}
Otherwise answer in one or two short sentences and end with the page, like [page 12]."""


def tokens(text):
    """Lower-case words without stopwords; a final 's' is dropped so exam = exams."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w
            for w in words if w not in STOPWORDS]


def load_chunks(pdf=PDF, labels=True):
    """Split the PDF into passages. No passage crosses a page, so each has one page number.

    labels=True adds the course name to every passage. In this document a course runs
    over two pages but its name is printed only on the first one, so the page with the
    textbooks does not say which course it belongs to.
    """
    chunks, course = [], ""
    for page_no, page in enumerate(PdfReader(pdf).pages, start=1):
        lines = [ln.strip() for ln in (page.extract_text() or "").splitlines() if ln.strip()]
        for i, line in enumerate(lines[:3]):
            match = COURSE_HEADING.match(line)
            if match:
                course = line
                # Long names wrap onto a second line in capitals
                if i + 1 < len(lines) and re.fullmatch(r"[A-Z][A-Z &\-–()]{2,}", lines[i + 1]) \
                        and lines[i + 1] != "L T P C":
                    course += " " + lines[i + 1]
                break
            if line.startswith(("SEMESTER", "APPENDIX")):
                course = ""

        start = 0
        while start < len(lines):
            end, size = start, 0
            while end < len(lines) and size < CHUNK_CHARS:
                size += len(lines[end]) + 1
                end += 1
            chunks.append({
                "page": page_no,
                "course": course if labels else "",
                "text": "\n".join(lines[start:end]),
            })
            if end == len(lines):
                break
            start = max(end - OVERLAP_LINES, start + 1)
    return chunks


class Assistant:
    def __init__(self, model=MODEL, labels=True, top_k=TOP_K):
        self.model, self.top_k = model, top_k
        self.chunks = load_chunks(labels=labels)
        self.index = BM25Okapi([tokens(c["course"] + " " + c["text"]) for c in self.chunks])

    def search(self, question):
        """Return the top passages by BM25 keyword score."""
        scores = self.index.get_scores(tokens(question))
        best = sorted(range(len(scores)), key=lambda i: -scores[i])[: self.top_k]
        return [self.chunks[i] for i in best]

    def ask(self, question):
        started = time.perf_counter()
        passages = self.search(question)
        context = "\n\n".join(
            f"[page {p['page']}]" + (f" Course: {p['course']}" if p["course"] else "") + f"\n{p['text']}"
            for p in passages
        )
        reply = requests.post(f"{OLLAMA}/api/chat", timeout=600, json={
            "model": self.model,
            "stream": False,
            "keep_alive": "30m",
            "options": {"temperature": 0, "seed": 7, "num_ctx": 4096, "num_predict": 200},
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"Passages:\n{context}\n\nQuestion: {question}"},
            ],
        })
        if not reply.ok:
            raise RuntimeError(f"Ollama said: {reply.text}")
        answer = reply.json()["message"]["content"].strip()
        refused = REFUSAL in answer.upper()
        return {
            "answer": "The document does not say." if refused else answer,
            "refused": refused,
            "source": None if refused else pick_source(answer, passages),
            "passages": passages,
            "seconds": round(time.perf_counter() - started, 2),
        }


def pick_source(answer, passages):
    """Choose the passage to show as evidence.

    A page the model cites counts only if we really gave it that page. Among the
    candidates we show the passage sharing most words with the answer.
    """
    cited = {int(n) for n in re.findall(r"page\s*(\d+)", answer, flags=re.I)}
    candidates = [p for p in passages if p["page"] in cited] or passages
    words = set(tokens(re.sub(r"\[?page\s*\d+\]?", "", answer, flags=re.I)))
    return max(candidates, key=lambda p: len(words & set(tokens(p["course"] + " " + p["text"]))))


def check_ollama(model=MODEL):
    """Return a plain message if something is missing, or None if all is well."""
    try:
        names = [m["name"] for m in requests.get(f"{OLLAMA}/api/tags", timeout=5).json()["models"]]
    except requests.RequestException:
        return "Ollama is not running. Open the Ollama app and try again."
    if model not in names and f"{model}:latest" not in names:
        return f"The model is missing. Run: ollama pull {model}"
    return None


if __name__ == "__main__":
    import sys
    problem = check_ollama()
    if problem:
        sys.exit(problem)
    bot = Assistant()
    question = " ".join(sys.argv[1:]) or input("Question: ")
    result = bot.ask(question)
    print("\n" + result["answer"])
    if result["source"]:
        src = result["source"]
        print(f"\nSource: PDF page {src['page']}  {src['course']}\n{'-' * 60}\n{src['text']}")
    print(f"\n({result['seconds']} seconds, nothing left this laptop)")
