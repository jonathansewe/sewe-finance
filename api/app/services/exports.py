"""Turn report data into files: CSV of the filtered transactions, and a PDF.

Both take the same rows and totals as the Reports screen (services/reports),
so an export always matches what the user saw. Files are built in memory
and streamed back; nothing is written to disk (SPEC 6.3). CSV amounts are
plain numbers ("-42.18") so spreadsheets can add them up; the PDF formats
money for the reader's language.
"""

import csv
import io
import uuid
from collections.abc import Sequence
from datetime import date

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.services.report_text import category_name, labels, money, plain_amount
from app.services.reports import CategoryTotal, MerchantTotal, Row, Subscription, Totals

CategoryNames = dict[uuid.UUID | None, str]


def csv_bytes(
    rows: Sequence[Row],
    names: CategoryNames,
    accounts: dict[uuid.UUID, str],
    language: str,
    currency: str = "USD",
) -> bytes:
    text = labels(language)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            text["date"],
            text["description"],
            text["amount"],
            text["category"],
            text["account"],
            text["currency"],
        ]
    )
    for r in rows:
        writer.writerow(
            [
                r.posted_on.isoformat(),
                # A leading =, +, - or @ would run as a formula in Excel (CSV injection).
                ("'" + r.description) if r.description[:1] in "=+-@" else r.description,
                plain_amount(r.amount_cents, currency),
                names.get(r.category_id, category_name(None, None, language)),
                accounts.get(r.account_id, ""),
                currency,  # every row says what its number means (M12)
            ]
        )
    # UTF-8 with a BOM, so Excel shows accents (é, ñ) correctly.
    return ("﻿" + out.getvalue()).encode("utf-8")


def pdf_bytes(
    start: date,
    end: date,
    sums: Totals,
    categories: Sequence[CategoryTotal],
    merchants: Sequence[MerchantTotal],
    subs: Sequence[Subscription],
    names: CategoryNames,
    language: str,
    currency: str = "USD",
) -> bytes:
    text = labels(language)
    styles = getSampleStyleSheet()
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer, pagesize=letter, title=text["title"], leftMargin=0.8 * inch, rightMargin=0.8 * inch
    )

    def table(data: list[list[str]], widths: list[float]) -> Table:
        t = Table(data, colWidths=widths, repeatRows=1)
        t.setStyle(
            TableStyle(
                [
                    ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF1F7")),
                    ("ALIGN", (-1, 0), (-1, -1), "RIGHT"),
                    ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#E6EAF2")),
                    ("TOPPADDING", (0, 0), (-1, -1), 4),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]
            )
        )
        return t

    story = [
        Paragraph(text["title"], styles["Title"]),
        Paragraph(f"{text['period']}: {start.isoformat()} – {end.isoformat()}", styles["Normal"]),
        Spacer(1, 12),
        table(
            [
                [text["spent"], text["income"], text["net"]],
                [
                    money(sums.spent_cents, language, currency),
                    money(sums.income_cents, language, currency),
                    money(sums.net_cents, language, currency),
                ],
            ],
            [2.2 * inch] * 3,
        ),
        Spacer(1, 16),
        Paragraph(text["by_category"], styles["Heading2"]),
        table(
            [[text["category"], text["count"], text["amount"]]]
            + [
                [
                    names.get(c.category_id, text["none"]),
                    str(c.count),
                    money(c.spent_cents, language, currency),
                ]
                for c in categories
            ],
            [3.4 * inch, 1.2 * inch, 2.0 * inch],
        ),
    ]
    if merchants:
        story += [
            Spacer(1, 16),
            Paragraph(text["merchants"], styles["Heading2"]),
            table(
                [[text["merchant"], text["count"], text["amount"]]]
                + [
                    [m.merchant, str(m.count), money(m.spent_cents, language, currency)]
                    for m in merchants
                ],
                [3.4 * inch, 1.2 * inch, 2.0 * inch],
            ),
        ]
    if subs:
        story += [
            Spacer(1, 16),
            Paragraph(text["subscriptions"], styles["Heading2"]),
            table(
                [
                    [
                        text["merchant"],
                        f"{text['every']} … {text['days']}",
                        text["next"],
                        text["amount"],
                    ]
                ]
                + [
                    [
                        s.description,
                        str(s.cadence_days),
                        s.next_expected_on.isoformat(),
                        money(s.typical_amount_cents, language, currency),
                    ]
                    for s in subs
                ],
                [2.6 * inch, 1.2 * inch, 1.4 * inch, 1.4 * inch],
            ),
        ]
    story += [Spacer(1, 24), Paragraph(text["notice"], styles["Italic"])]
    doc.build(story)
    return buffer.getvalue()
