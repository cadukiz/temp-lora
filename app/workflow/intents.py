"""The intents: the fixed list of reasons a client may be calling (plan/ai.md)."""

from enum import StrEnum


class Intent(StrEnum):
    APPOINTMENT_CHANGE = "appointment_change"
    MEDICATION_REFILL = "medication_refill"
    HEALTH_CONCERN = "health_concern"
    GENERAL_QUESTION = "general_question"
    BILLING_QUESTION = "billing_question"
    NO_REQUEST = "no_request"
    # Anything else. The workflow writes no line for it.
    OTHER = "other"


# For these intents code writes the line, the same words every time. A history
# with nothing open needs no summary, and no model writes about money (D39).
FIXED_LINES: dict[Intent, str] = {
    Intent.NO_REQUEST: "Nothing open in the recent history.",
    Intent.BILLING_QUESTION: "Asks about billing. What is owed is in the details of the card.",
}
