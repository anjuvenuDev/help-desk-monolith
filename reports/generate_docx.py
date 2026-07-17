from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import html
import struct


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "HelpDesk_Ticketing_System_Report.docx"

SCREENSHOTS = [
    ("live-dashboard.png", "Dashboard view screenshot", "Figure 1: Dashboard showing queue health and SLA risk."),
    ("live-ticket-workspace.png", "Ticket workspace screenshot", "Figure 2: Ticket workspace with role-based ticket operations."),
    ("live-new-ticket.png", "New ticket form screenshot", "Figure 3: Customer ticket intake form."),
]


def esc(text):
    return html.escape(text, quote=True)


def png_size(path):
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Not a PNG file: {path}")
    width, height = struct.unpack(">II", data[16:24])
    return width, height


def rpr(bold=False, italic=False, size=24):
    parts = ['<w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/>']
    if bold:
        parts.append("<w:b/>")
    if italic:
        parts.append("<w:i/>")
    parts.append(f'<w:sz w:val="{size}"/><w:szCs w:val="{size}"/></w:rPr>')
    return "".join(parts)


def ppr(align=None, before=0, after=120, indent_left=None, hanging=None):
    parts = [f'<w:pPr><w:spacing w:before="{before}" w:after="{after}"/>']
    if indent_left is not None or hanging is not None:
        attrs = []
        if indent_left is not None:
            attrs.append(f'w:left="{indent_left}"')
        if hanging is not None:
            attrs.append(f'w:hanging="{hanging}"')
        parts.append(f"<w:ind {' '.join(attrs)}/>")
    if align:
        parts.append(f'<w:jc w:val="{align}"/>')
    parts.append("</w:pPr>")
    return "".join(parts)


def para(text="", align=None, bold=False, italic=False, before=0, after=120, size=24):
    return (
        "<w:p>"
        + ppr(align=align, before=before, after=after)
        + "<w:r>"
        + rpr(bold=bold, italic=italic, size=size)
        + f"<w:t>{esc(text)}</w:t></w:r></w:p>"
    )


def rich_para(runs, align=None, before=0, after=120):
    xml = ["<w:p>", ppr(align=align, before=before, after=after)]
    for text, bold, italic in runs:
        xml.append("<w:r>")
        xml.append(rpr(bold=bold, italic=italic))
        xml.append(f"<w:t>{esc(text)}</w:t></w:r>")
    xml.append("</w:p>")
    return "".join(xml)


def bullet(text):
    return (
        "<w:p>"
        + ppr(before=0, after=60, indent_left=720, hanging=360)
        + "<w:r>"
        + rpr()
        + "<w:t>-</w:t></w:r><w:r>"
        + rpr()
        + f"<w:t xml:space=\"preserve\"> {esc(text)}</w:t></w:r></w:p>"
    )


def page_break():
    return '<w:p><w:r><w:br w:type="page"/></w:r></w:p>'


def cell(text, width, bold=False, align=None):
    return (
        f'<w:tc><w:tcPr><w:tcW w:w="{width}" w:type="dxa"/>'
        '<w:tcBorders><w:top w:val="single" w:sz="8" w:space="0" w:color="000000"/>'
        '<w:left w:val="single" w:sz="8" w:space="0" w:color="000000"/>'
        '<w:bottom w:val="single" w:sz="8" w:space="0" w:color="000000"/>'
        '<w:right w:val="single" w:sz="8" w:space="0" w:color="000000"/></w:tcBorders>'
        '<w:vAlign w:val="top"/></w:tcPr>'
        + para(text, align=align, bold=bold, before=0, after=0)
        + "</w:tc>"
    )


def table(rows, widths):
    xml = ['<w:tbl><w:tblPr><w:tblW w:w="0" w:type="auto"/>'
           '<w:tblBorders><w:top w:val="single" w:sz="8" w:color="000000"/>'
           '<w:left w:val="single" w:sz="8" w:color="000000"/>'
           '<w:bottom w:val="single" w:sz="8" w:color="000000"/>'
           '<w:right w:val="single" w:sz="8" w:color="000000"/>'
           '<w:insideH w:val="single" w:sz="8" w:color="000000"/>'
           '<w:insideV w:val="single" w:sz="8" w:color="000000"/></w:tblBorders></w:tblPr>'
           '<w:tblGrid>']
    for width in widths:
        xml.append(f'<w:gridCol w:w="{width}"/>')
    xml.append("</w:tblGrid>")
    for row in rows:
        xml.append("<w:tr>")
        for idx, value in enumerate(row):
            text, bold, align = value if isinstance(value, tuple) else (value, False, None)
            xml.append(cell(text, widths[idx], bold=bold, align=align))
        xml.append("</w:tr>")
    xml.append("</w:tbl>")
    xml.append(para("", after=120))
    return "".join(xml)


