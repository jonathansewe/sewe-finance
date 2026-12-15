# ruff: noqa: E501  (translation tables read better one language per block)
"""The few words the server itself writes: CSV/PDF labels and category names.

The app translates its own screens; exports are made here, so they need
their own small dictionary in the same three languages (SPEC 9). Money is
formatted per locale like `Intl.NumberFormat` does in the app.
"""

from app.services.currency import exponent

LABELS: dict[str, dict[str, str]] = {
    "en": {
        "title": "SEWE Finance report", "period": "Period", "spent": "Spent", "income": "Income",
        "net": "Net", "by_category": "Spending by category", "category": "Category",
        "amount": "Amount", "count": "Transactions", "merchants": "Top merchants",
        "merchant": "Merchant", "subscriptions": "Detected subscriptions", "every": "Every",
        "days": "days", "next": "Next", "date": "Date", "description": "Description",
        "account": "Account", "currency": "Currency", "none": "None", "notice": "Educational information only, not financial advice.",
    },
    "fr": {
        "title": "Rapport SEWE Finance", "period": "Période", "spent": "Dépensé", "income": "Revenus",
        "net": "Solde", "by_category": "Dépenses par catégorie", "category": "Catégorie",
        "amount": "Montant", "count": "Transactions", "merchants": "Principaux marchands",
        "merchant": "Marchand", "subscriptions": "Abonnements détectés", "every": "Tous les",
        "days": "jours", "next": "Prochain", "date": "Date", "description": "Libellé",
        "account": "Compte", "currency": "Devise", "none": "Aucun", "notice": "Informations éducatives, pas un conseil financier.",
    },
    "es": {
        "title": "Informe de SEWE Finance", "period": "Período", "spent": "Gastado", "income": "Ingresos",
        "net": "Neto", "by_category": "Gastos por categoría", "category": "Categoría",
        "amount": "Importe", "count": "Transacciones", "merchants": "Principales comercios",
        "merchant": "Comercio", "subscriptions": "Suscripciones detectadas", "every": "Cada",
        "days": "días", "next": "Próximo", "date": "Fecha", "description": "Descripción",
        "account": "Cuenta", "currency": "Moneda", "none": "Ninguna", "notice": "Información educativa, no es asesoría financiera.",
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


# How each currency is marked in text, as the app shows it (Intl narrowSymbol;
# XOF is "F CFA" in every language, the way people in Senegal or Côte
# d'Ivoire write it).
_SYMBOL = {"USD": "$", "EUR": "€", "XOF": "F CFA"}


def _split(minor: int, currency: str) -> tuple[str, int, str]:
    """Sign, whole units and the decimal digits ("" when there are none)."""
    places = exponent(currency)
    sign = "-" if minor < 0 else ""
    whole, rest = divmod(abs(minor), 10**places)
    return sign, whole, f"{rest:0{places}d}" if places else ""


def plain_amount(cents: int, currency: str = "USD") -> str:
    """'-1234.56' or '-1500' (XOF): for CSV, where spreadsheets expect a plain number."""
    sign, whole, frac = _split(cents, currency)
    return f"{sign}{whole}.{frac}" if frac else f"{sign}{whole}"


def money(cents: int, language: str, currency: str = "USD") -> str:
    """'-$1,234.56' (en, es) or '-1 234,56 $' (fr), like the app's Intl format.

    `cents` is in the currency's minor unit: '-1 500 F CFA' for -1500 in XOF.
    """
    sign, whole, frac = _split(cents, currency)
    symbol = _SYMBOL[currency]
    if language == "fr":
        grouped = f"{whole:,}".replace(",", "\u202f")  # narrow no-break space
        number = f"{grouped},{frac}" if frac else grouped
        return f"{sign}{number}\u00a0{symbol}"
    number = f"{whole:,}.{frac}" if frac else f"{whole:,}"
    gap = " " if len(symbol) > 1 else ""  # "$1.00" but "F CFA 1,500"
    return f"{sign}{symbol}{gap}{number}"
