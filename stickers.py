# stickers.py - makes printable QR stickers for each machine.
import io
import socket
from pathlib import Path

import qrcode
from PIL import Image, ImageDraw, ImageFont


def local_app_url(port: int = 8502) -> str:
    """The laptop's Wi-Fi address, so phones on the same Wi-Fi can open the app."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # no data is sent; this only picks the network card
        ip = s.getsockname()[0]
        s.close()
    except OSError:
        ip = "localhost"
    return f"http://{ip}:{port}"


def machine_link(app_url: str, machine_id: int) -> str:
    return f"{app_url.rstrip('/')}/?m={machine_id}"


def _font(size):
    try:
        return ImageFont.truetype("arial.ttf", size)
    except OSError:
        return ImageFont.load_default(size=size)


def sticker(machine_name: str, factory_name: str, link: str) -> Image.Image:
    qr = qrcode.make(link, box_size=10, border=2).convert("RGB").resize((500, 500))
    img = Image.new("RGB", (600, 780), "white")
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 599, 779], outline="black", width=4)
    icon_file = Path(__file__).parent / "kaizo.png"
    if icon_file.exists():
        icon = Image.open(icon_file).convert("RGBA").resize((50, 50), Image.LANCZOS)
        img.paste(icon, (212, 20), icon)
        draw.text((325, 45), "Kaizo", font=_font(40), fill="black", anchor="mm")
    else:
        draw.text((300, 45), "Kaizo", font=_font(40), fill="black", anchor="mm")
    draw.text((300, 95), machine_name, font=_font(48), fill="black", anchor="mm")
    img.paste(qr, (50, 130))
    draw.text((300, 665), "Machine band? Scan karo", font=_font(30), fill="black", anchor="mm")
    draw.text((300, 710), "Scan to report a problem", font=_font(24), fill="black", anchor="mm")
    draw.text((300, 750), factory_name, font=_font(20), fill="gray", anchor="mm")
    return img


def worker_poster(factory_name: str) -> Image.Image:
    """A4 poster to stick on the factory wall: how workers use Kaizo."""
    w, h = 1240, 1754
    img = Image.new("RGB", (w, h), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([20, 20, w - 21, h - 21], outline="black", width=6)
    d.text((w // 2, 130), "Kaizo", font=_font(110), fill="black", anchor="mm")
    d.text((w // 2, 230), "Machine band? 10 second mein report karo", font=_font(46), fill="black", anchor="mm")

    steps = [
        ("1", "Machine pe laga QR sticker", "phone camera se SCAN karo"),
        ("2", "Problem chuno", "Belt / Motor / Oil leak / Noise / Garam / Other"),
        ("3", "Apna naam likho", "photo optional hai"),
        ("4", "SUBMIT dabao", "phir 'Send on WhatsApp' dabao"),
        ("5", "Machine theek ho gayi?", "dobara SCAN karo > 'Mark FIXED'"),
    ]
    y = 340
    for num, title, sub in steps:
        d.ellipse([90, y, 210, y + 120], outline="black", width=6)
        d.text((150, y + 60), num, font=_font(70), fill="black", anchor="mm")
        d.text((260, y + 35), title, font=_font(54), fill="black", anchor="lm")
        d.text((260, y + 95), sub, font=_font(36), fill="dimgray", anchor="lm")
        y += 220

    d.text((w // 2, h - 230), "Koi login nahi. Koi app download nahi.", font=_font(44), fill="black", anchor="mm")
    d.text((w // 2, h - 160), "Machine chalu rahegi, toh kaam chalu rahega.", font=_font(40), fill="black", anchor="mm")
    d.text((w // 2, h - 80), factory_name, font=_font(34), fill="gray", anchor="mm")
    return img


def png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def pdf_bytes(images: list[Image.Image]) -> bytes:
    buf = io.BytesIO()
    images[0].save(buf, format="PDF", save_all=True, append_images=images[1:])
    return buf.getvalue()