def header_block():
    return "".join([
        para("Sri Sivasubramaniya Nadar College of Engineering, Kalavakkam - 603 110", align="center", bold=True, after=40),
        para("(An Autonomous Institution, Affiliated to Anna University, Chennai)", align="center", size=22, after=40),
        para("Department of Computer Science and Engineering", align="center", after=40),
        para("5 Year Integrated M. Tech (CSE) - 7th Semester", align="center", bold=True, before=120, after=40),
        para("ICS1761 MICROSERVICES", align="center", bold=True, after=200),
    ])


def image_para(rid, path):
    width_px, height_px = png_size(path)
    cx = int(6.6 * 914400)
    cy = int(cx * height_px / width_px)
    return f'''
<w:p>{ppr(align="center", before=80, after=40)}
  <w:r>{rpr()}<w:drawing>
    <wp:inline distT="0" distB="0" distL="0" distR="0">
      <wp:extent cx="{cx}" cy="{cy}"/>
      <wp:effectExtent l="0" t="0" r="0" b="0"/>
      <wp:docPr id="{rid}" name="Picture {rid}"/>
      <wp:cNvGraphicFramePr><a:graphicFrameLocks noChangeAspect="1"/></wp:cNvGraphicFramePr>
      <a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">
        <pic:pic>
          <pic:nvPicPr><pic:cNvPr id="{rid}" name="{esc(path.name)}"/><pic:cNvPicPr/></pic:nvPicPr>
          <pic:blipFill><a:blip r:embed="rId{rid}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>
          <pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm><a:prstGeom prst="rect"/></pic:spPr>
        </pic:pic>
      </a:graphicData></a:graphic>
    </wp:inline>
  </w:drawing></w:r>
</w:p>'''


def build_document_xml():
    body = []
    body.append(header_block())
    body.append(table([
        [("Lab Assignment", True, "center"), ("Title", True, "center"), ("Date", True, "center")],
        [("1", False, "center"), ("Design of Monolith Applications", False, "center"), ("03.07.26", False, "center")],
    ], [1900, 4200, 1300]))
    body.append(table([
        [("CO", True, "center"), ("KL", True, "center")],
        [("CO1", False, "center"), ("K3", False, "center")],
    ], [1200, 1200]))
    body.append(para("Question", align="center", bold=True, before=160, after=100))
    body.append(rich_para([
        ("Choose one application and design and build a monolith, single deployable application. "
         "The application is a starting point for creating microservices. The selected application is ", False, False),
        ("Help Desk Ticketing System", True, False),
        (", which adds workflow states and role-based behavior.", False, False),
    ]))
    body.append(para("Core Requirements", bold=True, before=160, after=80))
    for item in [
        "Roles: customer, agent, supervisor.",
        "Create and track support tickets.",
        "Status flow: open, in progress, resolved, closed.",
        "Assign tickets to agents.",
        "Comment threads on each ticket.",
        "Priority levels and basic SLA timers.",
    ]:
        body.append(bullet(item))
    body.append(para("Additional Complexity Implemented", bold=True, before=120, after=80))
    for item in [
        "Tickets move through enforced workflow states.",
        "Different roles act on the same ticket record differently.",
        "Time-based priority handling is shown through SLA countdown, risk, and breach indicators.",
    ]:
        body.append(bullet(item))

    body.append(page_break())
    body.append(header_block())
    body.append(para("Report", align="center", bold=True, before=80, after=120))
    sections = [
        ("1. Aim", "To design and implement a monolithic Help Desk Ticketing System that supports ticket creation, tracking, role-specific actions, agent assignment, comments, workflow status transitions, and SLA-based priority handling in a single deployable browser application."),
        ("2. Project Overview", "The project is implemented as a browser-based monolith using HTML, CSS, and JavaScript. All functional modules are delivered together as one deployable unit, and browser localStorage is used for persistence. This structure keeps the user interface, workflow rules, validation, ticket data, role behavior, comments, history, and dashboard logic inside one application boundary."),
    ]
    for title, text in sections:
        body.append(para(title, bold=True, before=140, after=70))
        body.append(para(text))
    body.append(para("3. Technology Stack", bold=True, before=140, after=70))
    body.append(table([
        [("Layer", True, "center"), ("Technology Used", True, "center"), ("Purpose", True, "center")],
        ["Frontend", "HTML, CSS, JavaScript", "Application structure, styling, and interaction logic."],
        ["Persistence", "Browser localStorage", "Stores role selection, tickets, comments, status, and history locally."],
        ["Deployment", "Static web application / Docker Nginx image", "Runs as a single deployable monolith."],
    ], [1700, 2600, 3100]))
    body.append(para("4. Main Entities", bold=True, before=140, after=70))
    body.append(table([
        [("Entity", True, "center"), ("Important Fields", True, "center"), ("Description", True, "center")],
        ["Ticket", "id, title, customer, category, priority, status, assignedTo, description", "Represents a support request raised by a customer."],
        ["Comment", "author, role, message, createdAt", "Stores discussion entries for each ticket."],
        ["History", "actor, action, createdAt", "Maintains an audit trail of workflow and assignment changes."],
        ["User Role", "customer, agent, supervisor", "Controls what actions are available for the selected user type."],
    ], [1500, 3400, 2500]))
    for title, text in [
        ("5. Workflow Design", "The ticket lifecycle follows the sequence open, in progress, resolved, and closed. Customers can create tickets, add comments, and close resolved tickets. Agents can pick up open tickets, move tickets to in progress, resolve issues, and close resolved tickets. Supervisors can assign tickets to agents, override ownership, close tickets, and reopen closed work when needed."),
        ("6. Monolith Characteristics", "The system is a monolith because the complete help desk workflow is packaged and deployed as one application. Ticket intake, dashboard reporting, role permissions, workflow transitions, comments, and local data persistence are not split into separate services. This makes the application suitable as a first implementation before identifying future microservice boundaries."),
    ]:
        body.append(para(title, bold=True, before=140, after=70))
        body.append(para(text))
    body.append(para("7. Business Rules and Validation", bold=True, before=140, after=70))
    for item in [
        "Ticket creation requires a title, requester, category, priority, and description.",
        "State transitions are restricted by role and current ticket status.",
        "Priority determines SLA duration: low is 72 hours, medium is 48 hours, high is 24 hours, and urgent is 8 hours.",
        "The dashboard highlights active workload, urgent tickets, assigned tickets, SLA risk, and breached tickets.",
        "Every ticket stores comments and history to support traceability.",
    ]:
        body.append(bullet(item))

    body.append(page_break())
    body.append(header_block())
    body.append(para("Application Screenshots", align="center", bold=True, before=80, after=120))
    screenshot_sections = [
        ("8. Dashboard View", "The dashboard summarizes queue health with metrics for active workload, SLA breaches, urgent tickets, and assigned tickets. It also displays the SLA risk queue and recent activity logs."),
        ("9. Ticket Workspace View", "The ticket workspace lists tickets and displays details for the selected ticket. Supervisors can inspect status, SLA details, comments, history, assignment, and available workflow actions."),
        ("10. New Ticket View", "The new ticket form captures the requester, category, priority, title, and description. Required fields ensure that a ticket cannot be created without the core information needed by the support team."),
    ]
    for idx, ((img_name, _alt, caption), (title, text)) in enumerate(zip(SCREENSHOTS, screenshot_sections), start=1):
        body.append(para(title, bold=True, before=140, after=70))
        body.append(para(text))
        body.append(image_para(idx, ROOT / "screenshots" / img_name))
        body.append(para(caption, align="center", italic=True, after=120))
    body.append(para("11. Result", bold=True, before=140, after=70))
    body.append(para("The Help Desk Ticketing System was designed and implemented as a monolithic application. The application satisfies the required CRUD, workflow, permission, dashboard, comment, assignment, and SLA tracking features for the selected lab assignment."))
    body.append(para("12. Conclusion", bold=True, before=140, after=70))
    body.append(para("The monolithic implementation demonstrates how related modules can be built together before decomposition into microservices. The project provides a clear starting point for identifying future service boundaries while preserving a working application with complete help desk functionality."))

    return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
  xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
  xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"
  xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
  xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture">
  <w:body>
    {''.join(body)}
    <w:sectPr>
      <w:pgSz w:w="12240" w:h="15840"/>
      <w:pgMar w:top="1080" w:right="1152" w:bottom="1080" w:left="1152" w:header="720" w:footer="720" w:gutter="0"/>
    </w:sectPr>
  </w:body>
