"""The currencies SEWE understands, and how many decimals each one has (M12, D-86).

An amount is always stored as an integer count of the currency's smallest
unit ("minor units"): cents for US dollars and euros, whole francs for the
West African CFA franc (ISO 4217 code XOF), which has no subunit in use.
So 1,500 F CFA is stored as 1500, while $15.00 is stored as 1500 too: the
number alone means nothing without its currency.

Amounts in different currencies are never added together or converted: an
exchange rate would be a number SEWE invented (D-87).
"""

from typing import Literal, get_args

Currency = Literal["USD", "EUR", "XOF"]
CURRENCIES: tuple[Currency, ...] = get_args(Currency)

# ISO 4217 "minor unit" exponent: amount_major = amount_minor / 10**exponent.
EXPONENT: dict[str, int] = {"USD": 2, "EUR": 2, "XOF": 0}


def exponent(currency: str) -> int:
    try:
        return EXPONENT[currency]
    except KeyError:
        raise ValueError(f"unsupported currency {currency!r}") from None
