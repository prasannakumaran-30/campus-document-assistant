"""Demo screen. Run with: streamlit run app.py"""
import re
import streamlit as st

import rag

st.set_page_config(page_title="Campus document assistant", page_icon="📘")
st.title("Campus document assistant")
st.caption(f"Runs fully on this laptop with {rag.MODEL}. It works with the Wi-Fi off.")


@st.cache_resource(show_spinner="Reading the document...")
def load():
    return rag.Assistant()


problem = rag.check_ollama()
if problem:
    st.error(problem)
    st.stop()

bot = load()
with st.form("ask"):
    question = st.text_input("Ask about the syllabus or regulations",
                             placeholder="What attendance do I need to sit the exam?")
    asked = st.form_submit_button("Ask")

if asked and question.strip():
    with st.spinner("Thinking on this laptop..."):
        result = bot.ask(question)
    if result["refused"]:
        st.warning(result["answer"])
    else:
        st.success(re.sub(r"\s*\[page[^\]]*\]", "", result["answer"]))
        src = result["source"]
        st.subheader(f"Source: PDF page {src['page']}")
        if src["course"]:
            st.caption(src["course"])
        st.text(src["text"])
    st.caption(f"{result['seconds']} seconds")
    with st.expander("All passages the model was given"):
        for p in result["passages"]:
            st.markdown(f"**PDF page {p['page']}** {p['course']}")
            st.text(p["text"])
