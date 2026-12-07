"""PostgreSQL/pgvector repository adapters for AI-B RAG ingestion & retrieval."""

from __future__ import annotations

import uuid
from datetime import date

from sqlalchemy import and_, or_, select

from ai.rag.schemas import (
    AudienceType,
    DocumentChunkRecord,
    IngestionResult,
    RetrievedChunk,
    TrustedPolicyContext,
)
from ai.rag.vector_store_adapter import cosine_distance_to_similarity
from app.db.database import SessionLocal
from app.models.insurance_plan import InsurancePlan
from app.models.policy import Policy
from app.models.policy_chunk import PolicyChunk
from app.models.policy_document_metadata import PolicyDocumentMetadata
from app.models.proposal import Proposal

_HASH_PREFIX = "sha256:"


def _normalize_plan_filter(plan_id_or_name: str | None) -> str | None:
    if not plan_id_or_name:
        return None
    mapping = {
        "BG-FS": "Family Shield",
        "OR-CP": "Care Plus",
        "OR-CB": "Care Basic",
        "HL-PH": "Premier Health",
    }
    return mapping.get(plan_id_or_name, plan_id_or_name)


class PostgresKnowledgeVectorStore:
    """Implements `KnowledgeVectorStoreProtocol` on Person 2's pgvector tables."""

    def has_document_hash(
        self, document_id: str, version: str, content_hash: str
    ) -> bool:
        db = SessionLocal()
        try:
            tag = f"{_HASH_PREFIX}{content_hash}"
            row = db.scalar(
                select(PolicyDocumentMetadata).where(
                    PolicyDocumentMetadata.version == version,
                    PolicyDocumentMetadata.description == tag,
                )
            )
            return row is not None
        finally:
            db.close()

    def upsert_document_chunks(
        self, chunks: list[DocumentChunkRecord]
    ) -> IngestionResult:
        if not chunks:
            raise ValueError("Cannot upsert empty chunk list.")
        first = chunks[0]
        tag = f"{_HASH_PREFIX}{first.content_hash}"
        db = SessionLocal()
        try:
            existing = db.scalar(
                select(PolicyDocumentMetadata).where(
                    PolicyDocumentMetadata.title == first.title,
                    PolicyDocumentMetadata.version == first.version,
                )
            )
            if existing is not None:
                if existing.description == tag:
                    return IngestionResult(
                        document_id=first.document_id,
                        version=first.version,
                        content_hash=first.content_hash,
                        chunks_created=0,
                        skipped_duplicate=True,
                        status="SKIPPED_DUPLICATE",
                    )
                # Content changed for same title+version: replace chunks non-destructively
                existing.description = tag
                existing.effective_date = first.effective_date
                existing.superseded_date = first.superseded_date
                existing.audience = first.audience
                existing.plan_name = first.plan_name or _normalize_plan_filter(first.plan_id)
                old_chunks = list(
                    db.scalars(
                        select(PolicyChunk).where(PolicyChunk.document_id == existing.id)
                    ).all()
                )
                for oc in old_chunks:
                    db.delete(oc)
                db.flush()
                doc_row = existing
            else:
                doc_row = PolicyDocumentMetadata(
                    title=first.title,
                    document_type=first.doc_type,
                    product_line=first.product_line,
                    plan_name=first.plan_name or _normalize_plan_filter(first.plan_id),
                    version=first.version,
                    effective_date=first.effective_date,
                    superseded_date=first.superseded_date,
                    audience=first.audience,
                    source_file_path=first.source_file or first.document_id,
                    description=tag,
                )
                db.add(doc_row)
                db.flush()

            for ch in chunks:
                section_label = (
                    f"{ch.section} (p.{ch.page_number})"
                    if ch.page_number is not None
                    else ch.section
                )
                db.add(
                    PolicyChunk(
                        document_id=doc_row.id,
                        chunk_index=ch.chunk_index,
                        section_title=section_label,
                        chunk_text=ch.text,
                        embedding=ch.embedding,
                    )
                )

            db.commit()
            return IngestionResult(
                document_id=str(doc_row.id),
                version=first.version,
                content_hash=first.content_hash,
                chunks_created=len(chunks),
                skipped_duplicate=False,
                status="INGESTED",
            )
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def search_chunks(
        self,
        query_embedding: list[float],
        *,
        top_k: int,
        product_line: str | None = None,
        plan_id: str | None = None,
        version: str | None = None,
        audience: AudienceType = "CUSTOMER",
        doc_type: str | None = None,
        effective_on: date | None = None,
    ) -> list[RetrievedChunk]:
        db = SessionLocal()
        try:
            distance_expr = PolicyChunk.embedding.cosine_distance(query_embedding)
            filters = [PolicyChunk.embedding.is_not(None)]

            if product_line:
                filters.append(PolicyDocumentMetadata.product_line == product_line)
            if audience == "CUSTOMER":
                filters.append(PolicyDocumentMetadata.audience == "CUSTOMER")
            if doc_type:
                filters.append(PolicyDocumentMetadata.document_type == doc_type)

            norm_plan = _normalize_plan_filter(plan_id)
            if norm_plan:
                filters.append(
                    or_(
                        PolicyDocumentMetadata.plan_name.is_(None),
                        PolicyDocumentMetadata.plan_name == norm_plan,
                    )
                )

            if version:
                filters.append(
                    or_(
                        PolicyDocumentMetadata.plan_name.is_(None),
                        PolicyDocumentMetadata.version == version,
                    )
                )
            elif effective_on:
                filters.append(PolicyDocumentMetadata.effective_date <= effective_on)
                filters.append(
                    or_(
                        PolicyDocumentMetadata.superseded_date.is_(None),
                        PolicyDocumentMetadata.superseded_date >= effective_on,
                    )
                )

            stmt = (
                select(PolicyChunk, PolicyDocumentMetadata, distance_expr.label("distance"))
                .join(
                    PolicyDocumentMetadata,
                    PolicyChunk.document_id == PolicyDocumentMetadata.id,
                )
                .where(and_(*filters))
                .order_by(distance_expr.asc())
                .limit(top_k)
            )
            rows = db.execute(stmt).all()

            results: list[RetrievedChunk] = []
            for chunk, meta, dist in rows:
                section = chunk.section_title or meta.title
                page_no = None
                if " (p." in section and section.endswith(")"):
                    base_sec, _, p_tail = section.rpartition(" (p.")
                    try:
                        page_no = int(p_tail[:-1])
                        section = base_sec
                    except ValueError:
                        pass

                results.append(
                    RetrievedChunk(
                        chunk_id=str(chunk.id),
                        document_id=str(meta.id),
                        title=meta.title,
                        doc_type=meta.document_type,
                        product_line=meta.product_line,
                        plan_id=meta.plan_name,
                        plan_name=meta.plan_name,
                        version=meta.version,
                        effective_date=meta.effective_date,
                        superseded_date=meta.superseded_date,
                        audience="STAFF" if meta.audience.upper() == "STAFF" else "CUSTOMER",
                        section=section,
                        page_number=page_no,
                        text=chunk.chunk_text,
                        similarity_score=cosine_distance_to_similarity(float(dist)),
                    )
                )
            return results
        finally:
            db.close()


