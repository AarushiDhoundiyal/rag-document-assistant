import re

import streamlit as st

from frontend.api_client import API, APIError


def plain(text: str) -> str:
    """Escape Markdown in dynamic widget labels, including image and link syntax."""
    return re.sub(r"([\\`*_{}\[\]()<>#!|~:$])", r"\\\1", text.replace("\n", " "))


def open_chat(identifier: str | None = None) -> None:
    st.session_state.active = identifier
    st.session_state.scope += 1
    st.session_state.confirm = None


def delete_control(collection: str, item: dict, busy: bool) -> None:
    name = item.get("filename") or item.get("title")
    key = item["id"]
    if st.button("", icon=":material/delete_outline:", key=f"remove-{key}",
                 help="Delete " + plain(name), type="tertiary", disabled=busy):
        st.session_state.confirm = (collection, key)
        st.rerun()


def confirmation(api: API, collection: str, item: dict, busy: bool) -> None:
    if st.session_state.confirm != (collection, item["id"]):
        return
    with st.container(border=True):
        if collection == "documents":
            st.caption("Delete this PDF and its index entries? Saved citations will keep excerpts.")
        else:
            st.caption("Delete this conversation and its saved citations?")
        yes, no = st.columns(2)
        if no.button("Cancel", disabled=busy, width="stretch"):
            st.session_state.confirm = None
            st.rerun()
        if yes.button("Delete", disabled=busy, type="primary", width="stretch"):
            try:
                api.delete(collection, item["id"])
            except APIError as exc:
                if exc.status != 404:
                    st.error(plain(str(exc)))
                    return
            if item["id"] == st.session_state.active:
                open_chat()
            st.session_state.confirm = None
            st.session_state.diagnostics.clear()
            st.rerun()


def uploader(api: API, busy: bool) -> None:
    with st.form("uploads", clear_on_submit=True, border=False):
        files = st.file_uploader("Add PDFs", type=["pdf"], accept_multiple_files=True,
                                 max_upload_size=20, disabled=busy, label_visibility="collapsed")
        send = st.form_submit_button("Process PDFs", icon=":material/upload_file:",
                                     disabled=busy, width="stretch")
    if send:
        if not files:
            st.caption("Choose one or more PDFs first.")
            return
        notices = []
        progress = st.progress(0)
        for i, file in enumerate(files, 1):
            progress.progress((i - 1) / len(files), text=f"Indexing PDF {i} of {len(files)}…")
            try:
                api.upload(file.name, file.getvalue())
                notices.append((True, f"{file.name} is ready."))
            except APIError as exc:
                notices.append((False, f"{file.name} · {exc}"))
        st.session_state.notices = notices
        st.rerun()
    for ok, message in st.session_state.pop("notices", []):
        (st.success if ok else st.error)(plain(message))


def sidebar(api: API, documents: list[dict], chats: list[dict], current: dict | None,
            busy: bool) -> tuple[list[dict], bool]:
    with st.sidebar:
        st.subheader("Chat with Your Documents", anchor=False)
        st.button("New conversation", icon=":material/add:", type="primary", width="stretch",
                  on_click=open_chat, disabled=busy)
        st.markdown("**Document library**")
        uploader(api, busy)
        restricted = current and current["restricted"]
        selected = []
        if restricted:
            st.caption("Start a new conversation to expand this selection.")
        for doc in documents:
            allowed = not restricted or doc["id"] in current["document_ids"]
            left, right = st.columns([5, 1], vertical_alignment="center")
            count = doc["page_count"]
            label = f"{plain(doc['filename'])} · {count} {'page' if count == 1 else 'pages'}"
            if left.checkbox(label, value=bool(allowed), disabled=busy or not allowed,
                             key=f"scope-{st.session_state.scope}-{doc['id']}") and allowed:
                selected.append(doc)
            with right:
                delete_control("documents", doc, busy)
            confirmation(api, "documents", doc, busy)
        st.divider()
        st.markdown("**Conversations**")
        if not chats:
            st.caption("Your chats will appear here.")
        for chat in chats:
            left, right = st.columns([5, 1], vertical_alignment="center")
            active = chat["id"] == st.session_state.active
            left.button(plain(chat["title"][:52]), key="chat-" + chat["id"], disabled=busy,
                        type="secondary" if active else "tertiary", width="stretch",
                        icon=":material/forum:" if active else ":material/chat_bubble_outline:",
                        on_click=open_chat, args=(chat["id"],))
            with right:
                delete_control("conversations", chat, busy)
            confirmation(api, "conversations", chat, busy)
        st.divider()
        developer = st.toggle("Developer mode", disabled=busy)
        with st.container(horizontal=True, vertical_alignment="center"):
            st.badge("Backend connected", color="green", icon=":material/check_circle:")
            st.button("Refresh", type="tertiary", icon=":material/refresh:", disabled=busy)
        return selected, developer


