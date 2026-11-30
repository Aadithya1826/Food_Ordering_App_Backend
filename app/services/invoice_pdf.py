import os
import io
import re
import datetime
import logging

logger = logging.getLogger(__name__)


def normalize_order_dict(data: dict) -> dict:
    """
    Normalizes dictionary keys so both camelCase (from frontend JS)
    and snake_case (from backend models) work seamlessly.
    """
    if not isinstance(data, dict):
        return {}
    d = dict(data)
    mappings = {
        'table_number': ['tableNumber', 'table_no', 'tableNo', 'table'],
        'bill_no': ['billNo', 'bill_number', 'billNumber', 'order_id', 'orderId'],
        'customer_name': ['customerName', 'name'],
        'customer_phone': ['customerPhone', 'phone'],
        'total_amount': ['totalAmount', 'total', 'amount'],
        'subtotal': ['subtotalAmount', 'sub_total'],
        'payment_method': ['paymentMethod', 'payment_mode', 'paymentMode', 'method'],
        'date_str': ['dateStr', 'date', 'order_date'],
        'restaurant_name': ['restaurantName', 'restaurant'],
    }
    for target_key, src_keys in mappings.items():
        if d.get(target_key) is None or str(d.get(target_key)).strip() == '':
            for sk in src_keys:
                if d.get(sk) is not None and str(d.get(sk)).strip() != '':
                    d[target_key] = d[sk]
                    break
    return d


def format_table_number(tbl: str) -> str:
    """
    Cleans and standardizes table number representation.
    e.g. 'TB 1', 'Table TB 1', 'Table 1', 'T-01' -> '1'
    """
    if not tbl:
        return "1"
    tbl_str = str(tbl).strip()
    tbl_clean = re.sub(r'^(table\s*tb|table\s*t|table|tb|t)[\s\-_#]*', '', tbl_str, flags=re.IGNORECASE).strip()
    if tbl_clean:
        if tbl_clean.isdigit():
            return str(int(tbl_clean))
        return tbl_clean
    return tbl_str

try:
    from reportlab.lib.pagesizes import portrait
    from reportlab.lib import colors
    from reportlab.pdfgen import canvas
    from reportlab.graphics.shapes import Drawing, Rect, String, Line
    try:
        from reportlab.graphics.barcode import qr
        HAS_QR = True
    except ImportError:
        HAS_QR = False
    HAS_REPORTLAB = True
except ImportError:
    HAS_REPORTLAB = False
    HAS_QR = False
    logger.warning("ReportLab is not installed; using pure-Python PDF generator fallback.")


