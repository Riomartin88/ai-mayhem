"""Follow-up question generation grounded in gaps and contradictions."""

from __future__ import annotations

from app.models.schemas import FollowUpQuestion, MatterBrief, MissingSeverity, ValidationSeverity
from app.services.interfaces import ContradictionServiceProtocol, QuestionServiceProtocol


class QuestionService(QuestionServiceProtocol):
    """Generates targeted questions for missing information and conflicts."""

    def __init__(self, contradiction_service: ContradictionServiceProtocol) -> None:
        self.contradiction_service = contradiction_service

    def generate_questions(self, matter: MatterBrief) -> list[FollowUpQuestion]:
        """Generate prioritized follow-up questions from unresolved items."""
        questions: list[FollowUpQuestion] = []
        seen_keys: set[str] = set()

        for item in matter.missing_information:
            key = f"missing::{item.key}"
            if key in seen_keys:
                continue
            seen_keys.add(key)
            questions.append(
                FollowUpQuestion(
                    key=item.key,
                    question=item.question,
                    reason=item.reason,
                    priority=item.severity,
                )
            )

        contradictions = self.contradiction_service.detect(matter)
        for index, contradiction in enumerate(contradictions):
            key = f"contradiction_{index+1}"
            priority = (
                MissingSeverity.CRITICAL
                if contradiction.severity == ValidationSeverity.ERROR
                else MissingSeverity.IMPORTANT
            )
            questions.append(
                FollowUpQuestion(
                    key=key,
                    question=(
                        "Please resolve this contradiction: "
                        f"{contradiction.description} "
                        "Which version should be treated as authoritative?"
                    ),
                    reason=contradiction.resolution_needed or "Contradiction detected in extracted facts.",
                    priority=priority,
                    evidence_refs=[*contradiction.evidence_side_a[:1], *contradiction.evidence_side_b[:1]],
                )
            )

        if not questions:
            questions.append(
                FollowUpQuestion(
                    key="final_review_confirmation",
                    question="Please confirm if the extracted brief is complete for drafting.",
                    reason="No immediate gaps detected; advocate confirmation is still recommended.",
                    priority=MissingSeverity.OPTIONAL,
                )
            )
        return questions

