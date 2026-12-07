"""Test-only synthetic fixtures matching SecureShield Section 3.12 test data."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from ai.advisor.schemas import (
    InteractionRecord,
    PlanSummary,
    PremiumQuoteRequest,
    PremiumQuoteResult,
)
from ai.rag.schemas import (
    AudienceType,
    DocumentChunkRecord,
    IngestionResult,
    RetrievedChunk,
    TrustedPolicyContext,
)


def make_synthetic_pdf_bytes(pages_text: list[str]) -> bytes:
    """Build a minimal valid multi-page PDF byte stream readable by pypdf.PdfReader."""
    objects: list[bytes] = []

    # 1: Catalog, 2: Pages (placeholders filled below), 3: Font
    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    page_obj_nums = []
    font_obj_num = 3

    next_obj = 4
    page_objs: list[bytes] = []
    for text in pages_text:
        content_obj_num = next_obj
        page_obj_num = next_obj + 1
        next_obj += 2
        page_obj_nums.append(page_obj_num)

        escaped_lines = []
        y = 740
        for line in text.splitlines():
            safe_line = (
                line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            )
            escaped_lines.append(f"BT /F1 11 Tf 50 {y} Td ({safe_line}) Tj ET")
            y -= 16
        stream_data = "\n".join(escaped_lines).encode("latin-1", errors="replace")
        content_obj = (
            f"{content_obj_num} 0 obj\n<< /Length {len(stream_data)} >>\nstream\n".encode("ascii")
            + stream_data
            + b"\nendstream\nendobj\n"
        )
        page_obj = (
            f"{page_obj_num} 0 obj\n<< /Type /Page /Parent 2 0 R "
            f"/MediaBox [0 0 612 792] /Resources << /Font << /F1 {font_obj_num} 0 R >> >> "
            f"/Contents {content_obj_num} 0 R >>\nendobj\n"
        ).encode("ascii")
        page_objs.append(content_obj)
        page_objs.append(page_obj)

    kids = " ".join(f"{n} 0 R" for n in page_obj_nums)
    pages_obj = f"2 0 obj\n<< /Type /Pages /Kids [{kids}] /Count {len(page_obj_nums)} >>\nendobj\n".encode("ascii")
    font_obj = b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"

    all_objs = [objects[0], pages_obj, font_obj, *page_objs]
    header = b"%PDF-1.4\n"
    offsets = []
    body = bytearray(header)
    for obj in all_objs:
        offsets.append(len(body))
        body.extend(obj)

    xref_pos = len(body)
    body.extend(f"xref\n0 {len(all_objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        body.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    body.extend(
        f"trailer\n<< /Size {len(all_objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii")
    )
    return bytes(body)


def get_official_synthetic_plans() -> list[PlanSummary]:
    """Official Section 3.12 synthetic plan catalogue (test fixture only)."""
    return [
        PlanSummary(
            plan_id="OR-CB",
            plan_name="Care Basic",
            insurer="Orion Insurance",
            available_sum_insured=[500_000, 1_000_000, 2_000_000],
            room_rent_rule="Up to INR 5,000 a day",
            copay_pct=10.0,
            ped_waiting_months=36,
            restoration="None",
            maternity_cover="Not covered",
            maternity_covered=False,
            cashless_hospitals=6200,
            claim_settlement_ratio=94.0,
            is_active=True,
        ),
        PlanSummary(
            plan_id="OR-CP",
            plan_name="Care Plus",
            insurer="Orion Insurance",
            available_sum_insured=[500_000, 1_000_000, 2_000_000],
            room_rent_rule="Single private room",
            copay_pct=0.0,
            ped_waiting_months=36,
            restoration="Once a year",
            maternity_cover="Not covered",
            maternity_covered=False,
            cashless_hospitals=6200,
            claim_settlement_ratio=94.0,
            is_active=True,
        ),
        PlanSummary(
            plan_id="BG-FS",
            plan_name="Family Shield",
            insurer="Bluecrest General",
            available_sum_insured=[500_000, 1_000_000, 2_000_000],
            room_rent_rule="Any room",
            copay_pct=0.0,
            ped_waiting_months=24,
            restoration="Once a year",
            maternity_cover="Not covered",
            maternity_covered=False,
            cashless_hospitals=9800,
            claim_settlement_ratio=96.0,
            is_active=True,
        ),
        PlanSummary(
            plan_id="HL-PH",
            plan_name="Premier Health",
            insurer="Harbor Life",
            available_sum_insured=[1_000_000, 2_000_000],
            room_rent_rule="Any room",
            copay_pct=0.0,
            ped_waiting_months=12,
            restoration="Unlimited",
            maternity_cover="After 2 years, up to INR 50,000",
            maternity_covered=True,
            cashless_hospitals=11500,
            claim_settlement_ratio=97.0,
            is_active=True,
        ),
    ]


class FakeCatalogueRepo:
    """Test-only plan catalogue repository."""

    def __init__(self, plans: list[PlanSummary] | None = None) -> None:
        self._plans = plans if plans is not None else get_official_synthetic_plans()

    def list_active_plans(self, product_line: str = "health") -> list[PlanSummary]:
        return [p for p in self._plans if p.product_line == product_line]


class FakeRatingEngine:
    """Test-only deterministic implementation of Section 3.12 rating tables."""

    _BASE_TABLES = {
        "OR-CB": {500_000: 5600, 1_000_000: 8200, 2_000_000: 11400},
        "OR-CP": {500_000: 7400, 1_000_000: 10600, 2_000_000: 14800},
        "BG-FS": {500_000: 8300, 1_000_000: 11800, 2_000_000: 16500},
        "HL-PH": {1_000_000: 15400, 2_000_000: 21600},
    }

    @staticmethod
    def _family_factor(ages: list[int]) -> Decimal:
        adults = sum(1 for a in ages if a >= 18)
        children = sum(1 for a in ages if a < 18)
        if adults <= 1 and children == 0:
            return Decimal("1.00")
        if adults == 2 and children == 0:
            return Decimal("1.55")
        if adults == 2 and children == 1:
            return Decimal("1.65")
        return Decimal("1.75")

    @staticmethod
    def _age_factor(eldest: int) -> Decimal:
        if eldest <= 30:
            return Decimal("1.00")
        if eldest <= 35:
            return Decimal("1.10")
        if eldest <= 40:
            return Decimal("1.25")
        if eldest <= 45:
            return Decimal("1.45")
        return Decimal("1.75")

    def calculate_premium(self, request: PremiumQuoteRequest) -> PremiumQuoteResult:
        base = Decimal(self._BASE_TABLES[request.plan_id][request.cover_amount])
        fam = self._family_factor(request.member_ages)
        age = self._age_factor(max(request.member_ages))
        plan_premium = int(
            (base * fam * age).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        )
        return PremiumQuoteResult(
            plan_id=request.plan_id,
            sum_insured=request.cover_amount,
            base_premium=int(base),
            family_factor=float(fam),
            age_factor=float(age),
            plan_premium=plan_premium,
        )


class FakeInteractionRepo:
    """Test-only pseudonymous interaction repository."""

    def __init__(self, records: list[InteractionRecord] | None = None) -> None:
        self._records = records or []

    def list_interactions(
        self, product_line: str = "health"
    ) -> list[InteractionRecord]:
        return list(self._records)


class FakeDeterministicEmbeddingService:
    """Test-only deterministic 384-d keyword-projection embedder (no model download needed)."""

    _TOPIC_TERMS = [
        ("waiting", "period", "declared", "existing", "24", "36", "months", "30", "days"),
        ("cashless", "claim", "documents", "advice", "estimate", "discharge", "hospital"),
        ("cancel", "free-look", "refund", "proportionate", "risk"),
        ("premium", "calculated", "factor", "discount", "add-ons"),
        ("renewal", "grace", "portability", "expiry"),
        ("authority", "officer", "manager", "1,00,000", "approve"),
        ("singapore", "overseas", "international", "abroad"),
        ("room", "rent", "restoration", "consumables", "non-payable"),
    ]

    @property
    def dimension(self) -> int:
        return 384

    def _embed_one(self, text: str) -> list[float]:
        lower = text.lower()
        vec = [0.0] * 384
        for idx, terms in enumerate(self._TOPIC_TERMS):
            hits = sum(1.0 for term in terms if term in lower)
            vec[idx] = hits
        norm = sum(v * v for v in vec) ** 0.5
        if norm == 0.0:
            vec[383] = 1.0
            return vec
        return [v / norm for v in vec]

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._embed_one(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._embed_one(text)


class InMemoryVectorStore:
    """Test-only in-memory vector store implementing KnowledgeVectorStoreProtocol."""

    def __init__(self) -> None:
        self.chunks: list[DocumentChunkRecord] = []
        self._seen_hashes: set[tuple[str, str, str]] = set()

    def has_document_hash(
        self, document_id: str, version: str, content_hash: str
    ) -> bool:
        return (document_id, version, content_hash) in self._seen_hashes

    def upsert_document_chunks(
        self, chunks: list[DocumentChunkRecord]
    ) -> IngestionResult:
        first = chunks[0]
        key = (first.document_id, first.version, first.content_hash)
        if key in self._seen_hashes:
            return IngestionResult(
                document_id=first.document_id,
                version=first.version,
                content_hash=first.content_hash,
                chunks_created=0,
                skipped_duplicate=True,
                status="SKIPPED_DUPLICATE",
            )
        self._seen_hashes.add(key)
        self.chunks.extend(chunks)
        return IngestionResult(
            document_id=first.document_id,
            version=first.version,
            content_hash=first.content_hash,
            chunks_created=len(chunks),
            skipped_duplicate=False,
            status="INGESTED",
        )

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
        scored: list[RetrievedChunk] = []
        for ch in self.chunks:
            if product_line and ch.product_line != product_line:
                continue
            if audience == "CUSTOMER" and ch.audience != "CUSTOMER":
                continue
            if plan_id and ch.plan_id not in (None, plan_id):
                continue
            if version and ch.version != version:
                continue
            if doc_type and ch.doc_type != doc_type:
                continue
            if effective_on:
                if ch.effective_date > effective_on:
                    continue
                if ch.superseded_date and ch.superseded_date < effective_on:
                    continue

            dot = sum(a * b for a, b in zip(query_embedding, ch.embedding, strict=True))
            sim = max(0.0, min(1.0, float(dot)))
            scored.append(
                RetrievedChunk(
                    chunk_id=ch.chunk_id,
                    document_id=ch.document_id,
                    title=ch.title,
                    doc_type=ch.doc_type,
                    product_line=ch.product_line,
                    plan_id=ch.plan_id,
                    plan_name=ch.plan_name,
                    version=ch.version,
                    effective_date=ch.effective_date,
                    superseded_date=ch.superseded_date,
                    audience=ch.audience,
                    section=ch.section,
                    page_number=ch.page_number,
                    text=ch.text,
                    similarity_score=round(sim, 4),
                )
            )
        scored.sort(key=lambda r: r.similarity_score, reverse=True)
        return scored[:top_k]


class FakePolicyContextRepo:
    """Test-only policy ownership & wording version repository."""

    def __init__(self) -> None:
        self._policies = {
            "POL-HF-26-004581": TrustedPolicyContext(
                customer_id="cust-neha",
                role="CUSTOMER",
                policy_id="POL-HF-26-004581",
                plan_id="BG-FS",
                plan_name="Family Shield",
                policy_start_date=date(2026, 11, 26),
                wording_version="2026.1",
            ),
            "POL-HF-25-003108": TrustedPolicyContext(
                customer_id="cust-priya",
                role="CUSTOMER",
                policy_id="POL-HF-25-003108",
                plan_id="BG-FS",
                plan_name="Family Shield",
                policy_start_date=date(2025, 10, 22),
                wording_version="2025.2",
            ),
        }

    def get_policy_for_customer(
        self, customer_id: str, policy_id: str
    ) -> TrustedPolicyContext | None:
        policy = self._policies.get(policy_id)
        if policy is None or policy.customer_id != customer_id:
            return None
        return policy

    def resolve_wording_version(
        self, plan_id: str, effective_on: date
    ) -> str | None:
        if plan_id == "BG-FS":
            return "2026.1" if effective_on >= date(2026, 4, 1) else "2025.2"
        if plan_id == "OR-CP":
            return "2025.1"
        return None
