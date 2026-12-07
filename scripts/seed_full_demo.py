"""Idempotent full SecureShield demo seeding (PlanBenefits, demo policies, CF interactions, & RAG KB)."""

from __future__ import annotations

import secrets
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from sqlalchemy import select

from ai.rag.embedding_service import SentenceTransformerEmbeddingService
from ai.rag.ingestion import IngestionService
from ai.rag.schemas import PolicyDocumentMetadata as RAGDocMeta
from app.db.database import SessionLocal
from app.models.ai_interaction_log import AIInteractionLog
from app.models.customer import Customer
from app.models.family_member import FamilyMember
from app.models.insurance_plan import InsurancePlan
from app.models.kyc_detail import KYCDetail
from app.models.payment import Payment
from app.models.plan_benefit import PlanBenefit
from app.models.policy import Policy
from app.models.policy_member import PolicyMember
from app.models.proposal import Proposal
from app.models.quote import Quote
from app.repositories.rag_repository import PostgresKnowledgeVectorStore
from scripts.seed_data import seed_database as seed_base_plans

PLAN_BENEFITS: dict[str, list[tuple[str, str, int | None]]] = {
    "Care Basic": [
        ("insurer", "Orion Insurance", None),
        ("room_rent", "Up to INR 5,000 a day", None),
        ("copay_pct", "10%", None),
        ("ped_waiting", "3 years", 36),
        ("restoration", "None", None),
        ("maternity", "Not covered", None),
        ("cashless_hospitals", "6,200", None),
        ("claim_settlement_ratio", "94%", None),
    ],
    "Care Plus": [
        ("insurer", "Orion Insurance", None),
        ("room_rent", "Single private room", None),
        ("copay_pct", "0%", None),
        ("ped_waiting", "3 years", 36),
        ("restoration", "Once a year", None),
        ("maternity", "Not covered", None),
        ("cashless_hospitals", "6,200", None),
        ("claim_settlement_ratio", "94%", None),
    ],
    "Family Shield": [
        ("insurer", "Bluecrest General", None),
        ("room_rent", "Any room", None),
        ("copay_pct", "0%", None),
        ("ped_waiting", "2 years", 24),
        ("restoration", "Once a year", None),
        ("maternity", "Not covered", None),
        ("cashless_hospitals", "9,800", None),
        ("claim_settlement_ratio", "96%", None),
    ],
    "Premier Health": [
        ("insurer", "Harbor Life", None),
        ("room_rent", "Any room", None),
        ("copay_pct", "0%", None),
        ("ped_waiting", "1 year", 12),
        ("restoration", "Unlimited", None),
        ("maternity", "After 2 years, up to INR 50,000", None),
        ("cashless_hospitals", "11,500", None),
        ("claim_settlement_ratio", "97%", None),
    ],
}


