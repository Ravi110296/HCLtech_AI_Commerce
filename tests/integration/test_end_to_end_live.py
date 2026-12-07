"""Live end-to-end tests against real PostgreSQL + pgvector, rating engine, and AI services."""

from __future__ import annotations

import os
import secrets
import uuid
from datetime import date

import pytest
from dotenv import load_dotenv
from sqlalchemy import text

from ai.advisor.advisor_service import AdvisorService
from ai.advisor.schemas import AdvisorRequest
from ai.rag.answer_service import RAGService
from ai.rag.embedding_service import SentenceTransformerEmbeddingService
from ai.rag.schemas import RAGRequest
from ai.shared.exceptions import AccessControlError
from app.repositories.advisor_repository import (
    PostgresInteractionRepository,
    PostgresPlanCatalogueRepository,
)
from app.repositories.rag_repository import (
    PostgresKnowledgeVectorStore,
    PostgresPolicyContextRepository,
)
from backend.repositories.memory_customer_repo import (
    InMemoryCustomerRepository,
    StoredCustomerRecord,
)
from backend.services.claims_service import list_customer_claims, submit_claim
from backend.services.policy_service import (
    cancel_policy_within_freelook,
    list_customer_policies,
    process_sandbox_payment_and_issue_policy,
)
from backend.services.rating_engine import (
    PostgresPremiumCalculator,
    calculate_quote_breakdown,
)
from backend.services.underwriting_service import (
    ProposalMemberInput,
    ProposalSubmission,
    submit_proposal,
)


def _postgres_ready() -> bool:
    load_dotenv(override=False)
    if not os.getenv("DATABASE_URL"):
        return False
    try:
        from app.db.database import SessionLocal

        db = SessionLocal()
        try:
            db.execute(text("SELECT 1"))
            return True
        finally:
            db.close()
    except Exception:
        return False


pytestmark = pytest.mark.skipif(
    not _postgres_ready(), reason="Live PostgreSQL database not available."
)


