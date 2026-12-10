"""A small dependency-free PDF table writer for approval sheets and registers.

It writes standard Helvetica text in landscape A4 pages. Characters outside Latin-1
(for example the rupee sign) are replaced, so amounts are printed with "Rs.".
"""


def _escape(text):
    text = str(text if text is not None else "").replace("₹", "Rs.").replace("→", "->").replace("−", "-").replace("–", "-").replace("—", "-").replace("·", "-").replace("×", "x")
    text = text.encode("latin-1", "replace").decode("latin-1")
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _fit(text, width_pt, size):
    text = str(text if text is not None else "")
    limit = max(1, int(width_pt / (size * 0.5)))
    return text if len(text) <= limit else text[: max(1, limit - 1)] + "~"


def table_pdf(title, meta, headers, data, footer=(), widths=None, size=7):
    page_w, page_h, margin = 842, 595, 28
    usable = page_w - 2 * margin
    widths = widths or [usable / len(headers)] * len(headers)
    scale = usable / sum(widths)
    widths = [w * scale for w in widths]
    line_h = size + 4
    pages, ops = [], []
    y = [0]

    def new_page():
        if ops:
            pages.append("\n".join(ops))
        ops.clear()
        y[0] = page_h - margin
        ops.append(f"BT /F2 12 Tf {margin} {y[0] - 12} Td ({_escape(title)}) Tj ET")
        y[0] -= 22
        for line in meta:
            ops.append(f"BT /F1 8 Tf {margin} {y[0] - 8} Td ({_escape(line)}) Tj ET")
            y[0] -= 11
        y[0] -= 4
        row(headers, bold=True)

    def row(values, bold=False):
        x = margin
        ops.append(f"0.85 G {margin} {y[0] - line_h + 2} m {margin + usable} {y[0] - line_h + 2} l S 0 G")
        for value, width in zip(values, widths):
            ops.append(f"BT /{'F2' if bold else 'F1'} {size} Tf {x + 2:.1f} {y[0] - size:.1f} Td ({_escape(_fit(value, width - 4, size))}) Tj ET")
            x += width
        y[0] -= line_h

    new_page()
    for values in data:
        if y[0] < margin + line_h * 2:
            new_page()
        row(values)
    y[0] -= 6
    for line in footer:
        if y[0] < margin + 12:
            new_page()
        ops.append(f"BT /F1 8 Tf {margin} {y[0] - 8} Td ({_escape(line)}) Tj ET")
        y[0] -= 12
    pages.append("\n".join(ops))

    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None,
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
    kids = []
    for content in pages:
        stream = content.encode("latin-1")
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode("latin-1") + stream + b"\nendstream")
        content_id = len(objects)
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {page_w} {page_h}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_id} 0 R >>")
        kids.append(len(objects))
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(f'{k} 0 R' for k in kids)}] /Count {len(kids)} >>"
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(out))
        body = obj if isinstance(obj, bytes) else obj.encode("latin-1")
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)
