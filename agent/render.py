"""Отрисовка слайдов карусели 1080×1350 (формат 4:5) в JPEG."""
import os

from PIL import Image, ImageDraw, ImageFont

W, H = 1080, 1350
PAD = 96

# Палитра
BG_DARK = (16, 42, 32)
BG_LIGHT = (245, 247, 244)
ACCENT = (52, 211, 120)
WHITE = (255, 255, 255)
INK = (20, 32, 26)
MUTED_DARK = (170, 200, 185)
MUTED_LIGHT = (95, 110, 102)

FONT_CANDIDATES = {
    True: ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
           "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"],
    False: ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/dejavu/DejaVuSans.ttf"],
}
HANDLE = os.getenv("IG_HANDLE", "")  # например @darkhan.systems — пишется внизу слайдов


def font(size: int, bold: bool = True):
    for p in FONT_CANDIDATES[bold]:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def wrap(draw, text: str, fnt, max_w: int) -> list[str]:
    lines = []
    for para in str(text).split("\n"):
        words, cur = para.split(), ""
        for w in words:
            test = (cur + " " + w).strip()
            if draw.textlength(test, font=fnt) <= max_w:
                cur = test
            else:
                if cur:
                    lines.append(cur)
                cur = w
        lines.append(cur)
    return lines


def fit_text(draw, text, max_w, max_h, start, minimum, bold=True, spacing=1.25):
    """Подбирает размер шрифта, чтобы текст влез в блок."""
    size = start
    while size >= minimum:
        f = font(size, bold)
        lines = wrap(draw, text, f, max_w)
        h = int(len(lines) * size * spacing)
        if h <= max_h:
            return f, lines, size
        size -= 4
    f = font(minimum, bold)
    return f, wrap(draw, text, f, max_w), minimum


def draw_lines(draw, lines, fnt, size, x, y, fill, spacing=1.25):
    for ln in lines:
        draw.text((x, y), ln, font=fnt, fill=fill)
        y += int(size * spacing)
    return y


def footer(draw, idx, total, dark):
    col = MUTED_DARK if dark else MUTED_LIGHT
    f = font(30, False)
    if HANDLE:
        draw.text((PAD, H - PAD), HANDLE, font=f, fill=col, anchor="ls")
    draw.text((W - PAD, H - PAD), f"{idx}/{total}", font=f, fill=col, anchor="rs")
    if idx < total:
        draw.text((W - PAD, H - PAD - 50), "листай →", font=font(30, True),
                  fill=ACCENT, anchor="rs")


def cover(title, rubric, idx, total):
    im = Image.new("RGB", (W, H), BG_DARK)
    d = ImageDraw.Draw(im)
    d.ellipse((W - 520, -260, W + 340, 600), fill=(22, 58, 44))
    if rubric:
        f = font(30, True)
        tw = d.textlength(rubric.upper(), font=f)
        d.rounded_rectangle((PAD, 170, PAD + tw + 48, 230), 30, fill=ACCENT)
        d.text((PAD + 24, 200), rubric.upper(), font=f, fill=BG_DARK, anchor="lm")
    f, lines, size = fit_text(d, title, W - 2 * PAD, 760, 104, 56)
    y = draw_lines(d, lines, f, size, PAD, 300, WHITE, 1.18)
    d.rectangle((PAD, y + 40, PAD + 140, y + 52), fill=ACCENT)
    footer(d, idx, total, True)
    return im


def content(heading, body, idx, total):
    im = Image.new("RGB", (W, H), BG_LIGHT)
    d = ImageDraw.Draw(im)
    d.text((PAD, 150), f"{idx - 1:02d}", font=font(40, True), fill=ACCENT)
    fh, hl, hs = fit_text(d, heading, W - 2 * PAD, 360, 72, 44)
    y = draw_lines(d, hl, fh, hs, PAD, 230, INK, 1.2) + 50
    fb, bl, bs = fit_text(d, body, W - 2 * PAD, H - y - 260, 54, 30, bold=False, spacing=1.45)
    draw_lines(d, bl, fb, bs, PAD, y, (50, 62, 56), 1.45)
    footer(d, idx, total, False)
    return im


def cta(text, idx, total):
    im = Image.new("RGB", (W, H), BG_DARK)
    d = ImageDraw.Draw(im)
    f, lines, size = fit_text(d, text, W - 2 * PAD, 600, 80, 44)
    y0 = (H - len(lines) * int(size * 1.2)) // 2 - 80
    draw_lines(d, lines, f, size, PAD, y0, WHITE, 1.2)
    by = H - 380
    d.rounded_rectangle((PAD, by, W - PAD, by + 110), 55, fill=ACCENT)
    d.text((W // 2, by + 55), "Сохраните, чтобы не потерять", font=font(38, True),
           fill=BG_DARK, anchor="mm")
    footer(d, idx, total, True)
    return im


def render_carousel(post: dict, out_dir: str) -> list[str]:
    """Рисует все слайды поста, возвращает пути к файлам (относительно корня репо)."""
    os.makedirs(out_dir, exist_ok=True)
    slides = post.get("slides", [])[:8]
    total = len(slides) + 2
    images = [cover(post["title"], post.get("rubric", ""), 1, total)]
    for i, s in enumerate(slides, start=2):
        images.append(content(s.get("heading", ""), s.get("body", ""), i, total))
    images.append(cta(post.get("cta") or "Если было полезно — поделитесь с тем, "
                      "кому это сэкономит время", total, total))
    paths = []
    for i, im in enumerate(images, start=1):
        p = os.path.join(out_dir, f"{i:02d}.jpg")
        im.save(p, "JPEG", quality=92)  # Instagram API принимает только JPEG
        paths.append(p)
    return paths