def test_live_journey_1_and_2_and_5_purchase_policy_freelook_and_claims() -> None:
    """Verify PostgreSQL customer persistence, quote breakdown, underwriting, idempotent payment, policy, and claim."""
    from app.db.database import SessionLocal
    from app.repositories.insurance_plan_repository import get_plan_by_name
    from app.repositories.quote_repository import create_quote
    from decimal import Decimal

    repo = InMemoryCustomerRepository(use_postgres=True)
    email = f"e2e-{secrets.token_hex(4)}@example.com"
    rec = repo.save(
        StoredCustomerRecord(
            customer_id=str(uuid.uuid4()),
            full_name="Test Kulkarni",
            email=email,
            mobile=f"98{secrets.randbelow(89999999) + 10000000}",
            role="CUSTOMER",
            masked_pan="ABCDE****F",
            encrypted_pan="enc",
            password_hash="hash",
            pin_code="411013",
            city="Pune",
            date_of_birth=date(1991, 3, 14),
            kyc_status="VERIFIED",
            mobile_verified=True,
        )
    )
    loaded = repo.get_by_email(email)
    assert loaded is not None
    assert loaded.kyc_status == "VERIFIED"

    # Section 3.12 worked quote breakdown: Family Shield 10L + CI + PA = 23,296
    bd = calculate_quote_breakdown(
        plan_identifier="Family Shield",
        cover_amount=1_000_000,
        member_ages=[35, 33, 6],
        relationships=["self", "spouse", "child"],
        addons=["Critical Illness", "Personal Accident"],
    )
    assert bd.base_premium == 11800
    assert bd.plan_premium == 21417
    assert bd.online_discount == 1071
    assert bd.addons_total == 2950
    assert bd.total_payable == 23296

    # 20L half-up rounding check: 16500 * 1.65 * 1.10 = 29947.50 -> 29948
    bd20 = calculate_quote_breakdown(
        plan_identifier="Family Shield",
        cover_amount=2_000_000,
        member_ages=[35, 33, 6],
        relationships=["self", "spouse", "child"],
    )
    assert bd20.plan_premium == 29948

    db = SessionLocal()
    try:
        fs_plan = get_plan_by_name(db, "Family Shield")
        assert fs_plan is not None
        quote = create_quote(
            db=db,
            plan_id=fs_plan.id,
            sum_insured=Decimal(bd.sum_insured),
            pincode="411013",
            base_premium=Decimal(bd.base_premium),
            discount_amount=Decimal(bd.online_discount),
            addon_amount=Decimal(bd.addons_total),
            tax_amount=Decimal(bd.taxes),
            total_premium=Decimal(bd.total_payable),
            customer_id=uuid.UUID(loaded.customer_id),
        )
        quote_id = str(quote.id)
    finally:
        db.close()

    # Accepted proposal with hypertension
    prop_out = submit_proposal(
        ProposalSubmission(
            customer_id=loaded.customer_id,
            quote_id=quote_id,
            plan_id=bd.plan_id,
            sum_insured=bd.sum_insured,
            members=[
                ProposalMemberInput(
                    full_name="Test Kulkarni",
                    relationship="self",
                    date_of_birth=date(1991, 3, 14),
                ),
                ProposalMemberInput(
                    full_name="Aditya Test",
                    relationship="spouse",
                    date_of_birth=date(1993, 5, 10),
                    has_pre_existing_condition=True,
                    condition_details="Hypertension",
                    since_year="2023",
                ),
                ProposalMemberInput(
                    full_name="Aarav Test",
                    relationship="child",
                    date_of_birth=date(2020, 6, 20),
                ),
            ],
            nominee_name="Aditya Test",
            nominee_relationship="Spouse",
            address="Pune 411013",
            truth_declaration=True,
            wording_acknowledged=True,
        )
    )
    assert prop_out.decision == "ACCEPTED"
    assert prop_out.can_proceed_to_payment is True

    # Sandbox payment failure does not issue policy
    fail_res = process_sandbox_payment_and_issue_policy(
        proposal_id=prop_out.proposal_id,
        amount=bd.total_payable,
        payment_method="UPI",
        idempotency_key=f"fail-{secrets.token_hex(6)}",
        simulate_failure=True,
    )
    assert fail_res.payment_status == "FAILED"
    assert fail_res.policy_number is None

    # Sandbox payment success + idempotent replay
    idem_key = f"pay-{secrets.token_hex(6)}"
    pay1 = process_sandbox_payment_and_issue_policy(
        proposal_id=prop_out.proposal_id,
        amount=bd.total_payable,
        payment_method="UPI",
        idempotency_key=idem_key,
        start_date=date(2026, 11, 26),
    )
    pay2 = process_sandbox_payment_and_issue_policy(
        proposal_id=prop_out.proposal_id,
        amount=bd.total_payable,
        payment_method="UPI",
        idempotency_key=idem_key,
        start_date=date(2026, 11, 26),
    )
    assert pay1.payment_status == "SUCCEEDED"
    assert pay1.policy_number is not None
    assert pay1.free_look_end_date == date(2026, 12, 25)
    assert pay2.idempotent_replay is True
    assert pay2.policy_number == pay1.policy_number

    policies = list_customer_policies(loaded.customer_id)
    assert len(policies) == 1
    pol = policies[0]

    # Submit claim & verify tracker (AI never auto-approves)
    claim_res = submit_claim(
        customer_id=loaded.customer_id,
        policy_id=pol["policy_id"],
        policy_member_id=pol["members"][0]["id"],
        hospital_name="Sunrise Care Hospital, Pune",
        admission_date=date(2026, 11, 28),
        claim_type="CASHLESS",
        estimated_amount=125_000,
        uploaded_doc_types=["Health Card / ID", "Doctor's Advice", "Cost Estimate"],
    )
    assert claim_res["status"] == "ELIGIBILITY_CHECK"
    assert "Discharge Summary" in claim_res["missing_documents"]
    claims = list_customer_claims(loaded.customer_id)
    assert len(claims) == 1
    assert len(claims[0]["tracker"]) == 3

    # Free-look cancellation on a policy with a claim returns 0 refund
    cancel_res = cancel_policy_within_freelook(
        customer_id=loaded.customer_id,
        policy_id=pol["policy_id"],
        as_of_date=date(2026, 12, 5),
    )
    assert cancel_res["status"] == "CANCELLED"
    assert cancel_res["refund_amount"] == 0


