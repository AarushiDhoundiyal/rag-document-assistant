import streamlit as st

from frontend.api_client import API, APIError, connect
from frontend.components import history, open_chat, plain, sidebar, welcome

st.set_page_config(page_title="Chat with Your Documents", page_icon=":material/auto_stories:",
                   layout="centered", initial_sidebar_state="expanded")


def run(api: API) -> None:
    state = st.session_state
    for key, default in dict(active=None, scope=0, confirm=None, pending=None, diagnostics={}).items():
        state.setdefault(key, default)
    try:
        documents, chats = api.library()
    except APIError as exc:
        st.sidebar.subheader("Chat with Your Documents")
        st.sidebar.badge("Backend offline", color="red")
        st.title("Library unavailable")
        st.error(plain(str(exc)))
        st.button("Reconnect", icon=":material/refresh:")
        state.pending = None
        return

    current = next((chat for chat in chats if chat["id"] == state.active), None)
    if state.active and not current:
        open_chat()
        state.pending = None
        st.warning("This conversation was deleted. Start a new one to continue.")
    busy = state.pending is not None
    selected, developer = sidebar(api, documents, chats, current, busy)
    try:
        messages = api.messages(state.active) if current else []
    except APIError as exc:
        st.error(plain(str(exc)))
        state.pending = None
        return

    if current:
        st.subheader(plain(current["title"]), anchor=False)
    if documents:
        with st.container(horizontal=True, vertical_alignment="center"):
            n = len(selected)
            st.badge(f"{n} selected", color="primary", icon=":material/library_books:")
            st.caption(" · ".join(plain(doc["filename"]) for doc in selected) or "No documents selected")
    if not selected and documents:
        if current and current["restricted"] and not current["document_ids"]:
            st.warning("The selected PDFs were deleted. Start a new conversation to choose other files.")
        else:
            st.info("Select a document in the sidebar to ask a question.")
    if messages:
        history(messages, developer)
    suggestion = None
    if not messages and not busy:
        suggestion = welcome(bool(selected))
    if error := state.pop("error", None):
        st.error(plain(error))
    prompt = st.chat_input("Ask about your selected PDFs…" if selected else "Select a PDF to begin",
                           max_chars=4096, disabled=busy or not selected, key="question")

    if busy:
        # Consume before network I/O. Widget reruns must never retry a POST.
        question, conversation, ids = state.pending
        state.pending = None
        with st.chat_message("user", avatar=":material/person:"):
            st.text(question)
        try:
            with st.spinner("Reading passages and generating a local answer…", show_time=True):
                result = api.ask(question, conversation, ids)
            open_chat(result["conversation_id"])
            state.diagnostics[(state.active, result["assistant_message_id"])] = result
            if len(state.diagnostics) > 30:
                state.diagnostics.pop(next(iter(state.diagnostics)))
        except APIError as exc:
            state.error = str(exc)
        st.rerun()
    elif selected and (prompt or suggestion):
        question = (prompt or suggestion).strip()
        if question:
            state.pending = (question, state.active, [doc["id"] for doc in selected])
            st.rerun()


with connect() as http:
    run(API(http))
