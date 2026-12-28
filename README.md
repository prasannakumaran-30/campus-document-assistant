# Campus document assistant

Ask questions about a 224-page university document and get an answer with the page it came from. Everything runs on your own laptop: no paid API, no cloud model, and it works with the Wi-Fi off once it is set up.

- **Document:** Pondicherry University, B.Tech AI and Machine Learning regulations and syllabus 2023-24 ([source](https://www.pondiuni.edu.in/wp-content/uploads/2023/11/Syllabus_Affiliated_Eng_B.Tech_.-Artificial-Intelligence-Machine-Learning-2023-24.pdf)), included in `data/`
- **Model:** Llama 3.2 3B (3.2 billion parameters, open weights, Llama 3.2 Community License), run by [Ollama](https://ollama.com/download)
- **Search:** BM25 keyword search

## Set up

You need Python 3.10 or newer and about 5 GB of free disk space. The model is a 2 GB download, so the time depends mostly on your internet.

1. Install Ollama from https://ollama.com/download and open it.
2. Download the model:
   ```
   ollama pull llama3.2:3b
   ```
3. In this folder, install the Python packages.

   Windows:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
   Mac or Linux:
   ```
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

## Run

Demo screen in the browser:
```
streamlit run app.py
```

One question in the terminal:
```
python rag.py "What attendance do I need to sit the exam?"
```

The first answer is slower because the model has to load. Page numbers are PDF page numbers, the ones your PDF viewer shows.

To use another model, pull it and change `MODEL` at the top of `rag.py`. On a laptop with little memory, try `qwen2.5:1.5b`.

## How it works

1. `rag.py` reads the PDF and cuts it into passages of about 1,200 characters. A passage never crosses a page, so each has one page number.
2. Your question is matched against the passages, and the best five go to the model.
3. The model may use only those passages. If the answer is not there, it is told to say so.
4. The screen shows the answer, the page, and the passage behind it. A page the model names is trusted only if it was really given that page.

## Evaluation

```
python evaluate.py
```

This asks 25 questions (10 easy, 10 hard, 5 whose answer is not in the document) twice: before and after one change. It writes `results/evaluation.xlsx` with accuracy, response time, memory and made-up answers. If it stops, run it again and it carries on. Use `--fresh` to start over.

**The one change:** in this document a course usually runs over two pages, but its name is printed only on the first. The page listing the textbooks does not say which course it belongs to. The "after" run adds the course name to every passage.

The script checks answers by looking for the key facts. Read the answers yourself and correct any wrong check in the yellow column. The summary updates.

## Files

| File | What it does |
| --- | --- |
| `rag.py` | Reads the PDF, searches, asks the model |
| `app.py` | Demo screen |
| `evaluate.py` | Runs the test and writes the report |
| `questions.json` | The 25 questions with expected answers and pages |