def test_live_journey_3_ai_a_with_postgres_and_gemini() -> None:
    """Verify AI-A live against PostgreSQL plan catalogue, rating engine, CF, and Gemini LLM."""
    from sqlalchemy import select
    from app.db.database import SessionLocal
    from app.models.customer import Customer

    db = SessionLocal()
    try:
        neha = db.scalar(select(Customer).where(Customer.email == "neha.kulkarni@example.com"))
        neha_id = str(neha.id) if neha else None
    finally:
        db.close()

    service = AdvisorService(
        catalogue_repo=PostgresPlanCatalogueRepository(),
        premium_calculator=PostgresPremiumCalculator(),
        interaction_repo=PostgresInteractionRepository(),
    )
    res = service.recommend_plans(
        AdvisorRequest(
            customer_id=neha_id,
            query=(
                "Family of three, ages 35, 33 and 6, INR 10 lakh cover, "
                "short waiting period as the first priority, annual budget below INR 25,000 "
                "and no maternity requirement."
            ),
        )
    )
    assert [r.planName for r in res.recommendations] == [
        "Family Shield",
        "Care Plus",
        "Premier Health",
    ]
    assert res.recommendations[0].annualPremium == 21417
    assert res.recommendations[1].annualPremium == 19239
    assert res.recommendations[2].annualPremium == 27951
    assert res.recommendations[2].budgetStatus == "ABOVE_BUDGET"
    assert any(p.planName == "Care Basic" for p in res.plansLeftOut)

    # Cold-start customer
    cold = service.recommend_plans(
        AdvisorRequest(
            customer_id="brand-new-customer-001",
            query="Family of three, ages 35, 33 and 6, INR 10 lakh cover, short waiting period",
        )
    )
    assert cold.recommendationMethod in ("CONTENT_COLD_START", "DETERMINISTIC_FALLBACK")
    assert all(r.collaborativeScore == 0.0 for r in cold.recommendations)


def test_live_journey_4_ai_b_pgvector_and_version_resolution() -> None:
    """Verify AI-B live against PostgreSQL/pgvector, all-MiniLM-L6-v2, and Gemini LLM."""
    from sqlalchemy import select
    from app.db.database import SessionLocal
    from app.models.customer import Customer

    db = SessionLocal()
    try:
        neha = db.scalar(select(Customer).where(Customer.email == "neha.kulkarni@example.com"))
        priya = db.scalar(select(Customer).where(Customer.email == "priya.nair@example.com"))
        assert neha is not None and priya is not None
        neha_id, priya_id = str(neha.id), str(priya.id)
    finally:
        db.close()

    rag = RAGService(
        vector_store=PostgresKnowledgeVectorStore(),
        embedding_service=SentenceTransformerEmbeddingService(),
        policy_repo=PostgresPolicyContextRepository(),
    )

    neha_res = rag.answer_policy_question(
        RAGRequest(
            question="What is the waiting period for existing conditions on my plan?",
            authenticated_customer_id=neha_id,
            authenticated_role="CUSTOMER",
            policy_id="POL-HF-26-004581",
        )
    )
    assert neha_res.resolvedVersion == "2026.1"
    assert "24" in neha_res.answer
    assert any(s.version == "2026.1" for s in neha_res.sources)

    priya_res = rag.answer_policy_question(
        RAGRequest(
            question="What is the waiting period for existing conditions on my plan?",
            authenticated_customer_id=priya_id,
            authenticated_role="CUSTOMER",
            policy_id="POL-HF-25-003108",
        )
    )
    assert priya_res.resolvedVersion == "2025.2"
    assert "36" in priya_res.answer
    assert any(s.version == "2025.2" for s in priya_res.sources)

    # Unsupported question abstains
    sg = rag.answer_policy_question(
        RAGRequest(
            question="Does my policy cover treatment in Singapore?",
            authenticated_customer_id=neha_id,
            authenticated_role="CUSTOMER",
            policy_id="POL-HF-26-004581",
        )
    )
    assert sg.abstained is True
    assert sg.followUpRequired is True

    # Staff-only document isolation
    staff_q = rag.answer_policy_question(
        RAGRequest(
            question="Who can approve a claim above INR 1,00,000?",
            authenticated_customer_id=neha_id,
            authenticated_role="CUSTOMER",
        )
    )
    assert all("Authority Matrix" not in s.document for s in staff_q.sources)

    # Cross-customer policy access blocked
    with pytest.raises(AccessControlError):
        rag.answer_policy_question(
            RAGRequest(
                question="What is my waiting period?",
                authenticated_customer_id=neha_id,
                authenticated_role="CUSTOMER",
                policy_id="POL-HF-25-003108",
            )
        )
