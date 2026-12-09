# ruff: noqa: E501  (translation tables read better one language per block)
"""The few words the server itself writes: CSV/PDF labels and category names.

The app translates its own screens; exports are made here, so they need
their own small dictionary in the same three languages (SPEC 9). Money is
formatted per locale like `Intl.NumberFormat` does in the app.
"""

LABELS: dict[str, dict[str, str]] = {
    "en": {
        "title": "SEWE Finance report", "period": "Period", "spent": "Spent", "income": "Income",
        "net": "Net", "by_category": "Spending by category", "category": "Category",
        "amount": "Amount", "count": "Transactions", "merchants": "Top merchants",
        "merchant": "Merchant", "subscriptions": "Detected subscriptions", "every": "Every",
        "days": "days", "next": "Next", "date": "Date", "description": "Description",
        "account": "Account", "none": "None", "notice": "Educational information only, not financial advice.",
    },
    "fr": {
        "title": "Rapport SEWE Finance", "period": "Période", "spent": "Dépensé", "income": "Revenus",
        "net": "Solde", "by_category": "Dépenses par catégorie", "category": "Catégorie",
        "amount": "Montant", "count": "Transactions", "merchants": "Principaux marchands",
        "merchant": "Marchand", "subscriptions": "Abonnements détectés", "every": "Tous les",
        "days": "jours", "next": "Prochain", "date": "Date", "description": "Libellé",
        "account": "Compte", "none": "Aucun", "notice": "Informations éducatives, pas un conseil financier.",
    },
    "es": {
        "title": "Informe de SEWE Finance", "period": "Período", "spent": "Gastado", "income": "Ingresos",
        "net": "Neto", "by_category": "Gastos por categoría", "category": "Categoría",
        "amount": "Importe", "count": "Transacciones", "merchants": "Principales comercios",
        "merchant": "Comercio", "subscriptions": "Suscripciones detectadas", "every": "Cada",
        "days": "días", "next": "Próximo", "date": "Fecha", "description": "Descripción",
        "account": "Cuenta", "none": "Ninguna", "notice": "Información educativa, no es asesoría financiera.",
    },
}  # fmt: skip

CATEGORY_NAMES: dict[str, dict[str, str]] = {
    "en": {
        "uncategorized": "Uncategorized", "housing": "Housing", "groceries": "Groceries",
        "food": "Food & dining", "transport": "Transport", "shopping": "Shopping",
        "entertainment": "Entertainment", "subscriptions": "Subscriptions",
        "utilities": "Utilities & phone", "health": "Health", "travel": "Travel",
        "education": "Education", "fees": "Bank fees", "income": "Income", "transfer": "Transfers",
    },
    "fr": {
        "uncategorized": "Non classé", "housing": "Logement", "groceries": "Courses",
        "food": "Restaurants", "transport": "Transport", "shopping": "Achats",
        "entertainment": "Loisirs", "subscriptions": "Abonnements",
        "utilities": "Factures et téléphone", "health": "Santé", "travel": "Voyages",
        "education": "Études", "fees": "Frais bancaires", "income": "Revenus", "transfer": "Virements",
    },
    "es": {
        "uncategorized": "Sin categoría", "housing": "Vivienda", "groceries": "Supermercado",
        "food": "Restaurantes", "transport": "Transporte", "shopping": "Compras",
        "entertainment": "Ocio", "subscriptions": "Suscripciones",
        "utilities": "Servicios y teléfono", "health": "Salud", "travel": "Viajes",
        "education": "Educación", "fees": "Comisiones bancarias", "income": "Ingresos",
        "transfer": "Transferencias",
    },
}  # fmt: skip


def labels(language: str) -> dict[str, str]:
    return LABELS.get(language, LABELS["en"])


def category_name(key: str | None, custom: str | None, language: str) -> str:
    if custom:
        return custom
    names = CATEGORY_NAMES.get(language, CATEGORY_NAMES["en"])
    return names.get(key or "uncategorized", names["uncategorized"])


def plain_amount(cents: int) -> str:
    """'-1234.56': for CSV, where spreadsheets expect a plain number."""
    sign = "-" if cents < 0 else ""
    whole, rest = divmod(abs(cents), 100)
    return f"{sign}{whole}.{rest:02d}"


def money(cents: int, language: str) -> str:
    """'-$1,234.56' (en, es) or '-1 234,56 $' (fr), like the app's Intl format."""
    sign = "-" if cents < 0 else ""
    whole, rest = divmod(abs(cents), 100)
    if language == "fr":
        grouped = f"{whole:,}".replace(",", " ")  # narrow no-break space
        return f"{sign}{grouped},{rest:02d} $"
    return f"{sign}${whole:,}.{rest:02d}"