def sources(citations: list[dict]) -> None:
    for ref in citations:
        label = f"[{ref['label']}]  {ref['filename']}  ·  Page {ref['page_number']}"
        with st.expander(plain(label), icon=":material/article:"):
            if ref.get("source_deleted"):
                st.caption("Original PDF deleted · Saved excerpt")
            st.text(ref["text"])


def diagnostics(question: dict, message: dict) -> None:
    with st.expander("Retrieval details", icon=":material/data_object:"):
        st.caption("Original question")
        st.text(question["content"])
        st.caption("Retrieval query")
        st.text(question["retrieval_query"])
        data = st.session_state.diagnostics.get((st.session_state.active, message["id"]))
        if data:
            if data["model_name"]:
                st.caption("Generation model")
                st.text(data["model_name"])
            cols = st.columns(3)
            for col, key in zip(cols, ("retrieval", "generation", "total")):
                col.metric(key.title(), f"{data[key + '_ms']:,.0f} ms")
            st.caption(f"{data['retrieved_chunk_count']} retrieved · {len(data['sources'])} supplied to the model")
            rows = data["sources"]
        else:
            st.caption("Saved citations only. Live timing and retrieval details are unavailable.")
            rows = message["citations"]
        for ref in rows:
            st.caption(f"{ref['label']} · Similarity {ref['score']:.4f} · Page {ref['page_number']}")
            st.text(f"Document {ref['document_id']}\nChunk {ref['chunk_id']}")
            st.text(ref["text"])


def history(messages: list[dict], developer: bool) -> None:
    previous = None
    for message in messages:
        user = message["role"] == "user"
        with st.chat_message(message["role"], avatar=":material/person:" if user else ":material/auto_stories:"):
            st.text(message["content"])
            if user:
                previous = message
            else:
                sources(message["citations"])
                if developer and previous:
                    diagnostics(previous, message)


def welcome(ready: bool) -> str | None:
    st.space("medium")
    st.title("Ask your documents", anchor=False)
    if not ready:
        st.write("Add a text-based PDF in the sidebar, choose **Process PDFs**, then ask your first question.")
        library, evidence = st.columns(2)
        with library.container(border=True):
            st.markdown(":primary[:material/library_books:]  **Choose your sources**")
            st.caption("Focus on one PDF or select several to compare their contents.")
        with evidence.container(border=True):
            st.markdown(":primary[:material/bookmarks:]  **Check the evidence**")
            st.caption("Expand a citation to see the exact excerpt, filename and page number.")
        return None
    st.write("Ask a question or start with a suggestion. Expand a citation to read the original passage.")
    prompts = [
        ("summarize", "Summarize the main ideas."),
        ("lightbulb", "Which key concepts should I understand?"),
        ("fact_check", "What examples support the main argument?"),
    ]
    for icon, question in prompts:
        if st.button(question, icon=f":material/{icon}:", width="stretch"):
            return question
    return None
