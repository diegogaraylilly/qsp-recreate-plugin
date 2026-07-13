"""Generate a minimal mock QSP paper PDF for integration testing.

The PDF contains:
  Page 1: Title, one ODE (dA/dt = -(CL/V)*A), parameter table (CL=1.2 L/h, V=10 L)
  Page 2: Observable (Cp = A/V, ug/L), dosing (100 mg IV bolus)

Run: python tests/fixtures/generate_mock_pdf.py
Output: tests/fixtures/mock_paper.pdf
"""

from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

OUTPUT_PATH = Path(__file__).parent / "mock_paper.pdf"


def build_pdf():
    doc = SimpleDocTemplate(
        str(OUTPUT_PATH),
        pagesize=letter,
        topMargin=1 * inch,
        bottomMargin=1 * inch,
    )
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "Title", parent=styles["Title"], fontSize=16, spaceAfter=20
    )
    heading_style = ParagraphStyle(
        "Heading", parent=styles["Heading2"], fontSize=13, spaceAfter=10
    )
    body_style = styles["BodyText"]
    equation_style = ParagraphStyle(
        "Equation",
        parent=body_style,
        fontSize=12,
        leftIndent=36,
        spaceAfter=12,
        spaceBefore=12,
    )

    elements = []

    # --- Page 1 ---
    elements.append(Paragraph("A Minimal One-Compartment PK Model", title_style))
    elements.append(
        Paragraph(
            "Author A, Author B. Journal of Mock Pharmacokinetics, 2026.",
            body_style,
        )
    )
    elements.append(Spacer(1, 0.3 * inch))

    # Abstract
    elements.append(Paragraph("Abstract", heading_style))
    elements.append(
        Paragraph(
            "We present a one-compartment pharmacokinetic model describing "
            "intravenous drug disposition characterized by linear clearance.",
            body_style,
        )
    )
    elements.append(Spacer(1, 0.3 * inch))

    # Methods — ODE
    elements.append(Paragraph("Methods", heading_style))
    elements.append(
        Paragraph(
            "The drug concentration in the central compartment is governed by "
            "the following ordinary differential equation:",
            body_style,
        )
    )
    elements.append(
        Paragraph("dA/dt = -(CL/V) * A &nbsp;&nbsp;&nbsp; (Equation 1)", equation_style)
    )
    elements.append(
        Paragraph(
            "where A is the amount of drug in the central compartment (ug), "
            "CL is clearance (L/h), and V is the volume of distribution (L).",
            body_style,
        )
    )
    elements.append(Spacer(1, 0.3 * inch))

    # Parameter table
    elements.append(Paragraph("Table 1: Model Parameters", heading_style))
    table_data = [
        ["Parameter", "Value", "Units", "Description"],
        ["CL", "1.2", "L/h", "Clearance"],
        ["V", "10", "L", "Volume of distribution"],
    ]
    t = Table(table_data, colWidths=[1.2 * inch, 1 * inch, 1 * inch, 2.5 * inch])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("ALIGN", (1, 1), (1, -1), "CENTER"),
                ("ALIGN", (2, 1), (2, -1), "CENTER"),
            ]
        )
    )
    elements.append(t)

    # --- Page 2 ---
    elements.append(PageBreak())

    # Observables
    elements.append(Paragraph("Observables", heading_style))
    elements.append(
        Paragraph(
            "The plasma concentration is derived from the state variable:",
            body_style,
        )
    )
    elements.append(
        Paragraph("Cp = A / V &nbsp;&nbsp;&nbsp; (Equation 2)", equation_style)
    )
    elements.append(
        Paragraph(
            "where Cp is the plasma concentration in ug/L.",
            body_style,
        )
    )
    elements.append(Spacer(1, 0.3 * inch))

    # Dosing
    elements.append(Paragraph("Dosing", heading_style))
    elements.append(
        Paragraph(
            "A single intravenous bolus dose of 100 mg was administered into "
            "the central compartment (A) at time zero.",
            body_style,
        )
    )
    elements.append(Spacer(1, 0.3 * inch))

    # Build
    doc.build(elements)
    print(f"Mock PDF generated: {OUTPUT_PATH}")


if __name__ == "__main__":
    build_pdf()
