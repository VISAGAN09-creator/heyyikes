def statement_pdf(owner: str, entries: list[tuple[str, int]]) -> bytes:
    """Build the one-page ASCII PDF for the two built-in fixture layouts."""
    lines = ["SYNTHETIC / NOT A REAL BANK STATEMENT", owner, "December 2026 - INR minor units"]
    lines.extend(f"{label}: {minor}" for label, minor in entries)
    stream = ("BT /F1 12 Tf 40 780 Td 18 TL " +
              " T* ".join(f"({line}) Tj" for line in lines) + " ET").encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 820] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        f"<< /Length {len(stream)} >>\nstream\n".encode() + stream + b"\nendstream",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [b"0000000000 65535 f \n"]
    for i, obj in enumerate(objects, 1):
        offsets.append(f"{len(pdf):010} 00000 n \n".encode())
        pdf.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    start = len(pdf)
    pdf.extend(b"xref\n0 6\n" + b"".join(offsets))
    pdf.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n".encode())
    return bytes(pdf)
