"""Printable statements and receipts. All amounts are in INR."""
from io import BytesIO
from xml.sax.saxutils import escape
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from students.ledger import local_today

INK = "#192749"
TEAL = "#096d65"


def money(value):
    return f"{value:,.2f}" if value is not None else "-"


def line(value, size=9, bold=False, color=INK, right=False):
    return Paragraph(escape(str(value or "-")), ParagraphStyle(
        "cell", fontName="Helvetica-Bold" if bold else "Helvetica", fontSize=size,
        leading=size+4, textColor=colors.HexColor(color), alignment=2 if right else 0))


def table(headers, rows, widths, numeric=()):
    data = [[line(v, 8, True, "#ffffff", i in numeric) for i,v in enumerate(headers)]]
    for row in rows:
        data.append([line(v, 8, v in ("Paid","Unpaid"),
                          TEAL if v=="Paid" else "#ac412d" if v=="Unpaid" else INK,
                          i in numeric) for i,v in enumerate(row)])
    if len(data)==1:
        data.append([line("None")] + [""]*(len(headers)-1))
    return Table(data, colWidths=[w*180*mm/sum(widths) for w in widths], repeatRows=1,
                 splitInRow=1, style=TableStyle([
        ("BACKGROUND",(0,0),(-1,0),INK), ("ROWBACKGROUNDS",(0,1),(-1,-1),["#f0f4fa","#ffffff"]),
        ("VALIGN",(0,0),(-1,-1),"MIDDLE"), ("TOPPADDING",(0,0),(-1,-1),7),
        ("BOTTOMPADDING",(0,0),(-1,-1),7), ("LINEBELOW",(0,1),(-1,-1),0.4,"#dce3ef")]))


def build(title, subtitle, sections):
    out = BytesIO()
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=13*mm, rightMargin=13*mm,
                            topMargin=25*mm, bottomMargin=21*mm, title=title)
    def frame(c, doc):
        c.setFillColor(colors.HexColor(INK))
        c.setFont("Helvetica-Bold", 15)
        c.drawString(15*mm, A4[1]-15*mm, "FeeFlow")
        c.setFont("Helvetica", 9)
        c.drawRightString(195*mm, A4[1]-15*mm, "Debasis Kamila   /   "+local_today().strftime("%d %b %Y"))
        c.setStrokeColor(colors.HexColor(TEAL))
        c.line(15*mm,A4[1]-19*mm,195*mm,A4[1]-19*mm)
        c.drawString(15*mm,12*mm,"All amounts in INR   /   "+title)
        c.drawRightString(195*mm,12*mm,f"Page {doc.page}")
    story = [line(title,20,True),Spacer(1,6),line(subtitle,10)]
    for heading, data in sections:
        label = line(heading,11,True,TEAL)
        label.keepWithNext = True
        label.spaceBefore, label.spaceAfter = 16, 7
        story += [label, data]
    doc.build(story,onFirstPage=frame,onLaterPages=frame)
    return out.getvalue()


def receipt(p):
    s = p.student
    return build("Payment receipt", f"{p.receipt_number}   /   {s.name}   /   {s.student_id}", [
        ("Payment details", table(["Fee month","Received on","Method","Status","Amount"],
            [[p.month,p.payment_date.strftime("%d %b %Y"),p.payment_method or "Cash","Paid",money(p.amount_paid)]],
            [40,36,33,25,36],[4])),
        ("Student and transaction",table(["Field","Details"],[
            ["Course",s.course],["Email",s.email],["Phone",s.phone],["Transaction ID",p.transaction_id],
            ["Remarks",p.remarks]], [45,135])),
        ("Account at download",table(["Collected","Outstanding"],[[money(s.paid),money(s.pending)]],[90,90],[0,1]))])


def statement(s):
    rows = []
    for row in s.rows:
        p = row["payment"]
        rows.append([row["label"],"Paid" if p else "Unpaid",p.payment_date.strftime("%d %b %Y") if p else "-",
                     p.receipt_number if p else "-",money(row["amount"])])
    return build("Monthly fee statement",f"{s.name}   /   {s.student_id}   /   {s.course}",[
        ("Account summary",table(["Current rate","Paid months","Unpaid months","Collected","Outstanding"],
            [[money(s.monthly_fee),str(s.paid_count),str(len(s.unpaid)),money(s.paid_total),money(s.pending_total)]],
            [35,32,35,38,40],[0,3,4])),
        ("Admission to current month",table(["Fee month","Status","Paid on","Receipt","Fee"],
            rows,[40,25,35,46,34],[4]))])


def report(ctx):
    return build("Financial report","   /   ".join(f"{k}: {v}" for k,v in ctx["applied_filters"]) or "All students",[
        ("Summary",table(["Students","Billed to date","Filtered collections","Outstanding to date"],
            [[str(ctx["report_total_students"]),money(ctx["report_total_fees"]),money(ctx["report_collected"]),money(ctx["report_pending"])]],
            [30,45,52,53],[1,2,3])),
        ("Student balances to date",table(["Student / ID","Course","Unpaid months","Paid","Due"],
            [[r["name"]+" / "+r["student_id"],r["course"],r["unpaid"],money(r["paid_total"]),money(r["pending_total"])]
             for r in ctx["student_rows"]],[43,29,50,29,29],[3,4])),
        ("Payments in fee month order",table(["Fee month","Paid on","Student / ID","Receipt","Method / Ref.","Amount"],
            [[r["fee_month"],r["payment_date"].strftime("%d %b %Y"),r["student_name"]+" / "+r["student_id"],
              r["receipt_number"],r["payment_method"]+" "+r["transaction_id"],money(r["amount_paid"])]
             for r in ctx["payment_rows"]],[32,28,36,34,26,28],[5]))])
