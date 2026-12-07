"""Pseudonymous collaborative filtering ranker with cold-start fallback."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from sklearn.metrics.pairwise import cosine_similarity

from ai.advisor.schemas import InteractionRecord
from ai.shared.config import AISettings, get_settings


@dataclass(frozen=True)
class CollaborativeScoreResult:
    """Output of collaborative filtering over pseudonymous interaction events."""

    scores_by_plan: dict[str, float]
    used_collaborative: bool
    reason: str


def compute_collaborative_scores(
    customer_key: str | None,
    candidate_plan_ids: list[str],
    interactions: list[InteractionRecord],
    settings: AISettings | None = None,
) -> CollaborativeScoreResult:
    """Compute item-affinity scores from pseudonymous user-plan interactions.

    Guardrails:
    - Uses only `pseudo_customer_key`, `plan_id`, and interaction weights.
    - Never uses PII, demographics, diagnoses, or claim data.
    - Falls back cleanly to content-only cold-start when history is insufficient.
    """
    cfg = settings or get_settings()
    zero_scores = {plan_id: 0.0 for plan_id in candidate_plan_ids}

    if not candidate_plan_ids:
        return CollaborativeScoreResult(
            scores_by_plan=zero_scores,
            used_collaborative=False,
            reason="No candidate plans supplied.",
        )

    if not customer_key:
        return CollaborativeScoreResult(
            scores_by_plan=zero_scores,
            used_collaborative=False,
            reason="Anonymous session — using content-based cold-start.",
        )

    if not interactions:
        return CollaborativeScoreResult(
            scores_by_plan=zero_scores,
            used_collaborative=False,
            reason="No interaction history available — using content-based cold-start.",
        )

    rows = []
    for record in interactions:
        resolved_weight = (
            record.event_weight
            if record.event_weight is not None
            else cfg.interaction_weights.get(record.event_type, 1.0)
        )
        rows.append(
            {
                "user": record.pseudo_customer_key,
                "plan_id": record.plan_id,
                "weight": float(resolved_weight),
            }
        )

    df = pd.DataFrame(rows)
    user_events = df[df["user"] == customer_key]
    if len(user_events) < cfg.advisor_min_interactions_for_cf:
        return CollaborativeScoreResult(
            scores_by_plan=zero_scores,
            used_collaborative=False,
            reason=(
                f"Insufficient customer interactions ({len(user_events)} < "
                f"{cfg.advisor_min_interactions_for_cf}) — using content-based cold-start."
            ),
        )

    matrix = df.pivot_table(
        index="user",
        columns="plan_id",
        values="weight",
        aggfunc="sum",
        fill_value=0.0,
    )

    if customer_key not in matrix.index or matrix.shape[0] < 2 or matrix.shape[1] < 2:
        return CollaborativeScoreResult(
            scores_by_plan=zero_scores,
            used_collaborative=False,
            reason="Insufficient peer interaction matrix — using content-based cold-start.",
        )

    target_vec = matrix.loc[[customer_key]].to_numpy(dtype=float)
    peer_matrix = matrix.drop(index=customer_key)
    if np.linalg.norm(target_vec) == 0.0 or peer_matrix.empty:
        return CollaborativeScoreResult(
            scores_by_plan=zero_scores,
            used_collaborative=False,
            reason="Empty interaction vector — using content-based cold-start.",
        )

    sims = cosine_similarity(target_vec, peer_matrix.to_numpy(dtype=float))[0]
    positive_mask = sims > 0.0
    if not np.any(positive_mask):
        return CollaborativeScoreResult(
            scores_by_plan=zero_scores,
            used_collaborative=False,
            reason="No similar peer interaction vectors — using content-based cold-start.",
        )

    weighted_peer_scores = np.dot(
        sims[positive_mask], peer_matrix.to_numpy(dtype=float)[positive_mask]
    )
    sim_norm = float(np.sum(sims[positive_mask])) or 1.0
    raw_by_plan = {
        plan_id: float(weighted_peer_scores[idx] / sim_norm)
        for idx, plan_id in enumerate(peer_matrix.columns)
    }

    candidate_raw = {pid: raw_by_plan.get(pid, 0.0) for pid in candidate_plan_ids}
    max_val = max(candidate_raw.values(), default=0.0)
    if max_val <= 0.0:
        return CollaborativeScoreResult(
            scores_by_plan=zero_scores,
            used_collaborative=False,
            reason="No peer affinity for current candidate plans — using content-based cold-start.",
        )

    normalized = {
        pid: round(min(1.0, max(0.0, score / max_val)), 4)
        for pid, score in candidate_raw.items()
    }
    return CollaborativeScoreResult(
        scores_by_plan=normalized,
        used_collaborative=True,
        reason="Computed user-plan cosine similarity from pseudonymous interactions.",
    )
