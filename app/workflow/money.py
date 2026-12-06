"""What counts as text about money (D39). No model writes about money."""

import re

# An amount, or a word about money. It is a list of words, so it is a heuristic:
# a bare number such as "500 off" is not an amount to it.
# - "balance" and "overdue" are left out: a dog can lose its balance, and a
#   vaccination can be overdue.
# - "bill" and "cash" count in lower case only: a pet can be called Bill or Cash.
MONEY = re.compile(
    r"[$€£]"
    r"|\b\d+[.,]\d{2}\b"
    r"|\b(dollars?|usd|euros?|pesos?|cents?|money|credit(s|ed)?|refund\w*|reimburs\w*"
    r"|discount\w*|fees?|penalt(y|ies)|waive[ds]?|invoice[ds]?|owe[ds]?|owing|debts?"
    r"|unpaid|paid|pay(s|ing|ment|ments)?|price[ds]?|costs?|charge[ds]?|afford\w*"
    r"|expensive|cheap\w*|for free)\b"
    r"|\b(?-i:bill(s|ed|ing)?|cash)\b",
    re.IGNORECASE,
)


def is_about_money(text: str) -> bool:
    return MONEY.search(text) is not None
