"""Build the synthetic PDF documents. Output is byte-for-byte reproducible."""

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer

OUT = Path(__file__).resolve().parents[1]
BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=11, leading=16, spaceAfter=8)
H1 = ParagraphStyle("h1", parent=BODY, fontName="Helvetica-Bold", fontSize=18, leading=24)
H2 = ParagraphStyle("h2", parent=BODY, fontName="Helvetica-Bold", fontSize=13, spaceBefore=10)
NOTE = ParagraphStyle("note", parent=BODY, fontSize=9, textColor="#555555")
BANNER = "Synthetic demonstration document. Kestrel Relay is a fictional service."


def build(name: str, title: str, pages: list[list[tuple[str, str]]], labels: str | None) -> None:
    styles = {"h1": H1, "h2": H2, "p": BODY, "note": NOTE}
    story = []
    for i, page in enumerate(pages):
        story += [PageBreak()] if i else []
        for kind, text in page:
            story.append(Paragraph(text, styles[kind]))
        story.append(Spacer(1, 6))

    def footer(canvas, doc):
        canvas.setFont("Helvetica", 9)
        n = canvas.getPageNumber()
        shown = ("i" if n == 1 else str(n - 1)) if labels else str(n)
        canvas.drawCentredString(A4[0] / 2, 36, f"Page {shown}")
        if labels and n == 1:
            canvas.addPageLabel(0, style="ROMAN_LOWER", start=1)
            canvas.addPageLabel(1, style="ARABIC", start=1)

    SimpleDocTemplate(str(OUT / name), pagesize=A4, title=title, author="Synthetic example",
                      invariant=1).build(story, onFirstPage=footer, onLaterPages=footer)


REFUND_COMMON_END = [
    ("h2", "4. Cancelling"),
    ("p", "A workspace owner can cancel at any time in billing settings. The plan stays active"
          " until the end of the period already paid for."),
    ("p", "After cancellation, files remain available to download for 60 days. They are then"
          " deleted."),
]

build("refund-policy-2025-01.pdf", "Refund and cancellation policy", [[
    ("note", BANNER), ("h1", "Refund and cancellation policy"),
    ("p", "Version 1.0. In force from 20 January 2025."),
    ("h2", "1. Monthly plans"), ("p", "Monthly payments are not refundable."),
    ("h2", "2. Annual plans"),
    ("p", "A customer on an annual plan can request a full refund within 30 days of payment."
          " After 30 days, annual payments are not refundable."),
], [
    ("h2", "3. Exceptions"),
    ("p", "If the service is unavailable for more than 24 hours in a row, affected customers can"
          " request a refund for the days lost, whatever plan they are on."),
    *REFUND_COMMON_END,
]], None)

build("refund-policy-2026-02.pdf", "Refund and cancellation policy", [[
    ("note", BANNER), ("h1", "Refund and cancellation policy"),
    ("p", "Version 2.0. In force from 1 February 2026. Replaces version 1.0."),
    ("h2", "1. Monthly plans"), ("p", "Monthly payments are not refundable."),
    ("h2", "2. Annual plans"),
    ("p", "A customer on an annual plan can request a full refund within 14 days of payment."
          " After 14 days, annual payments are not refundable."),
    ("p", "Annual plans bought before 1 February 2026 keep the earlier 30-day refund period."),
], [
    ("h2", "3. Exceptions"),
    ("p", "If the service is unavailable for more than 12 hours in a row, affected customers can"
          " request a refund for the days lost, whatever plan they are on."),
    ("p", "Registered charities can request a full refund of an annual plan within 60 days of"
          " payment."),
    *REFUND_COMMON_END,
]], None)

build("sla-2025-06.pdf", "Service level agreement", [[
    ("note", BANNER), ("h1", "Service level agreement"),
    ("p", "In force from 1 June 2025. Applies to Business and Enterprise workspaces."),
    ("p", "This cover page is numbered i. The agreement itself starts on page 1."),
], [
    ("h2", "1. Availability commitment"),
    ("p", "Kestrel Relay commits to 99.9% availability in each calendar month for Business and"
          " Enterprise workspaces. Other plans have no availability commitment."),
    ("p", "Planned maintenance is announced at least 5 days in advance and does not count as"
          " downtime."),
    ("h2", "2. Service credits"),
    ("p", "If monthly availability falls below 99.9%, the customer can claim a credit of 10% of"
          " that month's fee. Below 99.0%, the credit is 25%."),
    ("p", "Claims must be made within 30 days of the end of the affected month."),
], [
    ("h2", "3. Support response"),
    ("p", "For Business and Enterprise workspaces, priority 1 cases receive a first response"
          " within 1 hour, at any time of day, every day of the year."),
    ("p", "Priority 2 cases receive a first response within 8 business hours."),
    ("h2", "4. What is not covered"),
    ("p", "The commitment does not cover problems caused by the customer's own network, or"
          " features marked as beta."),
]], "labels")