</w:document>'''


def write_docx():
    content_types = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Default Extension="png" ContentType="image/png"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
  <Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>
  <Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/>
</Types>'''
    rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>'''
    doc_rels_items = [
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/live-dashboard.png"/>',
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/live-ticket-workspace.png"/>',
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/live-new-ticket.png"/>',
    ]
    doc_rels = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  {"".join(doc_rels_items)}
</Relationships>'''
    styles = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
    <w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/><w:sz w:val="24"/><w:szCs w:val="24"/></w:rPr>
  </w:style>
</w:styles>'''
    core = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <dc:title>Help Desk Ticketing System Report</dc:title>
  <dc:creator>Codex</dc:creator>
  <cp:lastModifiedBy>Codex</cp:lastModifiedBy>
</cp:coreProperties>'''
    app = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"><Application>Codex</Application></Properties>'''

    with ZipFile(OUT, "w", ZIP_DEFLATED) as docx:
        docx.writestr("[Content_Types].xml", content_types)
        docx.writestr("_rels/.rels", rels)
        docx.writestr("word/_rels/document.xml.rels", doc_rels)
        docx.writestr("word/document.xml", build_document_xml())
        docx.writestr("word/styles.xml", styles)
        docx.writestr("docProps/core.xml", core)
        docx.writestr("docProps/app.xml", app)
        for img_name, _alt, _caption in SCREENSHOTS:
            img_path = ROOT / "screenshots" / img_name
            docx.write(img_path, f"word/media/{img_name}")


if __name__ == "__main__":
    write_docx()
    print(OUT)
