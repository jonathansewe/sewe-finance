"""The built-in categories and keyword rules every user starts with (M4).

Built-in rows live in the database with fixed ids (uuid5 of the key), so
code and migrations agree on them. Keyword rules run after the user's own
rules and before the AI (SPEC 7.2). They were seeded from P1's sample rows
(MTA, LIRR → Transport; D-26) plus common US merchants. A keyword matches
as a whole word in the normalized description, so "MTA" matches
"MTA*NYCT PAYGO" but not "MONTANA".
"""

import uuid
from dataclasses import dataclass

NAMESPACE = uuid.UUID("5e3e0000-0000-4000-8000-00000000c47e")


@dataclass(frozen=True)
class Builtin:
    key: str
    kind: str
    color: str

    @property
    def id(self) -> uuid.UUID:
        return builtin_id(self.key)


def builtin_id(key: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, key)


BUILTINS = [
    Builtin("housing", "expense", "#8B5CF6"),
    Builtin("groceries", "expense", "#22C55E"),
    Builtin("food", "expense", "#F97316"),
    Builtin("transport", "expense", "#0EA5E9"),
    Builtin("shopping", "expense", "#EC4899"),
    Builtin("entertainment", "expense", "#EAB308"),
    Builtin("subscriptions", "expense", "#6366F1"),
    Builtin("utilities", "expense", "#14B8A6"),
    Builtin("health", "expense", "#EF4444"),
    Builtin("travel", "expense", "#06B6D4"),
    Builtin("education", "expense", "#A855F7"),
    Builtin("fees", "expense", "#64748B"),
    Builtin("income", "income", "#16A34A"),
    Builtin("transfer", "transfer", "#94A3B8"),
]

# (keyword, category key). Order matters: the first match wins, so more
# specific keywords come first ("uber eats" before "uber").
BUILTIN_RULES: list[tuple[str, str]] = [
    # food delivery before rides
    ("uber eats", "food"),
    ("doordash", "food"),
    ("grubhub", "food"),
    ("seamless", "food"),
    # transport
    ("mta", "transport"),
    ("omny", "transport"),
    ("nyct", "transport"),
    ("lirr", "transport"),
    ("metrocard", "transport"),
    ("path", "transport"),
    ("nj transit", "transport"),
    ("uber", "transport"),
    ("lyft", "transport"),
    ("citi bike", "transport"),
    ("shell", "transport"),
    ("exxon", "transport"),
    # groceries
    ("key food", "groceries"),
    ("trader joe", "groceries"),
    ("whole foods", "groceries"),
    ("wegmans", "groceries"),
    ("kroger", "groceries"),
    ("safeway", "groceries"),
    ("aldi", "groceries"),
    ("c-town", "groceries"),
    ("food bazaar", "groceries"),
    # restaurants and cafés
    ("diner", "food"),
    ("pizza", "food"),
    ("bakery", "food"),
    ("buffet", "food"),
    ("bbq", "food"),
    ("starbucks", "food"),
    ("dunkin", "food"),
    ("mcdonald", "food"),
    ("chipotle", "food"),
    ("dos toros", "food"),
    ("restaurant", "food"),
    ("cafe", "food"),
    # subscriptions
    ("spotify", "subscriptions"),
    ("netflix", "subscriptions"),
    ("hulu", "subscriptions"),
    ("disney plus", "subscriptions"),
    ("icloud", "subscriptions"),
    ("apple.com/bill", "subscriptions"),
    ("youtube premium", "subscriptions"),
    # shopping
    ("amazon", "shopping"),
    ("amzn", "shopping"),
    ("macys", "shopping"),
    ("target", "shopping"),
    ("walmart", "shopping"),
    ("costco", "shopping"),
    # entertainment
    ("amc", "entertainment"),
    ("cinema", "entertainment"),
    ("ticketmaster", "entertainment"),
    # utilities and phone
    ("con ed", "utilities"),
    ("coned", "utilities"),
    ("verizon", "utilities"),
    ("t-mobile", "utilities"),
    ("at&t", "utilities"),
    ("comcast", "utilities"),
    ("spectrum", "utilities"),
    # health
    ("cvs", "health"),
    ("walgreens", "health"),
    ("pharmacy", "health"),
    # travel
    ("airbnb", "travel"),
    ("delta air", "travel"),
    ("jetblue", "travel"),
    ("amtrak", "travel"),
    # fees
    ("overdraft", "fees"),
    ("atm fee", "fees"),
    ("monthly service fee", "fees"),
    # income
    ("payroll", "income"),
    ("direct dep", "income"),
    ("salary", "income"),
    # person-to-person and own-account transfers
    ("zelle", "transfer"),
    ("venmo", "transfer"),
    ("cash app", "transfer"),
    ("apple cash", "transfer"),
    ("transfer to", "transfer"),
    ("transfer from", "transfer"),
    # rent last: "rent" is a short word
    ("rent", "housing"),
]