def _generate_pure_python_invoice_pdf(order_data: dict, output_path: str = None) -> bytes:
    """
    Zero-dependency pure-Python PDF generator that produces a valid PDF-1.4 tax invoice
    even if ReportLab is not installed on the server.
    """
    rest_name = (order_data.get('restaurant_name') or 'DATA UDIPI').upper()
    bill_no = str(order_data.get('bill_no') or order_data.get('order_id') or 'BILL')
    raw_tbl = str(order_data.get('table_number') or '1')
    table_no = format_table_number(raw_tbl)
    cust_phone = str(order_data.get('customer_phone') or '')
    cust_name = str(order_data.get('customer_name') or 'Customer')
    total_amount = float(order_data.get('total_amount') or 0.0)
    subtotal = float(order_data.get('subtotal') or total_amount)
    payment_method = str(order_data.get('payment_method') or 'Cash').upper()
    date_str = str(order_data.get('date_str') or datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S'))
    items = order_data.get('items') or [{'name': 'Dine-In Order', 'quantity': 1, 'price': total_amount}]

    lines = [
        "========================================",
        f"        {rest_name} - TAX INVOICE",
        "         40 YEARS OF EXCELLENCE",
        "  MGR Nagar, Nesapakkam, Chennai - 600078",
        "          GSTIN: 29AAACT1836J1ZC",
        "========================================",
        f"Table No   : {table_no}",
        f"Bill No    : {bill_no}",
        f"Date       : {date_str}",
        f"Customer   : {cust_name} ({cust_phone})",
        "----------------------------------------",
        "ITEMS ORDERED:",
    ]
    for it in items:
        name = str(it.get('name') or 'Item')
        qty = it.get('quantity') or 1
        price = float(it.get('price') or 0.0)
        lines.append(f"  {qty}x {name[:24]:<24} Rs {price * qty:>7.2f}")

    lines.extend([
        "----------------------------------------",
        f"Gross Total     : Rs {subtotal:.2f}",
        f"TOTAL AMOUNT    : Rs {total_amount:.2f}",
        "----------------------------------------",
        f"Payment Mode    : {payment_method} (PAID)",
        "========================================",
        "   Thank you for dining with us!",
        "     Please visit DATA UDIPI again.",
        "========================================",
    ])

    stream_content = "BT\n/F1 10 Tf\n40 760 Td\n15 TL\n"
    for l in lines:
        clean = l.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
        stream_content += f"({clean}) Tj T*\n"
    stream_content += "ET\n"
    stream_bytes = stream_content.encode("latin1", errors="replace")

    pdf = bytearray()
    pdf.extend(b"%PDF-1.4\n")
    offsets = []

    # 1: Catalog
    offsets.append(len(pdf))
    pdf.extend(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")

    # 2: Pages
    offsets.append(len(pdf))
    pdf.extend(b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n")

    # 3: Page
    offsets.append(len(pdf))
    pdf.extend(b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 320 820] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n")

    # 4: Stream
    offsets.append(len(pdf))
    pdf.extend(f"4 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n".encode("ascii"))
    pdf.extend(stream_bytes)
    pdf.extend(b"\nendstream\nendobj\n")

    # 5: Font
    offsets.append(len(pdf))
    pdf.extend(b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>\nendobj\n")

    # xref
    xref_offset = len(pdf)
    pdf.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for off in offsets:
        pdf.extend(f"{off:010d} 00000 n \n".encode("ascii"))

    # trailer
    pdf.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n".encode("ascii"))
    pdf_bytes = bytes(pdf)

    if output_path:
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        with open(output_path, "wb") as f:
            f.write(pdf_bytes)

    return pdf_bytes


def generate_invoice_pdf(order_data: dict, output_path: str = None) -> bytes:
    """
    Generates a pixel-perfect restaurant Tax Invoice PDF matching Data Udipi bill design.
    Falls back gracefully to zero-dependency generator if ReportLab is missing.
    """
    clean_data = normalize_order_dict(order_data)
    if not HAS_REPORTLAB:
        return _generate_pure_python_invoice_pdf(clean_data, output_path=output_path)

    try:
        return _generate_reportlab_invoice_pdf(clean_data, output_path=output_path)
    except Exception as e:
        logger.warning(f"ReportLab PDF generation encountered an error: {e}. Falling back to standard generator.")
        return _generate_pure_python_invoice_pdf(clean_data, output_path=output_path)


def _generate_reportlab_invoice_pdf(order_data: dict, output_path: str = None) -> bytes:
    """
    Generates a pixel-perfect restaurant Tax Invoice PDF matching Data Udipi bill design.
    """
    items = order_data.get('items', [])
    if not items:
        items = [{'name': 'Dine-In Food Order', 'quantity': 1, 'price': float(order_data.get('total_amount', 0.0))}]

    # Calculate dynamic height based on item count
    base_height = 680
    items_height = len(items) * 20
    page_width = 280
    page_height = base_height + items_height

    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(page_width, page_height))

    # Background
    c.setFillColor(colors.HexColor('#FFFFFF'))
    c.rect(0, 0, page_width, page_height, fill=True, stroke=False)

    y = page_height

    # 1. Top Food Banner
    banner_height = 80
    y -= banner_height
    # Draw warm banner background
    c.setFillColor(colors.HexColor('#2A170A'))
    c.rect(0, y, page_width, banner_height, fill=True, stroke=False)

    # Decorative header graphics (warm gradient simulation)
    c.setFillColor(colors.HexColor('#3D200F'))
    c.rect(0, y, page_width, banner_height * 0.4, fill=True, stroke=False)

    # Text overlay "40 YEARS OF EXCELLENCE"
    c.setFont('Helvetica-Bold', 11)
    c.setFillColor(colors.HexColor('#F5EBE1'))
    c.drawCentredString(page_width / 2.0, y + 34, "4 0   Y E A R S   O F   E X C E L L E N C E")

    c.setStrokeColor(colors.HexColor('#D97706'))
    c.setLineWidth(1)
    c.line(40, y + 26, page_width - 40, y + 26)

    # 2. Hanging Logo Signboard
    y -= 20
    # Chains
    c.setStrokeColor(colors.HexColor('#78716C'))
    c.setLineWidth(1.5)
    c.line(page_width / 2.0 - 36, y + 20, page_width / 2.0 - 36, y + 8)
    c.line(page_width / 2.0 + 36, y + 20, page_width / 2.0 + 36, y + 8)

    # Signboard
    sign_w, sign_h = 100, 24
    sign_x = (page_width - sign_w) / 2.0
    sign_y = y - 16
    c.setFillColor(colors.HexColor('#15803D'))
    c.roundRect(sign_x, sign_y, sign_w, sign_h, 4, fill=True, stroke=True)
    c.setStrokeColor(colors.HexColor('#166534'))
    c.setLineWidth(1)
    c.roundRect(sign_x + 2, sign_y + 2, sign_w - 4, sign_h - 4, 3, fill=False, stroke=True)

    c.setFont('Helvetica-Bold', 11)
    c.setFillColor(colors.HexColor('#FFFFFF'))
    c.drawCentredString(page_width / 2.0, sign_y + 7, "DATA UDIPI")

    y = sign_y - 12

    # 3. Location & Legal Details
    c.setFont('Helvetica-Bold', 7.5)
    c.setFillColor(colors.HexColor('#1C1917'))
    c.drawCentredString(page_width / 2.0, y, "Data Udipi : MGR Nagar, Nesapakkam, Chennai, Tamil Nadu 600078")
    y -= 11

    c.setFont('Helvetica-Bold', 8)
    c.drawCentredString(page_width / 2.0, y, "Data Udipi Limited")
    y -= 9

    c.setFont('Helvetica', 6.5)
    c.setFillColor(colors.HexColor('#44403C'))
    c.drawCentredString(page_width / 2.0, y, "Place Of Supply : Data Udipi - 51, Anna Main Rd, Ponnambalam Colony,")
    y -= 8
    c.drawCentredString(page_width / 2.0, y, "MGR Nagar, Nesapakkam, Chennai, Tamil Nadu 600078.")
    y -= 8
    c.drawCentredString(page_width / 2.0, y, "Regd. Office: Chennai.")
    y -= 9

    c.setFont('Helvetica-Bold', 7.5)
    c.setFillColor(colors.HexColor('#1C1917'))
    c.drawCentredString(page_width / 2.0, y, "GSTIN NO: 29AAACT1836J1ZC")
    y -= 14

    # 4. TAX INVOICE Title
    c.setFont('Helvetica-Bold', 11)
    c.drawCentredString(page_width / 2.0, y, "TAX INVOICE")
    y -= 12

    # 5. Metadata Row
    raw_bill = str(order_data.get('bill_no') or order_data.get('order_id') or '1').strip()
    bill_no = raw_bill
    
    date_str = order_data.get('date_str') or datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    raw_table = str(order_data.get('table_number') or '1')
    clean_table = format_table_number(raw_table)
    cust_name = str(order_data.get('customer_name') or 'Customer').strip()
    cust_phone = str(order_data.get('customer_phone') or '')
    clean_phone = ''.join(filter(str.isdigit, cust_phone))[-10:] if cust_phone else ''

    margin = 14
    content_w = page_width - (margin * 2)

    c.setFont('Helvetica-Bold', 7)
    c.drawString(margin, y, "TABLE NO :")
    c.setFont('Helvetica', 7)
    c.drawString(margin + 48, y, clean_table)
    c.drawRightString(page_width - margin, y, date_str)
    y -= 9

    c.setFont('Helvetica-Bold', 7)
    c.drawString(margin, y, "BILL NO :")
    c.setFont('Helvetica', 7)
    c.drawString(margin + 48, y, bill_no)
    y -= 9

    c.setFont('Helvetica-Bold', 6.5)
    c.drawString(margin, y, "CUSTOMER :")
    c.setFont('Helvetica', 6.5)
    c.drawString(margin + 48, y, cust_name)
    y -= 9

    c.setFont('Helvetica-Bold', 6.5)
    c.drawString(margin, y, "MOBILE NO :")
    c.setFont('Helvetica', 6.5)
    c.drawString(margin + 48, y, clean_phone if clean_phone else '-')
    y -= 10

    # Dotted line
    c.setStrokeColor(colors.HexColor('#A8A29E'))
    c.setLineWidth(0.6)
    c.setDash(2, 2)
    c.line(margin, y, page_width - margin, y)
    c.setDash() # reset dash
    y -= 10

    # 6. Items Table Header
    c.setFont('Helvetica-Bold', 7)
    c.setFillColor(colors.HexColor('#1C1917'))
    c.drawString(margin, y, "DESCRIPTION")
    c.drawRightString(page_width - margin - 85, y, "PRICE")
    c.drawRightString(page_width - margin - 45, y, "QTY")
    c.drawRightString(page_width - margin, y, "NET AMT")
    y -= 8

    c.setDash(1.5, 1.5)
    c.line(margin, y, page_width - margin, y)
    c.setDash()
    y -= 11

    # 7. Item Rows
    total_qty = 0
    total_amount = float(order_data.get('total_amount') or 0.0)

    for item in items:
        name = str(item.get('name') or 'Item').upper()
        qty = int(item.get('quantity') or 1)
        price = float(item.get('price') or 0.0)
        net_amt = price * qty
        total_qty += qty

        c.setFont('Helvetica', 7)
        # truncate long item names if needed
        display_name = name[:20] + '..' if len(name) > 22 else name
        c.drawString(margin, y, display_name)
        c.drawRightString(page_width - margin - 85, y, f"₹{price:.2f}")
        c.drawRightString(page_width - margin - 45, y, f"{qty:03d}")
        c.drawRightString(page_width - margin, y, f"₹{net_amt:.2f}")
        y -= 12

    y += 2
    c.setDash(1.5, 1.5)
    c.line(margin, y, page_width - margin, y)
    c.setDash()
    y -= 10

    # 8. Totals Section
    subtotal = float(order_data.get('subtotal') or total_amount)

    c.setFont('Helvetica-Bold', 7)
    c.drawString(margin, y, "GROSS TOTAL :")
    c.drawRightString(page_width - margin, y, f"₹{subtotal:.2f}")
    y -= 10

    # DISCOUNT TOTAL is removed as requested by user

    c.setFont('Helvetica-Bold', 7.5)
    c.drawString(margin, y, "TOTAL INVOICE AMOUNT :")
    c.drawRightString(page_width - margin, y, f"₹{total_amount:.2f}")
    y -= 14

    # 9. Payment & Delivery
    c.setFont('Helvetica-Bold', 9.5)
    c.drawString(margin, y, "PAYMENT & DELIVERY")
    y -= 11

    pay_method = str(order_data.get('payment_method') or 'CASH').upper()
    c.setFont('Helvetica-Bold', 7)
    c.drawString(margin, y, pay_method)
    c.drawRightString(page_width - margin, y, f"₹{total_amount:.2f}")
    y -= 12

    # TOTAL RECEIVED AMOUNT is removed as requested by user

    c.setFont('Helvetica', 6.5)
    c.drawString(margin, y, f"NO OF ITEMS : {len(items):02d}")
    y -= 8
    c.drawString(margin, y, f"TOTAL QTY : {float(total_qty):.2f}")
    y -= 14

    # 10. Footer Disclaimer Notes
    c.setFont('Helvetica', 5.5)
    c.setFillColor(colors.HexColor('#57534E'))
    c.drawCentredString(page_width / 2.0, y, "No return / exchange on prepared food items.")
    y -= 7
    c.drawCentredString(page_width / 2.0, y, "Thank you for dining with us!")
    y -= 7
    c.drawCentredString(page_width / 2.0, y, "Call to Action: Love what's in? Explore more from Instagram")
    y -= 7
    c.drawCentredString(page_width / 2.0, y, "Rewards: DATA UDIPI REWARDS - Scan for loyalty points and offers.")
    y -= 7
    c.drawCentredString(page_width / 2.0, y, "Billing Provider: Digital billing powered by Razorpay")
    y -= 14

    # 11. Follow Us & QR Code
    c.setFont('Helvetica-Bold', 8.5)
    c.setFillColor(colors.HexColor('#1C1917'))
    c.drawCentredString(page_width / 2.0, y, "Follow Us On")
    y -= 6

    qr_size = 62
    qr_x = (page_width - qr_size) / 2.0
    qr_y = y - qr_size

    # Generate QR Code
    if HAS_QR:
        try:
            qr_code = qr.QrCodeWidget('https://www.instagram.com/data_udipi_restaurant/')
            qr_bounds = qr_code.getBounds()
            qr_w = qr_bounds[2] - qr_bounds[0]
            qr_h = qr_bounds[3] - qr_bounds[1]

            d = Drawing(qr_size, qr_size, transform=[qr_size / qr_w, 0, 0, qr_size / qr_h, 0, 0])
            d.add(qr_code)
            from reportlab.graphics import renderPDF
            renderPDF.draw(d, c, qr_x, qr_y)
        except Exception:
            pass

    y = qr_y - 12
    c.setFont('Helvetica-Bold', 7.5)
    c.setFillColor(colors.HexColor('#BE185D'))
    c.drawCentredString(page_width / 2.0, y, "@DATA_UDIPI_RESTAURANT")
    y -= 8

    # Instagram bottom gradient bar
    c.setFillColor(colors.HexColor('#E1306C'))
    c.rect(0, 0, page_width, 4, fill=True, stroke=False)
    c.setFillColor(colors.HexColor('#F77737'))
    c.rect(page_width * 0.5, 0, page_width * 0.5, 4, fill=True, stroke=False)

    c.showPage()
    c.save()

    pdf_bytes = buffer.getvalue()
    if output_path:
        with open(output_path, 'wb') as f:
            f.write(pdf_bytes)

    return pdf_bytes

if __name__ == '__main__':
    sample_order = {
        'restaurant_name': 'Data Udipi',
        'table_number': '4',
        'customer_name': 'REGISTERED',
        'customer_phone': '9840810585',
        'bill_no': 'DU104-100034372TE',
        'date_str': '2026-08-20 14:12:19',
        'total_amount': 75.0,
        'subtotal': 75.0,
        'discount': 0.0,
        'payment_method': 'Cash',
        'items': [
            {'name': 'CHAPPATHI KURUMA', 'quantity': 1, 'price': 75.0}
        ]
    }
    pdf_data = generate_invoice_pdf(sample_order, 'static/sample_invoice.pdf')
    print('Generated PDF successfully! Size:', len(pdf_data), 'bytes')
