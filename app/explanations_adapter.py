"""Convenience adapter: profile ID -> ranking and human-readable explanations."""
from sqlalchemy.orm import Session
from app.ranking_adapter import rank_profile
from app.explanations import explain_ranking


def explain_profile(db: Session, profile_id) -> dict:
    return explain_ranking(rank_profile(db, profile_id))
