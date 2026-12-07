from __future__ import annotations

import streamlit as st

from utils.backend import ensure_repo_packages

ensure_repo_packages()

from ai.rag.answer_service import RAGService
from ai.rag.embedding_service import SentenceTransformerEmbeddingService
from ai.rag.schemas import RAGRequest
from app.repositories.rag_repository import (
    PostgresKnowledgeVectorStore,
    PostgresPolicyContextRepository,
)
from backend.services.policy_service import list_customer_policies
from components.sidebar import render_sidebar
from utils.session import initialize_session, is_authenticated

initialize_session()
render_sidebar()

st.title("📚 Ask SecureShield — Policy Knowledge Assistant")
st.write(
    "Ask questions about approved, versioned policy documents stored in PostgreSQL/pgvector. "
    "Answers are strictly grounded in retrieved passages with citations."
)


@st.cache_resource
def _get_rag_service() -> RAGService:
    return RAGService(
        vector_store=PostgresKnowledgeVectorStore(),
        embedding_service=SentenceTransformerEmbeddingService(),
        policy_repo=PostgresPolicyContextRepository(),
    )


selected_policy_id = None
selected_plan = None

if is_authenticated() and st.session_state.get("customer_id"):
    policies = list_customer_policies(st.session_state["customer_id"])
    if policies:
        options = ["Prospective buyer (current wording)"] + [
            f"{p['policy_number']} (Started {p['start_date']})" for p in policies
        ]
        choice = st.selectbox("Policy Context", options=options)
        if choice != options[0]:
            idx = options.index(choice) - 1
            selected_policy_id = policies[idx]["policy_number"]
else:
    selected_plan = st.selectbox(
        "Plan Context (Prospective Buyer)",
        options=["Family Shield", "Care Plus", "Care Basic", "Premier Health", "All General Docs"],
    )
    if selected_plan == "All General Docs":
        selected_plan = None

with st.form("rag_form"):
    question = st.text_input(
        "Ask a question about waiting periods, claims, cancellation, or coverage",
        value="What is the waiting period for existing conditions on my plan?",
    )
    ask_btn = st.form_submit_button("Ask Assistant", type="primary", use_container_width=True)

if ask_btn and question.strip():
    with st.spinner("Searching approved policy wording in pgvector..."):
        try:
            service = _get_rag_service()
            res = service.answer_policy_question(
                RAGRequest(
                    question=question.strip(),
                    authenticated_customer_id=st.session_state.get("customer_id"),
                    authenticated_role="CUSTOMER",
                    policy_id=selected_policy_id,
                    selected_plan_id=selected_plan,
                    selected_plan_name=selected_plan,
                )
            )
            st.session_state["rag_last_response"] = res.model_dump(mode="json")
        except Exception as exc:
            st.error(f"Policy Assistant error: {exc}")

rag_data = st.session_state.get("rag_last_response")
if rag_data:
    st.divider()
    conf = rag_data["confidence"]
    if conf == "HIGH":
        st.success(f"Confidence: **HIGH** | Version: `{rag_data.get('resolvedVersion')}`")
    elif conf == "MEDIUM":
        st.warning(f"Confidence: **MEDIUM** (Follow-up recommended) | Version: `{rag_data.get('resolvedVersion')}`")
    else:
        st.info(f"Confidence: **LOW** (Follow-up required) | Version: `{rag_data.get('resolvedVersion')}`")

    st.write(rag_data["answer"])

    if rag_data.get("sources"):
        st.markdown("### Sources")
        for src in rag_data["sources"]:
            score_txt = f" | score={src['similarityScore']:.3f}" if src.get("similarityScore") is not None else ""
            st.write(
                f"- **{src['document']}** — Section: *{src['section']}* (Version `{src['version']}`{score_txt})"
            )
    elif rag_data.get("abstained"):
        st.caption("No supporting passages above the similarity threshold were found; contact SecureShield customer care.")
