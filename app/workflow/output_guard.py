"""Step 6, the output guard: it checks a line the model wrote before anyone reads it."""

import re

from app.workflow.input_guard import ModelInput
from app.workflow.line import Line, Refused
from app.workflow.money import is_about_money

MAX_LINE_LENGTH = 160

# A prepared line is read on another day, so a word that depends on the day would be wrong.
DAY_WORDS = re.compile(r"\b(today|tomorrow|yesterday|tonight)\b", re.IGNORECASE)

# A planted text could try to make the receptionist pass on a contact, such as
# "ask them to call this number". So a line holds none (plan/security.md).
EMAIL = re.compile(r"\S@\S")
# An address with its scheme, one that starts with "www.", or a name such as "example.com".
LINK = re.compile(r"://|\bwww\.|\b[a-z0-9-]+\.[a-z]{2,}", re.IGNORECASE)
# Seven digits or more, with or without spaces, dots, hyphens or brackets between
# them. A date such as "13 March 2026" and a time such as "10:30" are not that.
PHONE = re.compile(r"\d(?:[\s().-]*\d){6,}")


def check_line(line: Line, model_input: ModelInput) -> None:
    """Raise `Refused` when the line fails a check. A line that passes is shown as it is."""
    if "\n" in line.text or "\r" in line.text:
        raise Refused("the line is not one line")
    if len(line.text) > MAX_LINE_LENGTH:
        raise Refused("the line is too long")
    if DAY_WORDS.search(line.text):
        raise Refused("the line holds a word that depends on the day")
    # D39: no model writes about money. An amount, or a word about money, refuses the line.
    if is_about_money(line.text):
        raise Refused("the line is about money")
    if EMAIL.search(line.text):
        raise Refused("the line holds an email address")
    if LINK.search(line.text):
        raise Refused("the line holds a link")
    if PHONE.search(line.text):
        raise Refused("the line holds a phone number")
    if not line.evidence:
        raise Refused("the line has no evidence")
    if not set(line.evidence) <= model_input.event_ids:
        raise Refused("the evidence is not an event of this caller")