def seed_plan_benefits() -> None:
    db = SessionLocal()
    try:
        for plan_name, items in PLAN_BENEFITS.items():
            plan = db.scalar(select(InsurancePlan).where(InsurancePlan.plan_name == plan_name))
            if plan is None:
                continue
            for b_name, b_val, wait_m in items:
                existing = db.scalar(
                    select(PlanBenefit).where(
                        PlanBenefit.plan_id == plan.id,
                        PlanBenefit.benefit_name == b_name,
                    )
                )
                if existing is None:
                    db.add(
                        PlanBenefit(
                            plan_id=plan.id,
                            benefit_name=b_name,
                            benefit_value=b_val,
                            waiting_period_months=wait_m,
                        )
                    )
                else:
                    existing.benefit_value = b_val
                    existing.waiting_period_months = wait_m
        db.commit()
        print("Seeded plan_benefits for all 4 plans.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def _ensure_customer(db, *, email: str, full_name: str, phone: str, masked_pan: str) -> Customer:
    cust = db.scalar(select(Customer).where(Customer.email == email))
    if cust is None:
        cust = Customer(
            full_name=full_name,
            email=email,
            phone=phone,
            kyc_status="VERIFIED",
        )
        db.add(cust)
        db.flush()
        db.add(
            KYCDetail(
                customer_id=cust.id,
                verification_type="PAN",
                verification_reference=masked_pan,
                verification_status="VERIFIED",
                verified_at=datetime.now(timezone.utc),
            )
        )
    return cust


def _ensure_policy(
    db,
    *,
    customer: Customer,
    plan: InsurancePlan,
    policy_number: str,
    start_date: date,
    sum_insured: int,
    premium_amount: int,
    members: list[tuple[str, str, date]],
) -> None:
    if db.scalar(select(Policy).where(Policy.policy_number == policy_number)) is not None:
        return

    quote = Quote(
        customer_id=customer.id,
        plan_id=plan.id,
        sum_insured=Decimal(sum_insured),
        pincode="411013",
        base_premium=Decimal(premium_amount),
        discount_amount=Decimal("0.00"),
        addon_amount=Decimal("0.00"),
        tax_amount=Decimal("0.00"),
        total_premium=Decimal(premium_amount),
        status="CONVERTED",
    )
    db.add(quote)
    db.flush()

    prop = Proposal(
        proposal_number=f"PROP-SEED-{secrets.randbelow(90000) + 10000}",
        customer_id=customer.id,
        quote_id=quote.id,
        plan_id=plan.id,
        sum_insured=Decimal(sum_insured),
        status="ISSUED",
        underwriting_status="ACCEPTED",
        submitted_at=datetime.now(timezone.utc),
    )
    db.add(prop)
    db.flush()

    pay = Payment(
        proposal_id=prop.id,
        payment_reference=f"PAY-SEED-{secrets.token_hex(4).upper()}",
        amount=Decimal(premium_amount),
        payment_method="UPI",
        status="SUCCEEDED",
        idempotency_key=f"seed-{policy_number}",
        transaction_id=f"TXN-SEED-{secrets.token_hex(4).upper()}",
        paid_at=datetime.now(timezone.utc),
    )
    db.add(pay)
    db.flush()

    pol = Policy(
        policy_number=policy_number,
        customer_id=customer.id,
        proposal_id=prop.id,
        payment_id=pay.id,
        sum_insured=Decimal(sum_insured),
        premium_amount=Decimal(premium_amount),
        status="ACTIVE",
        start_date=start_date,
        end_date=start_date + timedelta(days=364),
        free_look_end_date=start_date + timedelta(days=29),
    )
    db.add(pol)
    db.flush()

    for m_name, rel, dob in members:
        db.add(
            PolicyMember(
                policy_id=pol.id,
                full_name=m_name,
                relationship=rel,
                date_of_birth=dob,
                member_status="ACTIVE",
            )
        )


def seed_demo_customers_policies_and_interactions() -> None:
    db = SessionLocal()
    try:
        care_plus = db.scalar(select(InsurancePlan).where(InsurancePlan.plan_name == "Care Plus"))
        family_shield = db.scalar(select(InsurancePlan).where(InsurancePlan.plan_name == "Family Shield"))
        if care_plus is None or family_shield is None:
            raise RuntimeError("Base plans must be seeded before demo customers.")

        neha = _ensure_customer(
            db,
            email="neha.kulkarni@example.com",
            full_name="Neha Kulkarni",
            phone="9876543210",
            masked_pan="ABCDE****F",
        )
        priya = _ensure_customer(
            db,
            email="priya.nair@example.com",
            full_name="Priya Nair",
            phone="9876501234",
            masked_pan="PQRSX****K",
        )

        # Family members for Neha if missing
        if db.scalar(select(FamilyMember).where(FamilyMember.customer_id == neha.id)) is None:
            db.add_all(
                [
                    FamilyMember(customer_id=neha.id, full_name="Neha Kulkarni", relationship="self", date_of_birth=date(1991, 3, 14)),
                    FamilyMember(customer_id=neha.id, full_name="Aditya Kulkarni", relationship="spouse", date_of_birth=date(1993, 5, 10)),
                    FamilyMember(customer_id=neha.id, full_name="Aarav Kulkarni", relationship="child", date_of_birth=date(2020, 6, 20)),
                ]
            )

        # Neha's existing Care Plus policy POL-HF-25-001207 and Family Shield POL-HF-26-004581 (2026.1)
        _ensure_policy(
            db,
            customer=neha,
            plan=care_plus,
            policy_number="POL-HF-25-001207",
            start_date=date(2026, 1, 14),
            sum_insured=1_000_000,
            premium_amount=10600,
            members=[("Neha Kulkarni", "self", date(1991, 3, 14))],
        )
        _ensure_policy(
            db,
            customer=neha,
            plan=family_shield,
            policy_number="POL-HF-26-004581",
            start_date=date(2026, 11, 26),
            sum_insured=1_000_000,
            premium_amount=23296,
            members=[
                ("Neha Kulkarni", "self", date(1991, 3, 14)),
                ("Aditya Kulkarni", "spouse", date(1993, 5, 10)),
                ("Aarav Kulkarni", "child", date(2020, 6, 20)),
            ],
        )

        # Priya's Family Shield policy POL-HF-25-003108 started 22 Oct 2025 -> wording 2025.2
        _ensure_policy(
            db,
            customer=priya,
            plan=family_shield,
            policy_number="POL-HF-25-003108",
            start_date=date(2025, 10, 22),
            sum_insured=1_000_000,
            premium_amount=21417,
            members=[("Priya Nair", "self", date(1990, 8, 12))],
        )

        # Seed pseudonymous CF interaction events if none exist
        existing_cf = db.scalar(
            select(AIInteractionLog).where(AIInteractionLog.ai_module == "PLAN_INTERACTION")
        )
        if existing_cf is None:
            cf_events = [
                (neha.id, f"pseudo:{neha.id}|plan:Family Shield|event:viewed|weight:1.0"),
                (neha.id, f"pseudo:{neha.id}|plan:Family Shield|event:compared|weight:2.0"),
                (neha.id, f"pseudo:{neha.id}|plan:Care Plus|event:shortlisted|weight:3.0"),
                (priya.id, f"pseudo:{priya.id}|plan:Family Shield|event:quote_saved|weight:4.0"),
                (priya.id, f"pseudo:{priya.id}|plan:Care Plus|event:shortlisted|weight:3.0"),
                (None, "pseudo:peer-demo-1|plan:Family Shield|event:quote_saved|weight:4.0"),
                (None, "pseudo:peer-demo-1|plan:Care Plus|event:viewed|weight:1.0"),
                (None, "pseudo:peer-demo-2|plan:Premier Health|event:compared|weight:2.0"),
            ]
            for cid, payload in cf_events:
                db.add(
                    AIInteractionLog(
                        customer_id=cid,
                        ai_module="PLAN_INTERACTION",
                        user_query=payload,
                        ai_response=None,
                        status="RECORDED",
                    )
                )

        db.commit()
        print("Seeded demo customers (Neha, Priya), policies, and CF interactions.")
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def seed_knowledge_base() -> None:
    kb_dir = REPO_ROOT / "knowledge_base"
    docs = [
        (
            kb_dir / "family_shield_2026_1.md",
            RAGDocMeta(
                document_id="kb-fs-2026-1",
                title="Family Shield Policy Wording",
                doc_type="Policy wording",
                product_line="health",
                plan_id="Family Shield",
                plan_name="Family Shield",
                version="2026.1",
                effective_date=date(2026, 4, 1),
                audience="CUSTOMER",
            ),
        ),
        (
            kb_dir / "family_shield_2025_2.md",
            RAGDocMeta(
                document_id="kb-fs-2025-2",
                title="Family Shield Policy Wording",
                doc_type="Policy wording",
                product_line="health",
                plan_id="Family Shield",
                plan_name="Family Shield",
                version="2025.2",
                effective_date=date(2025, 4, 1),
                superseded_date=date(2026, 3, 31),
                status="SUPERSEDED",
                audience="CUSTOMER",
            ),
        ),
        (
            kb_dir / "care_plus_2025_1.md",
            RAGDocMeta(
                document_id="kb-cp-2025-1",
                title="Care Plus Policy Wording",
                doc_type="Policy wording",
                product_line="health",
                plan_id="Care Plus",
                plan_name="Care Plus",
                version="2025.1",
                effective_date=date(2025, 1, 1),
                audience="CUSTOMER",
            ),
        ),
        (
            kb_dir / "care_basic_2025_1.md",
            RAGDocMeta(
                document_id="kb-cb-2025-1",
                title="Care Basic Policy Wording",
                doc_type="Policy wording",
                product_line="health",
                plan_id="Care Basic",
                plan_name="Care Basic",
                version="2025.1",
                effective_date=date(2025, 1, 1),
                audience="CUSTOMER",
            ),
        ),
        (
            kb_dir / "premier_health_2026_1.md",
            RAGDocMeta(
                document_id="kb-ph-2026-1",
                title="Premier Health Policy Wording",
                doc_type="Policy wording",
                product_line="health",
                plan_id="Premier Health",
                plan_name="Premier Health",
                version="2026.1",
                effective_date=date(2026, 1, 1),
                audience="CUSTOMER",
            ),
        ),
        (
            kb_dir / "how_premiums_are_calculated.md",
            RAGDocMeta(
                document_id="kb-premium-guide-2026-1",
                title="How Premiums Are Calculated",
                doc_type="Guide",
                product_line="health",
                plan_id=None,
                plan_name=None,
                version="2026.1",
                effective_date=date(2026, 1, 1),
                audience="CUSTOMER",
            ),
        ),
        (
            kb_dir / "claims_process_and_documents.md",
            RAGDocMeta(
                document_id="kb-claims-proc-2026-2",
                title="Claims Process and Documents",
                doc_type="Procedure",
                product_line="health",
                plan_id=None,
                plan_name=None,
                version="2026.2",
                effective_date=date(2026, 1, 1),
                audience="CUSTOMER",
            ),
        ),
        (
            kb_dir / "renewal_grace_portability.md",
            RAGDocMeta(
                document_id="kb-renewal-2026-1",
                title="Renewal, Grace Period and Portability",
                doc_type="Policy",
                product_line="health",
                plan_id=None,
                plan_name=None,
                version="2026.1",
                effective_date=date(2026, 1, 1),
                audience="CUSTOMER",
            ),
        ),
        (
            kb_dir / "cancellation_freelook_refunds.md",
            RAGDocMeta(
                document_id="kb-cancel-2026-1",
                title="Cancellation, Free-look and Refunds",
                doc_type="Policy",
                product_line="health",
                plan_id=None,
                plan_name=None,
                version="2026.1",
                effective_date=date(2026, 1, 1),
                audience="CUSTOMER",
            ),
        ),
        (
            kb_dir / "claims_approval_authority_matrix.md",
            RAGDocMeta(
                document_id="kb-staff-matrix-2026-1",
                title="Claims Approval Authority Matrix",
                doc_type="Procedure",
                product_line="health",
                plan_id=None,
                plan_name=None,
                version="2026.1",
                effective_date=date(2026, 1, 1),
                audience="STAFF",
            ),
        ),
    ]

    ingestor = IngestionService(
        vector_store=PostgresKnowledgeVectorStore(),
        embedding_service=SentenceTransformerEmbeddingService(),
    )
    for path, meta in docs:
        res = ingestor.ingest_policy_document(str(path), meta)
        print(f"KB [{meta.title} v{meta.version}]: {res.status} (chunks={res.chunks_created})")


def main() -> None:
    seed_base_plans()
    seed_plan_benefits()
    seed_demo_customers_policies_and_interactions()
    seed_knowledge_base()


if __name__ == "__main__":
    main()