class PostgresPolicyContextRepository:
    """Implements `PolicyContextRepositoryProtocol` against PostgreSQL policy tables."""

    def get_policy_for_customer(
        self, customer_id: str, policy_id: str
    ) -> TrustedPolicyContext | None:
        db = SessionLocal()
        try:
            cust_uuid = uuid.UUID(customer_id)
            pol: Policy | None = None
            try:
                pol_uuid = uuid.UUID(policy_id)
                pol = db.scalar(
                    select(Policy).where(
                        Policy.id == pol_uuid,
                        Policy.customer_id == cust_uuid,
                    )
                )
            except ValueError:
                pol = db.scalar(
                    select(Policy).where(
                        Policy.policy_number == policy_id,
                        Policy.customer_id == cust_uuid,
                    )
                )

            if pol is None:
                return None

            plan_name = None
            proposal = db.scalar(select(Proposal).where(Proposal.id == pol.proposal_id))
            if proposal is not None:
                plan = db.scalar(
                    select(InsurancePlan).where(InsurancePlan.id == proposal.plan_id)
                )
                if plan is not None:
                    plan_name = plan.plan_name

            version = self.resolve_wording_version(plan_name or "", pol.start_date)
            return TrustedPolicyContext(
                customer_id=str(pol.customer_id),
                role="CUSTOMER",
                policy_id=pol.policy_number,
                plan_id=plan_name,
                plan_name=plan_name,
                policy_start_date=pol.start_date,
                wording_version=version,
            )
        except Exception:
            return None
        finally:
            db.close()

    def resolve_wording_version(
        self, plan_id: str, effective_on: date
    ) -> str | None:
        norm_plan = _normalize_plan_filter(plan_id)
        if not norm_plan:
            return None
        db = SessionLocal()
        try:
            stmt = (
                select(PolicyDocumentMetadata)
                .where(
                    PolicyDocumentMetadata.plan_name == norm_plan,
                    PolicyDocumentMetadata.document_type == "Policy wording",
                    PolicyDocumentMetadata.effective_date <= effective_on,
                    or_(
                        PolicyDocumentMetadata.superseded_date.is_(None),
                        PolicyDocumentMetadata.superseded_date >= effective_on,
                    ),
                )
                .order_by(PolicyDocumentMetadata.effective_date.desc())
            )
            doc = db.scalar(stmt)
            return doc.version if doc else None
        finally:
            db.close()
