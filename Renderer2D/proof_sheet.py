"""
🔍 A numbered sheet of scene pictures for the AI look-over (Services/AiReview.cs):

    python proof_sheet.py out.jpg picture1 picture2 ... (up to 6)

Each picture is fitted into a 640 x 360 cell (3 across), with its number in a dark box in the corner, so the AI can
answer "picture 4: …". Prints "SHEET: <file>".
"""
import sys

from PIL import Image, ImageDraw, ImageFont

CW, CH, COLS = 640, 360, 3


def main():
    out, files = sys.argv[1], sys.argv[2:]
    if not files:
        raise SystemExit("no pictures")
    rows = (len(files) + COLS - 1) // COLS
    cols = min(COLS, len(files))
    sheet = Image.new("RGB", (cols * CW, rows * CH), (20, 20, 20))
    try:
        font = ImageFont.truetype("arialbd.ttf", 44)
    except OSError:
        font = ImageFont.load_default()
    for i, f in enumerate(files):
        im = Image.open(f).convert("RGB")
        im.thumbnail((CW, CH), Image.LANCZOS)
        x, y = (i % COLS) * CW, (i // COLS) * CH
        sheet.paste(im, (x + (CW - im.width) // 2, y + (CH - im.height) // 2))
        d = ImageDraw.Draw(sheet)
        d.rectangle((x, y, x + 66, y + 58), fill=(0, 0, 0))
        d.text((x + 14, y + 4), str(i + 1), fill=(255, 235, 90), font=font)
        d.rectangle((x, y, x + CW - 1, y + CH - 1), outline=(20, 20, 20), width=2)
    sheet.save(out, quality=88)
    print("SHEET: " + out, flush=True)


if __name__ == "__main__":
    main()
