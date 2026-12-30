"""Generate fictional test PDFs. No account data or bank artwork is used."""
import argparse
import io
from pathlib import Path

import pypdfium2
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

BANNER = "SYNTHETIC / NOT A REAL BANK STATEMENT"
SBI = [
    [BANNER, "Format SBI Account TESTFERN Currency INR", "Period 2026-12-01 2026-12-31",
     "Opening 100.00", "Txn Date Value Date Description Ref Debit Credit Balance",
     "01/12/2026 02/12/2026 Studio stipend REF100 - 50.00 150.00",
     "02/12/2026 02/12/2026 Corner cafe REF101 10.00 - 140.00", "Continued breakfast"],
    ["Txn Date Value Date Description Ref Debit Credit Balance",
     "02/12/2026 02/12/2026 Corner cafe breakfast REF102 10.00 - 130.00", "Closing 130.00"],
]
OVERLAP = [[BANNER, "Format SBI Account TESTFERN Currency INR", "Period 2026-12-02 2026-12-31",
            "Opening 140.00", "Txn Date Value Date Description Ref Debit Credit Balance",
            "02/12/2026 02/12/2026 Corner cafe breakfast REF102 10.00 - 130.00",
            "03/12/2026 03/12/2026 Books REF103 5.50 - 124.50", "Closing 124.50"]]
HDFC = [[BANNER, "Format HDFC Account TESTJADE Currency INR", "Period 2026-12-01 2026-12-31",
         "Opening -40.00", "Date Narration Ref Value Date Withdrawal Deposit Closing Balance",
         "04/12/2026 Design work PAY900 05/12/2026 - 100.00 60.00",
         "05/12/2026 Market PAY901 05/12/2026 20.25 - 39.75", "Closing 39.75"]]
ICICI = [[BANNER, "Format ICICI Account TESTMINT Currency INR", "Period 2026-12-01 2026-12-31",
          "Opening 50.00", "Date Ref Remarks Amount Type Balance",
          "08/12/2026 PAY802 Bus ticket 12.50 DR 77.50",
          "07/12/2026 PAY801 Project fee 40.00 CR 90.00", "Closing 77.50"]]


def make_pdf(pages, scanned=(), password=None):
    buf = io.BytesIO()
    pdf = canvas.Canvas(buf, pagesize=(700,800), invariant=1, encrypt=password)
    for index, lines in enumerate(pages):
        if index in scanned:
            with pypdfium2.PdfDocument(make_pdf([lines])) as native:
                image = native[0].render(scale=2.5).to_pil().copy()
            pdf.drawImage(ImageReader(image), 0,0,700,800)
        else:
            pdf.setFont("Helvetica", 14)
            for n, line in enumerate(lines):
                pdf.drawString(30,750-26*n,line)
        pdf.showPage()
    pdf.save()
    return buf.getvalue()


def examples():
    return {
        "sbi-native.pdf": make_pdf(SBI),
        "sbi-overlap.pdf": make_pdf(OVERLAP),
        "hdfc-native.pdf": make_pdf(HDFC),
        "icici-scan.pdf": make_pdf(ICICI,scanned={0}),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    output = parser.parse_args().directory
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, data in examples().items():
        (output/name).write_bytes(data)
