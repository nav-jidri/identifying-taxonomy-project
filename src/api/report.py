"""Offline PDF report (reportlab) for one dataset."""

from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from src.api import service


def _table(rows: list[list], widths=None) -> Table:
    t = Table(rows, colWidths=widths, repeatRows=1)
    t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#dbe9f4")), ("FONTSIZE", (0, 0), (-1, -1), 8),
                           ("GRID", (0, 0), (-1, -1), 0.25, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    return t


def make_pdf(dataset_id: str) -> bytes:
    r = service.report_summary(dataset_id)
    d, c = r["dataset"], r["counts"]
    st = getSampleStyleSheet()
    out = [Paragraph(f"eDNA biodiversity report: {d['name']}", st["Title"]),
           Paragraph(f"{d['location']}. {d['description']}" + (f" Source: {d['citation']}." if d["citation"] else ""), st["Normal"]),
           Spacer(1, 8),
           Paragraph(f"{c['species']} species, {c['genus_or_family']} taxa named only at genus or family level, "
                     f"{c['unknown_groups']} groups of unknown DNA, {c['samples']} samples ({d['n_asvs']} DNA sequences).", st["Normal"]),
           Spacer(1, 8), Paragraph("Most abundant species", st["Heading2"]),
           _table([["Species", "Common name", "Samples", "Reads"]] +
                  [[t["name"], t["common_name"] or "", t["n_samples"], t["reads"]] for t in r["top_species"]]),
           Spacer(1, 8), Paragraph("Unknown DNA groups", st["Heading2"]),
           _table([["Group", "Sequences", "Reads"]] + [[g["label"], g["n_asvs"], g["reads"]] for g in r["unknown_groups"]]),
           Spacer(1, 8), Paragraph("Biodiversity per sample", st["Heading2"]),
           _table([["Sample", "Richness", "Shannon", "Simpson", "Richness (prob.)", "Shannon (prob.)", "Simpson (prob.)"]] +
                  [[x["sample_id"], *(f"{x['our_model'][k]:.2f}" for k in ("richness", "shannon", "simpson")),
                    *(f"{x['probabilistic'][k]:.2f}" for k in ("richness", "shannon", "simpson"))] for x in r["diversity"]]),
           Spacer(1, 8),
           Paragraph("Read counts are only a rough proxy for abundance (PCR bias). Diversity is computed at species level; "
                     "'prob.' columns are expected values under the model's own uncertainty.", st["Italic"])]
    buf = BytesIO()
    SimpleDocTemplate(buf, pagesize=A4, title=f"Report {dataset_id}").build(out)
    return buf.getvalue()
