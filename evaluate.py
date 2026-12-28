"""Run the 25 questions twice (before and after the one change) and write the report.

    python evaluate.py          runs whatever is not done yet, then writes the report
    python evaluate.py --fresh  forgets old answers and starts again

before = passages without the course name
after  = the same passages with the course name added
Everything else (model, prompt, passage size, number of passages) stays the same.
"""
import argparse
import json
import re
from pathlib import Path

import psutil
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

import rag

HERE = Path(__file__).parent
OUT = HERE / "results"
RUNS = {"before": False, "after": True}       # run name -> use course labels?


def memory_mb():
    """Memory used by Ollama (which holds the model) plus this script."""
    total = psutil.Process().memory_info().rss
    for proc in psutil.process_iter(["name", "memory_info"]):
        name = (proc.info["name"] or "").lower()
        if ("ollama" in name or "llama-server" in name) and proc.info["memory_info"]:
            total += proc.info["memory_info"].rss
    return round(total / 1024 ** 2)


def is_right(q, result):
    """First-pass check. You confirm or correct it in the spreadsheet."""
    if q["type"] == "not in document":
        return result["refused"]
    if result["refused"]:
        return False
    answer = re.sub(r"[\[(]?\bpages?\s*\d+[\])]?", "", result["answer"], flags=re.I)
    return all(re.search(p, answer, flags=re.I | re.S) for p in q["must_match"])


def run(name, labels, questions):
    path = OUT / f"{name}.json"
    done = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    finished = {r["id"] for r in done}
    if len(finished) == len(questions):
        return done
    bot = rag.Assistant(labels=labels)
    if not finished:
        bot.ask("What is this document?")      # warm-up, so loading the model is not timed
    for q in questions:
        if q["id"] in finished:
            continue
        r = bot.ask(q["question"])
        found = [p["page"] for p in r["passages"]]
        done.append({
            "id": q["id"], "type": q["type"], "question": q["question"], "expected": q["expected"],
            "answer": r["answer"], "refused": r["refused"], "right": is_right(q, r),
            "source_page": r["source"]["page"] if r["source"] else None,
            "pages_found": found,
            "right_page_found": bool(set(found) & set(q["pages"])) if q["pages"] else None,
            "seconds": r["seconds"], "memory_mb": memory_mb(),
        })
        path.write_text(json.dumps(done, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[{name}] {q['id']:>2}/25  {'right' if done[-1]['right'] else 'WRONG'}  {r['seconds']}s")
    return done


BOLD, HEAD = Font(bold=True), PatternFill("solid", fgColor="DCE6F1")
INPUT = PatternFill("solid", fgColor="FFF9DB")


def answer_sheet(book, name, rows):
    ws = book.create_sheet(name.capitalize())
    ws.append(["No.", "Type", "Question", "Expected answer", "Model answer", "Page shown",
               "Right page found by search", "Auto check", "Your check (right / wrong)",
               "Final", "Made up?", "Seconds", "Memory (MB)"])
    for i, r in enumerate(rows, start=2):
        found = "" if r["right_page_found"] is None else ("yes" if r["right_page_found"] else "no")
        ws.append([r["id"], r["type"], r["question"], r["expected"], r["answer"], r["source_page"],
                   found, "right" if r["right"] else "wrong", None,
                   f'=IF(I{i}="",H{i},LOWER(TRIM(I{i})))',
                   # Made up = it gave an answer, and that answer was wrong
                   "no" if r["refused"] else f'=IF(J{i}="wrong","yes","no")',
                   r["seconds"], r["memory_mb"]])
        ws.cell(i, 9).fill = INPUT
    for col, width in enumerate([6, 16, 48, 40, 60, 9, 13, 10, 14, 9, 10, 10, 12], start=1):
        ws.column_dimensions[get_column_letter(col)].width = width
    for row in ws.iter_rows():
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for cell in ws[1]:
        cell.font, cell.fill = BOLD, HEAD
    ws.freeze_panes = "D2"


def summary_sheet(book):
    ws = book.active
    ws.title = "Before and after"
    ws.append(["Measure", "Before (no course name)", "After (course name added)"])
    kinds = [("Easy questions right (of 10)", "easy"), ("Hard questions right (of 10)", "hard"),
             ("Correctly refused (of 5)", "not in document")]
    ws.append(["Accuracy, all 25"] + [f'=COUNTIF({s}!J2:J26,"right")/25' for s in ("Before", "After")])
    for label, kind in kinds:
        ws.append([label] + [f'=COUNTIFS({s}!B2:B26,"{kind}",{s}!J2:J26,"right")' for s in ("Before", "After")])
    ws.append(["Made something up (of 25)"] + [f'=COUNTIF({s}!K2:K26,"yes")' for s in ("Before", "After")])
    ws.append(["Right page found by search (of 20)"] + [f'=COUNTIF({s}!G2:G26,"yes")' for s in ("Before", "After")])
    ws.append(["Average response time (seconds)"] + [f"=AVERAGE({s}!L2:L26)" for s in ("Before", "After")])
    ws.append(["Peak memory (MB)"] + [f"=MAX({s}!M2:M26)" for s in ("Before", "After")])
    ws.append([])
    ws.append(["Fill the yellow 'Your check' column wherever the auto check got it wrong. These numbers update."])
    ws.append(["Made up means the model gave an answer and it was wrong, instead of saying the document does not say."])
    for cell in ws[1]:
        cell.font, cell.fill = BOLD, HEAD
    for cell in ws[2][1:]:
        cell.number_format = "0%"
    for cell in ws[8][1:]:
        cell.number_format = "0.0"
    ws.column_dimensions["A"].width = 38
    ws.column_dimensions["B"].width = ws.column_dimensions["C"].width = 26


def print_summary(results):
    for name, rows in results.items():
        right = sum(r["right"] for r in rows)
        made_up = sum(not r["right"] and not r["refused"] for r in rows)
        seconds = sum(r["seconds"] for r in rows) / len(rows)
        print(f"{name:>6}: {right}/25 right, {made_up} made up, {seconds:.1f}s average, "
              f"{max(r['memory_mb'] for r in rows)} MB peak")
    print("\nFailures after the change (pick your three worst from these):")
    for r in results["after"]:
        if not r["right"]:
            cause = ("made up an answer" if r["right_page_found"] is None
                     else "search missed the page" if not r["right_page_found"]
                     else "had the page, model misread or refused")
            print(f"  Q{r['id']} ({cause}): {r['question']}\n      said: {r['answer'][:150]}")


if __name__ == "__main__":
    args = argparse.ArgumentParser()
    args.add_argument("--fresh", action="store_true")
    if args.parse_args().fresh:
        for name in RUNS:
            (OUT / f"{name}.json").unlink(missing_ok=True)
    problem = rag.check_ollama()
    if problem:
        raise SystemExit(problem)
    OUT.mkdir(exist_ok=True)
    questions = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    results = {name: run(name, labels, questions) for name, labels in RUNS.items()}
    book = Workbook()
    summary_sheet(book)
    for name, rows in results.items():
        answer_sheet(book, name, rows)
    book.save(OUT / "evaluation.xlsx")
    print_summary(results)
    print(f"\nWrote {OUT / 'evaluation.xlsx'}")
