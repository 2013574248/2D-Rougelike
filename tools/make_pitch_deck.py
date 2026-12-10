"""生成「加长版」路演 PPT：按新叙事结构（整体想法 → 追踪与瞄准 → 其它系统 → 主循环 → 组合）。

用法：
    ./.venv-dev/Scripts/python.exe tools/make_pitch_deck.py

产物：
    demo/裂界炉心_路演_加长版.pptx

这一版的口径：
- **不放 demo 视频**，每处 demo 都留一个 16:9 的虚线方块（写着编号 + 这段要证明什么），
  以后把 GIF 塞进去，版面不用动；
- 标题用矢量字体（微软雅黑 Bold），不再用放大后会糊的像素字；
- 所有坐标走统一栅格，生成时跑三道检查：文字不溢出、文本框互不重叠、不压页脚。
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
OUT_DIR = ROOT / "demo"
BUILD_DIR = ROOT / ".render_check" / "deck_build"
OUT_NAME = "裂界炉心_路演_加长版.pptx"

# ---------------------------------------------------------------- 配色（取自游戏）
BG_DEEP = (10, 12, 18)
FLOOR_TILE = ASSETS / "tiles" / "floor_rust.png"
CYAN = RGBColor(0x6E, 0xE2, 0xC8)
GOLD = RGBColor(0xF2, 0xC1, 0x4E)
TEXT = RGBColor(0xE6, 0xEC, 0xF4)
MUTED = RGBColor(0x93, 0xA4, 0xB8)
DIM = RGBColor(0x5F, 0x72, 0x88)
PANEL = RGBColor(0x15, 0x1A, 0x24)
PANEL_LINE = RGBColor(0x2A, 0x33, 0x40)
CODE_BG = RGBColor(0x0C, 0x0F, 0x15)
CODE_FG = RGBColor(0xB7, 0xC7, 0xD9)
CODE_COMMENT = RGBColor(0x6B, 0x7F, 0x96)
DEMO_BG = RGBColor(0x11, 0x16, 0x1E)

BODY_FONT = "微软雅黑"
CODE_FONT = "Consolas"
CJK_FONT_FILE = Path(r"C:\Windows\Fonts\msyh.ttc")
MONO_FONT_FILE = Path(r"C:\Windows\Fonts\consola.ttf")

# ---------------------------------------------------------------- 栅格
SLIDE_W, SLIDE_H = 13.333, 7.5
MARGIN = 0.62
CONTENT_W = SLIDE_W - 2 * MARGIN            # 12.093
FOOTER_LINE = 6.62

DEMO_W = 6.36                               # 16:9 → 高 3.5775
DEMO_H = DEMO_W * 9 / 16
LEFT_COL_W = CONTENT_W - DEMO_W - 0.30      # 左侧文字栏宽 5.43

_issues: list[str] = []
_state = {"index": 0, "total": 0}


# ---------------------------------------------------------------- 字体度量

def _font(name: str, size_pt: float):
    path = MONO_FONT_FILE if name == CODE_FONT else CJK_FONT_FILE
    px = max(6, int(round(size_pt * 96 / 72)))
    try:
        return ImageFont.truetype(str(path), px)
    except OSError:
        return ImageFont.truetype(str(CJK_FONT_FILE), px)


_FONT_CACHE: dict[tuple[str, int], object] = {}


def _char_widths(text: str, name: str, size_pt: float) -> float:
    """按字符类型分别量宽：ASCII 走 Consolas，中文走微软雅黑。

    代码块里混着中文注释时，只用 Consolas 的量宽会**低估**：
    PowerPoint 会拿中文字体兜底，中文字形比半角宽得多 —— 于是出现「代码跑出框外」。
    """
    latin = _font_cache(CODE_FONT, size_pt)
    cjk = _font_cache(BODY_FONT, size_pt)
    total = 0.0
    for char in text:
        font = cjk if ord(char) > 0x2E80 else latin
        total += font.getlength(char)
    return total


def _font_cache(name: str, size_pt: float):
    key = (name, int(round(size_pt * 10)))
    font = _FONT_CACHE.get(key)
    if font is None:
        font = _font(name, size_pt)
        _FONT_CACHE[key] = font
    return font


def _wrap(text: str, font, max_px: int | None) -> list[str]:
    lines: list[str] = []
    for paragraph_text in text.split(chr(10)):
        if max_px is None:
            lines.append(paragraph_text)
            continue
        line = ""
        for char in paragraph_text:
            if font.getlength(line + char) > max_px and line:
                lines.append(line)
                line = char
            else:
                line += char
        lines.append(line)
    return lines


# ---------------------------------------------------------------- pptx 基础件

def set_font(run, name: str, size: float, bold: bool = False,
             color: RGBColor | None = None) -> None:
    run.font.name = name
    run.font.size = Pt(size)
    run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color
    rpr = run._r.get_or_add_rPr()
    for tag in ("ea", "cs"):
        node = rpr.find(f"{{http://schemas.openxmlformats.org/drawingml/2006/main}}{tag}")
        if node is None:
            from lxml import etree
            node = etree.SubElement(
                rpr, f"{{http://schemas.openxmlformats.org/drawingml/2006/main}}{tag}")
        node.set("typeface", name)


def textbox(slide, x, y, w, h, *, anchor=MSO_ANCHOR.TOP, wrap=True):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.word_wrap = wrap
    frame.vertical_anchor = anchor
    frame.margin_left = 0
    frame.margin_right = 0
    frame.margin_top = 0
    frame.margin_bottom = 0
    return box


def paragraph(frame, chunks, *, size: float = 14, first: bool = False,
              space_after: float = 6, line: float = 1.30, align=PP_ALIGN.LEFT,
              font: str = BODY_FONT):
    para = frame.paragraphs[0] if first else frame.add_paragraph()
    para.alignment = align
    para.space_after = Pt(space_after)
    para.line_spacing = line
    if isinstance(chunks, str):
        chunks = [(chunks, TEXT, False)]
    for text, color, bold in chunks:
        run = para.add_run()
        run.text = text
        set_font(run, font, size, bold, color)
    return para


def panel(slide, x, y, w, h, *, fill=PANEL, line=PANEL_LINE, radius=0.05,
          width=1.0, dashed=False):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(x), Inches(y),
                                   Inches(w), Inches(h))
    shape.adjustments[0] = radius
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.color.rgb = line
    shape.line.width = Pt(width)
    if dashed:
        shape.line.dash_style = 4          # DASH
    shape.shadow.inherit = False
    shape.text_frame.text = ""
    return shape


def rule(slide, x, y, w, color=PANEL_LINE, width=1.0):
    line = slide.shapes.add_connector(1, Inches(x), Inches(y), Inches(x + w), Inches(y))
    line.line.color.rgb = color
    line.line.width = Pt(width)
    return line


# ---------------------------------------------------------------- 组件

def title_block(slide, kicker: str, title: str, subtitle: str | None = None) -> float:
    box = textbox(slide, MARGIN, 0.50, CONTENT_W, 0.26)
    paragraph(box.text_frame, [(kicker, CYAN, True)], size=10.5, first=True,
              space_after=0, line=1.0)

    box = textbox(slide, MARGIN, 0.78, CONTENT_W, 0.70, anchor=MSO_ANCHOR.MIDDLE)
    paragraph(box.text_frame, [(title, TEXT, True)], size=29, first=True,
              space_after=0, line=1.0)

    rule(slide, MARGIN, 1.50, CONTENT_W, PANEL_LINE, 0.9)
    bottom = 1.62
    if subtitle:
        box = textbox(slide, MARGIN, 1.58, CONTENT_W, 0.28)
        paragraph(box.text_frame, [(subtitle, MUTED, False)], size=11.5, first=True,
                  space_after=0, line=1.0)
        bottom = 2.10
    return bottom


"""已录好的 demo 片段：按编号挂上去，没有的继续留虚线占位。"""
DEMO_MEDIA = {
    "①": "demo/chase_basic.gif",
    "②": "demo/chase_moving.gif",
    "③": "demo/nav_detour.gif",
    "④": "demo/lead_contrast.gif",
    "⑤": "demo/lock_targets.gif",
    "⑧": "demo/chain_lightning.gif",
    "⑨": "demo/element_swap.gif",
    "⑩": "demo/hazard_bite.gif",
    "⑪": "demo/mirror_reflect.gif",
    "⑫": "demo/boss_phases.gif",
    "⑭": "demo/core_loop.gif",
    "⑮": "demo/boss_fight.gif",
}


def demo_slot(slide, x, y, label: str, claim: str, *, note: str = "",
              media: str | None = None) -> None:
    """demo 位：有录好的片段就贴上去，没有就留 16:9 虚线占位方块。

    贴图时按原始比例装进方块（左右分屏那种超宽片段会被居中留边），
    编号标签永远压在左上角，方便对照讲稿。
    """
    from PIL import Image as _Image

    key = label.replace("DEMO", "").strip()
    path = Path(media) if media else Path(DEMO_MEDIA.get(key, ""))
    if path.is_file():
        with _Image.open(path) as probe:
            image_w, image_h = probe.size
        aspect = image_w / max(1, image_h)
        # 上下各留一条：顶部放编号标签（不压在游戏 HUD 上），底部放备注
        head_strip = 0.34
        foot_strip = 0.0
        slot_h = DEMO_H - head_strip - foot_strip
        slot_aspect = DEMO_W / slot_h
        if aspect >= slot_aspect:
            picture_w, picture_h = DEMO_W, DEMO_W / aspect
        else:
            picture_h, picture_w = slot_h, slot_h * aspect
        picture_x = x + (DEMO_W - picture_w) / 2
        picture_y = y + head_strip + (slot_h - picture_h) / 2
        panel(slide, x, y, DEMO_W, DEMO_H, fill=RGBColor(0x0C, 0x0F, 0x15),
              line=PANEL_LINE, radius=0.02, width=0.9)
        slide.shapes.add_picture(str(path), Inches(picture_x), Inches(picture_y),
                                 width=Inches(picture_w), height=Inches(picture_h))
        tag = panel(slide, x + 0.04, y + 0.03, 1.06, 0.26,
                    fill=RGBColor(0x16, 0x1E, 0x28), line=CYAN, radius=0.10, width=1.0)
        frame = tag.text_frame
        frame.word_wrap = False
        frame.margin_top = 0
        frame.margin_bottom = 0
        paragraph(frame, [(label, CYAN, True)], size=9, first=True, space_after=0,
                  line=1.0, align=PP_ALIGN.CENTER)
        gap_below = (y + DEMO_H) - (picture_y + picture_h)
        if False:      # 有片子就不在下面写说明文字（用户要求：画面下不要文字）
            # 大块空白：说明 + 备注分两段写进去
            box = textbox(slide, x + 0.34, picture_y + picture_h + 0.16,
                          DEMO_W - 0.68, 0.46)
            paragraph(box.text_frame, [(claim, MUTED, False)], size=11, first=True,
                      space_after=0, line=1.12, align=PP_ALIGN.CENTER)
            if note:
                box = textbox(slide, x + 0.34, picture_y + picture_h + 0.66,
                              DEMO_W - 0.68, 0.34)
                paragraph(box.text_frame, [(note, DIM, False)], size=9.5, first=True,
                          space_after=0, line=1.05, align=PP_ALIGN.CENTER)
        # 有片子就一律不写说明文字（用户要求：画面下面不要文字）
        return

    shaped = panel(slide, x, y, DEMO_W, DEMO_H, fill=DEMO_BG,
                   line=RGBColor(0x3A, 0x46, 0x56), radius=0.02, width=1.1, dashed=True)

    tag = panel(slide, x + 0.20, y + 0.20, 1.16, 0.30,
                fill=RGBColor(0x18, 0x20, 0x2A), line=CYAN, radius=0.10, width=1.0)
    frame = tag.text_frame
    frame.word_wrap = False
    frame.margin_top = 0
    frame.margin_bottom = 0
    paragraph(frame, [(label, CYAN, True)], size=9.5, first=True, space_after=0,
              line=1.0, align=PP_ALIGN.CENTER)

    box = textbox(slide, x + 0.30, y + DEMO_H / 2 - 0.50, DEMO_W - 0.60, 0.32)
    paragraph(box.text_frame, [("DEMO 待录制", RGBColor(0x3E, 0x4A, 0x5A), True)],
              size=13, first=True, space_after=0, line=1.0, align=PP_ALIGN.CENTER)

    box = textbox(slide, x + 0.34, y + DEMO_H / 2 - 0.12, DEMO_W - 0.68, 0.60)
    paragraph(box.text_frame, [(claim, MUTED, False)], size=11.5, first=True,
              space_after=0, line=1.15, align=PP_ALIGN.CENTER)

    if note:
        box = textbox(slide, x + 0.34, y + DEMO_H - 0.58, DEMO_W - 0.68, 0.36)
        paragraph(box.text_frame, [(note, DIM, False)], size=9.5, first=True,
                  space_after=0, line=1.05, align=PP_ALIGN.CENTER)
    del shaped


def code_panel(slide, x, y, w, h, lines: list[str], *, title: str | None = None,
               size: float = 10.5) -> None:
    if title:
        box = textbox(slide, x, y - 0.26, w, 0.22)
        paragraph(box.text_frame, [(title, DIM, False)], size=9.5, first=True,
                  space_after=0, line=1.0)
    box = panel(slide, x, y, w, h, fill=CODE_BG, line=PANEL_LINE, radius=0.02, width=0.9)
    frame = box.text_frame
    frame.word_wrap = False
    frame.margin_left = Inches(0.14)
    frame.margin_right = Inches(0.10)
    frame.margin_top = Inches(0.09)
    frame.margin_bottom = Inches(0.06)
    for index, line in enumerate(lines):
        para = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        para.space_after = Pt(0)
        para.line_spacing = 1.20
        if "#" in line:
            code, comment = line.split("#", 1)
            for text, color in ((code, CODE_FG), ("#" + comment, CODE_COMMENT)):
                run = para.add_run()
                run.text = text
                set_font(run, CODE_FONT, size, False, color)
        else:
            run = para.add_run()
            run.text = line
            set_font(run, CODE_FONT, size, False, CODE_FG)


def bullet_list(slide, x, y, w, h, items, *, size: float = 13.5, gap: float = 10,
                marker=CYAN) -> None:
    box = textbox(slide, x, y, w, h)
    frame = box.text_frame
    for index, item in enumerate(items):
        first = index == 0
        para = frame.paragraphs[0] if first else frame.add_paragraph()
        para.space_after = Pt(gap)
        para.line_spacing = 1.26
        if isinstance(item, tuple):
            head, body = item
            run = para.add_run()
            run.text = "▪ "
            set_font(run, BODY_FONT, size, True, marker)
            run = para.add_run()
            run.text = head
            set_font(run, BODY_FONT, size, True, TEXT)
            if body:
                run = para.add_run()
                run.text = "　" + body
                set_font(run, BODY_FONT, size - 1.5, False, MUTED)
        else:
            run = para.add_run()
            run.text = "▪ "
            set_font(run, BODY_FONT, size, True, marker)
            run = para.add_run()
            run.text = item
            set_font(run, BODY_FONT, size - 0.5, False, TEXT)


def stat_row(slide, x, y, w, stats, *, size: float = 16) -> None:
    count = len(stats)
    gap = 0.14
    card_w = (w - gap * (count - 1)) / count
    for index, (value, label) in enumerate(stats):
        cx = x + index * (card_w + gap)
        panel(slide, cx, y, card_w, 0.94, fill=CODE_BG)
        box = textbox(slide, cx + 0.06, y + 0.12, card_w - 0.12, 0.38)
        paragraph(box.text_frame, [(value, GOLD, True)], size=size, first=True,
                  space_after=0, line=1.0, align=PP_ALIGN.CENTER)
        box = textbox(slide, cx + 0.06, y + 0.58, card_w - 0.12, 0.26)
        paragraph(box.text_frame, [(label, MUTED, False)], size=9, first=True,
                  space_after=0, line=1.0, align=PP_ALIGN.CENTER)


def note_bar(slide, x, y, w, head: str, body: str, *, color=GOLD, height=0.72) -> None:
    panel(slide, x, y, w, height, fill=CODE_BG)
    box = textbox(slide, x + 0.24, y + 0.12, w - 0.48, height - 0.22)
    paragraph(box.text_frame, [(head, color, True), (body, MUTED, False)],
              size=11, first=True, space_after=0, line=1.16)


def data_table(slide, x, y, w, h, rows, widths=None, *, size: float = 10.5) -> None:
    table = slide.shapes.add_table(len(rows), len(rows[0]), Inches(x), Inches(y),
                                   Inches(w), Inches(h)).table
    if widths:
        total = sum(widths)
        for index, share in enumerate(widths):
            table.columns[index].width = Inches(w * share / total)
    for r, row in enumerate(rows):
        for c, value in enumerate(row):
            cell = table.cell(r, c)
            cell.text = ""
            cell.fill.solid()
            cell.fill.fore_color.rgb = (RGBColor(0x22, 0x2C, 0x3A) if r == 0 else
                                        RGBColor(0x17, 0x1E, 0x28) if r % 2 else
                                        RGBColor(0x12, 0x17, 0x20))
            frame = cell.text_frame
            frame.word_wrap = True
            paragraph(frame, [(value, CYAN if r == 0 else TEXT, r == 0)], size=size,
                      first=True, space_after=0, line=1.05,
                      align=PP_ALIGN.LEFT if c == 0 else PP_ALIGN.CENTER)


def footer(slide, evidence: str) -> None:
    rule(slide, MARGIN, FOOTER_LINE, CONTENT_W, PANEL_LINE, 0.75)
    box = textbox(slide, MARGIN, FOOTER_LINE + 0.10, CONTENT_W - 1.05, 0.28)
    paragraph(box.text_frame, [(evidence, DIM, False)], size=9, first=True,
              space_after=0, line=1.0)
    box = textbox(slide, SLIDE_W - MARGIN - 0.95, FOOTER_LINE + 0.10, 0.95, 0.28)
    paragraph(box.text_frame, [(f"{_state['index']:02d} / {_state['total']:02d}", DIM, False)],
              size=9, first=True, space_after=0, line=1.0, align=PP_ALIGN.RIGHT)


# ---------------------------------------------------------------- 背景

def build_backgrounds() -> dict[str, Path]:
    width, height = 2560, 1440
    tile = Image.open(FLOOR_TILE).convert("RGB")
    tile = tile.resize((tile.width * 2, tile.height * 2), Image.NEAREST)
    base = Image.new("RGB", (width, height), BG_DEEP)
    for y in range(0, height, tile.height):
        for x in range(0, width, tile.width):
            base.paste(tile, (x, y))
    base = base.convert("RGBA")

    def finish(image: Image.Image, veil: int, vignette: float, accent: bool) -> Image.Image:
        image = Image.alpha_composite(image, Image.new("RGBA", image.size, (10, 12, 18, veil)))
        mask = Image.new("L", image.size, 0)
        draw = ImageDraw.Draw(mask)
        draw.ellipse([-width * 0.20, -height * 0.32, width * 1.20, height * 1.32], fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(170))
        dark = Image.new("RGBA", image.size, (6, 8, 12, 238))
        image = Image.composite(image, dark, mask.point(lambda v: int(v * vignette)))
        draw = ImageDraw.Draw(image)
        inset = 24
        draw.rectangle([inset, inset, width - inset, height - inset],
                       outline=(50, 58, 72, 255), width=3)
        if accent:
            draw.rectangle([inset, inset, inset + 240, inset + 6], fill=(0x6E, 0xE2, 0xC8, 240))
        return image

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    paths = {}
    for name, (veil, vignette, accent) in {
        "body": (176, 0.70, False),
        "cover": (128, 0.52, True),
        "chapter": (198, 0.80, True),
    }.items():
        image = finish(base, veil, vignette, accent).convert("RGB")
        path = BUILD_DIR / f"bg_{name}.png"
        image.save(path)
        paths[name] = path
    return paths


# ---------------------------------------------------------------- 版面检查

def audit(prs: Presentation) -> list[str]:
    problems: list[str] = []
    emu = 914400
    for index, slide in enumerate(prs.slides, start=1):
        boxes: list[tuple[float, float, float, float, object]] = []
        for shape in slide.shapes:
            if shape.shape_type == 13:            # PICTURE（背景）
                continue
            left = shape.left / emu
            top = shape.top / emu
            right = left + shape.width / emu
            bottom = top + shape.height / emu
            if top < FOOTER_LINE - 0.05 <= bottom:
                problems.append(f"第 {index} 页：有元素压到页脚线（{top:.2f}–{bottom:.2f}in）")
            if shape.has_text_frame and shape.text_frame.text.strip():
                boxes.append((left, top, right, bottom, shape))

        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                if (a[0] < b[2] - 0.03 and b[0] < a[2] - 0.03
                        and a[1] < b[3] - 0.03 and b[1] < a[3] - 0.03):
                    problems.append(
                        f"第 {index} 页：文本框重叠「{a[4].text_frame.text[:12]}」"
                        f" × 「{b[4].text_frame.text[:12]}」")

        for left, top, right, bottom, shape in boxes:
            frame = shape.text_frame
            box_w = (right - left) - (frame.margin_left or 0) / emu \
                - (frame.margin_right or 0) / emu
            box_h = (bottom - top) - (frame.margin_top or 0) / emu \
                - (frame.margin_bottom or 0) / emu
            wrap = bool(frame.word_wrap)
            need_h = 0.0
            widest = 0.0
            for para in frame.paragraphs:
                text = "".join(run.text for run in para.runs)
                if not text:
                    continue
                font_name = next((run.font.name for run in para.runs if run.font.name), BODY_FONT)
                size = max((float(run.font.size.pt) for run in para.runs if run.font.size),
                           default=12.0)
                # 逐字符量宽（ASCII 走等宽、中文走雅黑），否则中文注释会被低估、代码就出框
                if wrap:
                    font = _font(font_name, size)
                    lines = _wrap(text, font, int(box_w * 96))
                    widest = max(widest, max(font.getlength(line) for line in lines) / 96)
                else:
                    lines = [text]
                    widest = max(widest, _char_widths(text, font_name, size) / 96)
                need_h += len(lines) * size * 1.36 / 72
                need_h += (para.space_after.pt if para.space_after else 0) / 72
            if need_h > box_h + 0.04:
                problems.append(f"第 {index} 页：文字高度溢出（需要 {need_h:.2f} / 框 "
                                f"{box_h:.2f}in）「{frame.text[:14]}」")
            # 代码块留 6% 安全边：PowerPoint 里中文走雅黑兜底，实际比量出来的更宽一点
            if not wrap and widest > box_w * 0.94:
                problems.append(f"第 {index} 页：文字宽度只剩 {box_w - widest:.2f}in 余量"
                                f"（{widest:.2f} / 框 {box_w:.2f}in）「{frame.text[:20]}」")
    return problems


# ---------------------------------------------------------------- 页面

def add_slide(prs, backgrounds, kind="body"):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    slide.shapes.add_picture(str(backgrounds[kind]), 0, 0,
                             width=Inches(SLIDE_W), height=Inches(SLIDE_H))
    _state["index"] += 1
    return slide


def add_notes(slide, text: str) -> None:
    slide.notes_slide.notes_text_frame.text = text


def s_cover(prs, backgrounds):
    slide = add_slide(prs, backgrounds, "cover")
    box = textbox(slide, MARGIN, 1.45, 9.0, 0.30)
    paragraph(box.text_frame, [("2026 · 独立开发 · 加长版（28 页 · 约 15 分钟）", CYAN, True)],
              size=11.5, first=True, space_after=0, line=1.0)

    box = textbox(slide, MARGIN, 1.86, 10.0, 1.24, anchor=MSO_ANCHOR.MIDDLE)
    paragraph(box.text_frame, [("裂界炉心", TEXT, True)], size=60, first=True,
              space_after=0, line=1.0)

    box = textbox(slide, MARGIN, 3.24, 10.0, 0.32)
    paragraph(box.text_frame, [("R I F T C O R E", GOLD, True)], size=13, first=True,
              space_after=0, line=1.0)

    box = textbox(slide, MARGIN, 3.74, 10.6, 1.05)
    frame = box.text_frame
    paragraph(frame, [("俯视角自动攻击 Roguelike", TEXT, True)], size=20, first=True,
              space_after=8, line=1.15)
    paragraph(frame, [("Python 3.13 + pygame 2.6.1　·　480×270 像素画布　·　"
                       "60 Hz 固定步长　·　免安装 exe", MUTED, False)],
              size=12.5, space_after=0, line=1.2)

    panel(slide, MARGIN, 5.06, 8.10, 0.92, fill=CODE_BG)
    box = textbox(slide, MARGIN + 0.26, 5.24, 7.55, 0.60)
    paragraph(box.text_frame, [("这一版只讲程序：", GOLD, True),
                               ("从「怪物怎么追人」讲到「这些系统怎么拼成一局」，每段都留了 demo 位。",
                                MUTED, False)],
              size=11, first=True, space_after=0, line=1.15)
    footer(slide, "演示素材：本版只留占位方块（16:9），录制完成后直接替换，版面不动")
    add_notes(slide, "（约 15 秒）\n开场：这是一个俯视角自动攻击 Roguelike。"
                     "加长版，我按「一个核心问题 → 几个系统 → 拼起来」讲。")


def s_chapter(prs, backgrounds, number: str, title: str, lines: list[str], demos: str,
              notes: str):
    slide = add_slide(prs, backgrounds, "chapter")
    box = textbox(slide, MARGIN, 1.88, 3.2, 1.45)
    paragraph(box.text_frame, [(number, RGBColor(0x2C, 0x3A, 0x46), True)], size=72,
              first=True, space_after=0, line=0.95)

    box = textbox(slide, MARGIN, 3.44, 11.2, 0.66)
    paragraph(box.text_frame, [(title, TEXT, True)], size=31, first=True,
              space_after=0, line=1.05)

    rule(slide, MARGIN, 4.20, 3.2, CYAN, 1.4)

    box = textbox(slide, MARGIN, 4.38, 9.8, 1.30)
    frame = box.text_frame
    for index, line in enumerate(lines):
        paragraph(frame, [(line, MUTED, False)], size=12.5, first=(index == 0),
                  space_after=7, line=1.24)

    box = textbox(slide, MARGIN, 5.96, 11.4, 0.28)
    paragraph(box.text_frame, [(demos, DIM, False)], size=10, first=True,
              space_after=0, line=1.0)
    footer(slide, "章节页")
    add_notes(slide, notes)


def s_intro(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "01 / 整体想法", "玩家只做三件事：走位、构筑、读预警")
    bullet_list(slide, MARGIN, top, LEFT_COL_W, 3.30, [
        ("攻击是自动的", "火力由构筑决定，不靠手速；玩家不做操作精度，只做决策。"),
        ("一房十几秒", "刷怪 → 清场 → 开门 → 结算，路线随机，功能房穿插。"),
        ("难度锚在成长机会", "按「变强过几次」缩放，不按时间：挂机不会更难，变强才会。"),
        ("所以技术重心", "不在「玩家输入」，而在敌人怎么找人、子弹怎么找怪、地上哪里危险。"),
    ], size=13, gap=13)
    demo_slot(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.06, "DEMO ⓪",
              "一房完整战斗：自动开火 + 走位 + 清场开门", note="完整版在「组合」一章")
    stat_row(slide, MARGIN, top + 3.46, CONTENT_W, [
        ("16", "个模块"), ("17.0k", "行 app.py"), ("33", "把武器"), ("234", "条道具"),
        ("36", "种敌人"), ("612", "条用例"),
    ])
    footer(slide, "数字取自当前仓库：src/riftcore/*.py、data/*.json、tests/*.py（26 个测试文件 / 612 条用例）")
    add_notes(slide, "（约 30 秒）\n一句话：玩家不做操作精度。所以技术重心从「输入」挪到了三件事——"
                     "敌人怎么找人、子弹怎么找怪、地上哪里危险。后面整份 PPT 就按这三件事展开。")


def s_chase_basic(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "02 / 追踪 ① 最简情形", "一个朝静止目标走过去的怪物",
                      subtitle="整章从这一行开始：方向 = 目标位置 − 自己位置。")
    code_panel(slide, MARGIN, top + 0.12, LEFT_COL_W, 1.62, [
        "# 每只怪的每帧",
        "to_player = player.position - self.position",
        "self.facing = to_player.normalize()",
        "step = self.facing * self.speed * dt",
        "self._move_with_slide(room, step.x, step.y, self.facing)",
    ], title="Enemy.update() 的骨架")
    bullet_list(slide, MARGIN, top + 1.98, LEFT_COL_W, 2.28, [
        ("只有方向不够", "直接改坐标会穿墙、会走出房间，所以位移统一走 _move_with_slide。"),
        ("滑行", "两个轴分别试探：能过就过；都挡就沿障碍切向滑开，不会贴死。"),
        ("最小间距", "贴到玩家身上会被推开，否则方向向量归零、武器也瞄不到它。"),
    ], size=12, gap=10)
    demo_slot(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.06, "DEMO ①",
              "一只怪直线走向站着的玩家（叠速度箭头）")
    footer(slide, "实现：src/riftcore/app.py 的 Enemy.update() / _move_with_slide() / _separate_from_player()")
    add_notes(slide, "（约 40 秒）\n第一层最简单：方向就是两点相减。但立刻遇到两个工程问题——"
                     "直接改坐标会穿墙，所以要「带滑行的移动」；贴到玩家身上会让方向归零，所以要留最小间距。")


def s_chase_moving(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "03 / 追踪 ② 目标在动", "距离控制、横向绕行，以及「承诺」")
    bullet_list(slide, MARGIN, top, LEFT_COL_W, 2.15, [
        ("保持距离", "首领有站位偏好区间（默认 96–150px）：太远压近、太近后撤，再加横向绕行。"),
        ("出手瞬间重锁", "冲锋兵蓄力 0.30s，出手那一刻按玩家当时位置重算方向，冲约 145px。"),
        ("被打断就没意义", "蓄力/冲刺期间只吃 25% 击退；冲刺开始就不取消，代价记在恢复期。"),
    ], size=12, gap=11)
    code_panel(slide, MARGIN, top + 2.56, LEFT_COL_W, 1.55, [
        "# 冲锋兵：出手瞬间再锁一次方向",
        "aim = player.position - self.position",
        "self.dash_velocity = aim.normalize() * CHARGER_DASH_SPEED",
        "self.hit_stun = max(self.hit_stun, CHARGER_WALL_STUN)",
    ], title="charger 的分支")
    demo_slot(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.06, "DEMO ②",
              "玩家一直在走，三只怪跟着；冲锋兵出手瞬间锁方向，"
              "金色圈是它锁住的位置——人已经走开，冲锋从旁边过去",
              note="实测：出手时锁定点与玩家现位差 50px，冲锋线到玩家的垂距 38px（半径和 ≈14px）")
    footer(slide, "常量：CHARGER_DASH_SPEED 320 / CHARGER_KNOCKBACK_SCALE 0.25 / CHARGER_WALL_STUN 1.0 / ENEMY_WINDUP[\"charger\"] 0.30")
    add_notes(slide, "（约 45 秒）\n目标会动以后，出现三种行为：保持距离、横向绕行、出手瞬间重锁。"
                     "第三个最反直觉——挨打就停的冲锋，在玩家火力猛的时候永远冲不过来。")


def s_pathfind_algorithm(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "07 / 追踪 ③ 绕柱子 · 算法",
                      "8 邻接 A*：从开局到拉直，正文不到 20 行")
    code_panel(slide, MARGIN, top + 0.06, CONTENT_W, 3.40, [
        "# src/riftcore/nav.py · NavGrid.path()（回溯细节省略）",
        "start_cell = self.nearest_walkable(start)     # 起点被膨胀格占住时取最近的空格",
        "goal_cell = self.nearest_walkable(goal)",
        "heap = [(_octile(goal_col - start_col, goal_row - start_row), start_index)]",
        "while heap:",
        "    _, current = heapq.heappop(heap)          # 每次取 f = g + h 最小的格子",
        "    if current == goal_index:",
        "        break",
        "    for dcol, drow, step in _NEIGHBORS:        # 8 邻接：直走 1、斜走 √2",
        "        if blocked[nindex]:",
        "            continue",
        "        if dcol and drow and (blocked[cy * cols + ncol] or blocked[nrow * cols + cx]):",
        "            continue                          # 禁止贴着柱子斜穿过去",
        "        if current_cost + step < cost[nindex]:",
        "            cost[nindex] = current_cost + step",
        "            came_from[nindex] = current",
        "            heapq.heappush(heap, (cost[nindex] + _octile(...), nindex))",
        "points = [self.center(col, row) for col, row in 回溯(came_from, goal_index)]",
        "return self.simplify(start, points)           # 视线可达就跳过中间点（拉直）",
    ], size=9.0)
    bullet_list(slide, MARGIN, top + 3.62, CONTENT_W, 1.00, [
        ("启发式用八方向真实距离", "_octile(dx, dy) = dx + dy + (√2 − 2) × min(dx, dy)，可采纳，"
                             "所以 A* 找到的就是网格上的最短路径。"),
        ("膨胀 + 拉直", "障碍按「敌人半径 + 8px」膨胀，格子中心落在膨胀区就算不可走；"
                    "最后用视线采样跳点，走的是折线不是锯齿。"),
    ], size=11, gap=8)
    footer(slide, "网格：8px 一格 → 房间 444×224 上是 55×28 格；实测单次求解 ≈1ms，每帧最多重算 2 条")
    add_notes(slide, "（约 55 秒）这一页是算法本体：8 邻接 A*，两道禁止条件——不可走的格子、"
                     "以及贴着柱子斜穿；最后一步是把格子路径拉直。")


def s_chase_pathfind(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "08 / 追踪 ③ 绕柱子 · 接入",
                      "算法之外，真正难的是「什么时候用」",
                      subtitle="以前只有「卡住了随机侧移一小段」，遇到长墙、凹角就一直贴着柱子磨。")
    code_panel(slide, MARGIN, top + 0.12, LEFT_COL_W, 2.05, [
        "# Enemy._nav_direction()：只在视线被挡时接管",
        "if grid.has_line(self.position, goal):",
        "    return fallback          # 看得见就直线追",
        "if stale and cache.spend():  # 每帧最多重算 2 条",
        "    self.nav_path = grid.path(self.position, goal)",
        "step = self.nav_path[0] - self.position",
        "return step.normalize()",
    ], title="nav.py 的调用面", size=9.8)
    bullet_list(slide, MARGIN, top + 2.42, LEFT_COL_W, 1.85, [
        ("8px 网格 + 膨胀", "障碍按「半径 + 8px」膨胀；网格太粗会把 30px 的门洞误判成墙。"),
        ("8 邻接 A*", "禁止贴角斜穿；路径再拉直，走的是折线不是锯齿。"),
        ("代价", "单次求解 ≈1ms；同屏 11 只怪时整帧逻辑更新仍只有 0.24ms。"),
    ], size=11.5, gap=8)
    demo_slot(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.06, "DEMO ③",
              "长墙只留一个门洞：怪自己爬上去穿过去", note="已录好：demo/nav_detour.gif")
    footer(slide, "实现：src/riftcore/nav.py（NAV_CELL 8 / NAV_CLEARANCE 8 / 每帧 2 次 / 间隔 0.40s）；用例：tests/test_nav.py 13 条")
    add_notes(slide, "（约 50 秒）\n这是这次新做的部分。两个关键取舍：网格要细到 8px，"
                     "否则柱子之间 30px 的缝会被判成不可通行；路径只在看不见玩家时接管，"
                     "视线一通立刻恢复直线追击，所以绕完柱子那一下很干脆。")


def s_lead(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "09 / 预判 ④ 提前量", "打横移的怪，要往它「将要去哪」打")
    code_panel(slide, MARGIN, top + 0.12, LEFT_COL_W, 2.10, [
        "# 用位置差分估目标速度，再迭代求飞行时间",
        "velocity = (enemy.position - previous).normalize() * enemy.speed",
        "flight = distance / projectile_speed",
        "for _ in range(2):",
        "    aim = enemy.position + velocity * flight",
        "    flight = (aim - origin).length() / projectile_speed",
        "return enemy.position + velocity * flight",
    ], title="Enemy._lead_target()", size=9.8)
    bullet_list(slide, MARGIN, top + 2.47, LEFT_COL_W, 1.85, [
        ("连解两次", "飞行时间依赖落点、落点又依赖飞行时间，迭代两次就收敛。"),
        ("从枪口算起", "武器模块绕着玩家转，方向必须从枪口算，否则整体横移一个轨道半径。"),
        ("三种弹体", "直线弹 / 预判弹（带箭头）/ 追踪弹（homing 用 lerp 限转向率）。"),
    ], size=11.5, gap=8)
    demo_slot(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.06, "DEMO ④",
              "同一把慢弹枪、同一个横移靶：左边关掉提前量，弹道全落在靶子后面；右边开启预判，"
              "落点（金色圈）压在靶子将要去的位置。",
              note="实测：关提前量 0 命中 0 伤害 / 开提前量 2 命中 48 伤害（2.5 秒内）")
    footer(slide, "实现：Enemy._lead_target()（迭代 2 次）、Projectile.update() 的 homing 转向、弹体美术族 line / aimed / homing")
    add_notes(slide, "（约 45 秒）\n提前量做和不做差别巨大：弹速慢时打横移的怪基本打不中。"
                     "做法是位置差分估速度再迭代两次解飞行时间。另一个坑：方向要从枪口算起。")


def s_lock(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "10 / 锁定 ⑤ 玩家武器", "四把武器怎么决定「打谁」")
    code_panel(slide, MARGIN, top + 0.12, LEFT_COL_W, 2.42, [
        "candidates = [e for e in enemies if 在射程内]",
        "free = [e for e in candidates if id(e) not in claimed]",
        "pool = free or candidates          # 先排除别的槽已锁定的",
        "if preferred_target_id >= 0:  pool = 标记目标优先",
        "pool = self._prefer_clear_line(pool, player_position)",
        "enemy = min(pool, key=到玩家距离平方)",
        "aim_point = self._lead_target(muzzle, enemy)",
    ], title="WeaponSlot 的瞄准链路", size=9.8)
    bullet_list(slide, MARGIN, top + 2.80, LEFT_COL_W, 1.60, [
        ("四把武器互不抢", "已经被别的槽锁定的怪先排除，全被占了才允许重复。"),
        ("视线优先", "柱子后面的怪先不打，否则弹体全被障碍吃掉。"),
        ("标记最优先", "玩家点选的目标永远压过自动索敌。"),
    ], size=11.5, gap=8)
    demo_slot(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.06, "DEMO ⑤",
              "四把武器各锁不同目标；柱子挡住时自动换目标（画锁线）")
    footer(slide, "实现：WeaponSlot.update() 的候选集 / claimed 去重 / _prefer_clear_line() / _lead_target()")
    add_notes(slide, "（约 50 秒）\n玩家这边的「寻路」其实是目标选择。顺序：射程 → 去重 → 标记优先 → "
                     "视线优先 → 最近 → 提前量。每一步都对应一个真实抱怨。")


def s_edge_cases(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "11 / 边界情况", "两个让「看起来对」变成「真的对」的细节")
    cards = [
        ("贴脸时出膛点回退",
         "目标比枪口还近时，弹体会生成在目标背后直接飞走，看起来就是「打不中」。"),
        ("冲刺撞墙即停",
         "冲锋/跳跃冲刺撞到柱子当场停下（以前会穿过去），冲锋兵再眩晕 1 秒。"),
    ]
    y = top
    for head, body in cards:
        panel(slide, MARGIN, y, LEFT_COL_W, 1.02, fill=CODE_BG)
        box = textbox(slide, MARGIN + 0.22, y + 0.11, LEFT_COL_W - 0.44, 0.26)
        paragraph(box.text_frame, [(head, CYAN, True)], size=11.5, first=True,
                  space_after=0, line=1.0)
        box = textbox(slide, MARGIN + 0.22, y + 0.42, LEFT_COL_W - 0.44, 0.52)
        paragraph(box.text_frame, [(body, MUTED, False)], size=10, first=True,
                  space_after=0, line=1.12)
        y += 1.12
    code_panel(slide, MARGIN, y + 0.10, LEFT_COL_W, 1.86, [
        "# 1) 出膛点回退（WeaponSlot.update）",
        "if (muzzle - aim_point).length() < SPAWN_CLEARANCE:",
        "    muzzle.update(player.x, player.y)",
        "",
        "# 2) 想靠近却没靠近 → 作废路径，下帧重规划",
        "if before_distance - after_distance < 0.25 * speed * dt:",
        "    stuck_time += dt",
        "if stuck_time >= 0.55:",
        "    nav_path.clear(); nav_timer = 0.0; detour_time = 0.45",
    ], title="两段真实代码", size=9.0)
    demo_slot(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.06, "DEMO ⑥",
              "贴脸时弹体出生点：从枪口（≈17px）回退到玩家中心",
              note="试录过：贴脸差异用下面两行代码讲更快，暂不单独出片")
    footer(slide, "常量：SPAWN_CLEARANCE 24 / 卡墙判定 0.55s / CHARGER_WALL_STUN 1.0；用例：tests/test_nav.py、tests/test_bullets.py")
    add_notes(slide, "（约 40 秒）这一页是工程细节，但正是这些细节决定手感。贴脸时弹体如果还从枪口出来，"
                     "就会出现在目标背后；卡墙检测则是「脚本判定没靠近」就重规划，而不是等玩家看出它在磨。")


def s_variants(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "12 / 变体", "同一套骨架，长成不同的威胁")
    rows = [
        ("敌种", "移动逻辑", "读招方式"),
        ("冲锋兵 charger", "蓄力 0.30s → 锁向冲刺 ≈145px，撞墙眩晕", "侧向闪避"),
        ("跳跃兵 leaper", "预锁落点后跳劈，冲刺撞墙即停", "横向拉开"),
        ("重装兵 bulwark", "正面减伤，绕到侧后才打得动", "绕背"),
        ("炮台 sentry", "不移动，扇形三连", "离开射程"),
        ("首领 boss", "保持 96–150px + 横向绕行 + 见弹侧闪", "读预警窗口"),
    ]
    data_table(slide, MARGIN, top + 0.06, LEFT_COL_W, 2.45, rows,
               widths=(1.25, 2.55, 1.00), size=9.5)
    code_panel(slide, MARGIN, top + 2.66, LEFT_COL_W, 1.60, [
        "# Enemy.update()：同一条骨架，按 kind 分叉",
        "if self.kind == \"charger\":",
        "    if self.attack_cooldown <= 0 and 0 < distance < 210:",
        "        self.attack_windup = ENEMY_WINDUP[\"charger\"]   # 0.30s",
        "elif self.kind == \"sentry\":",
        "    direction = pygame.Vector2(0, 0)    # 定炮台不位移",
    ], title="骨架上的分叉", size=9.0)
    demo_slot(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.06, "DEMO ⑦",
              "五种怪同屏：一眼分出谁在冲锋、谁在绕背", note="可选：章节一已有 ①–⑥")
    footer(slide, "数据：data/enemies.json 36 种；分支见 Enemy.update() 的 kind 分发；蓄力表见 ENEMY_WINDUP")
    add_notes(slide, "（约 35 秒）这一页把第一层收口：所有怪共用同一套骨架——朝哪走、何时出手、出手后留多久空档，"
                     "差别只在参数和分叉。")


def s_chain(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "14 / 其它系统 ① 导电连锁", "一次命中，跳到下一个目标")
    code_panel(slide, MARGIN, top + 0.12, LEFT_COL_W, 2.05, [
        "CHAIN_DAMAGE_DECAY = (1.0, 0.65, 0.40)   # 最多 3 跳",
        "# 1) 从命中目标出发，按距离排最近的邻居",
        "targets.sort(key=lambda e: e.position.distance_squared_to(primary.position))",
        "# 2) 截断前 N 个，逐跳结算并衰减",
        "for jump, enemy in enumerate(targets[:CHAIN_MAX_JUMPS + 1]):",
        "    dealt = hit_damage * 0.55 * damage_scale * self._chain_decay(jump)",
        "    enemy.take_damage(dealt)",
    ], title="连锁的真实实现", size=8.5)
    bullet_list(slide, MARGIN, top + 2.40, LEFT_COL_W, 1.75, [
        ("为什么是 3 跳", "再多就变成清屏技能；衰减到 40%，让它在密怪群里才有收益。"),
        ("配冷却", "CHAIN_COOLDOWN 0.8s，防止群怪被一发连锁扫空。"),
        ("扩散是排序 + 截断", "没有图搜索：最近的排前面，取前 N 个，逐个施加状态与伤害。"),
    ], size=11, gap=8)
    demo_slot(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.06, "DEMO ⑧",
              "密怪群一发命中，电流跳到邻居（青线是这次跳跃，伤害数字递减）",
              note="实测：一次命中触发 2 次跳跃")
    footer(slide, "常量：CHAIN_DAMAGE_DECAY (1.0/0.65/0.40)、CHAIN_MAX_JUMPS、CHAIN_COOLDOWN 0.8、CHAIN_RATIO 0.25")
    add_notes(slide, "（约 35 秒）连锁的爽感全在衰减曲线和冷却上：不衰减就是清屏，衰减太狠又没意义。"
                     "实现比想象简单：排序、截断、逐跳衰减。")


def s_element_ground(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "15 / 其它系统 ② 元素与地面", "弹体穿过元素地面就改属性")
    code_panel(slide, MARGIN, top + 0.12, LEFT_COL_W, 1.75, [
        "METEOR_ELEMENTS = (\"fire\", \"ice\", \"lightning\", \"poison\", \"arcane\")",
        "",
        "# 弹体每帧检查脚下有没有元素地面",
        "for ground in self._elemental_grounds:",
        "    if ground[\"rect\"].collidepoint(projectile.position):",
        "        projectile.element = ground[\"element\"]",
    ], title="弹体换相", size=9.0)
    bullet_list(slide, MARGIN, top + 2.10, LEFT_COL_W, 2.00, [
        ("五元素一套枚举", "弹体、地面、敌人抗性共用 fire/ice/lightning/poison/arcane。"),
        ("地面是实体", "实心色块 + 描边，颜色即属性，不需要记图标。"),
        ("组合出解法", "先把地面铺成雷，再把弹体引过去——「用场地打伤害」。"),
    ], size=11, gap=9)
    demo_slot(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.06, "DEMO ⑨",
              "弹体穿过雷元素地面 → 换相（金色十字那一刻），同一发伤害换色",
              note="青色圈是元素地面，弹体一进圈就改属性")
    footer(slide, "实现：_elemental_grounds、Projectile.element、element_terrain.py；五元素见 METEOR_ELEMENTS")
    add_notes(slide, "（约 35 秒）元素不是数值标签，它挂在弹体上：穿过地面就改属性，"
                     "于是「先铺地、再引弹」变成一种战术。")


def s_hazard(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "16 / 其它系统 ③ 场地危害", "让「站着不动」不再是最优解")
    code_panel(slide, MARGIN, top + 0.12, LEFT_COL_W, 2.30, [
        "# 四相位的状态机（_update_terrain_hazards）",
        "if phase == \"idle\" and timer <= 0:",
        "    phase, timer = \"warn\", self._hazard_warn_time()   # 虚线圈",
        "elif phase == \"warn\" and timer <= 0:",
        "    phase, timer = \"active\", HAZARD_ACTIVE_TIME       # 岩浆",
        "elif phase == \"active\":",
        "    if hazard[\"rect\"].collidepoint(player_position) and hit_cd <= 0:",
        "        self._damage_player(max_hp * HAZARD_DAMAGE_RATIO, center,",
        "                            terrain=True, ignore_early_scale=True)",
        "        hit_cd = HAZARD_HIT_INTERVAL                      # 0.5s",
    ], title="岩浆裂池", size=8.6)
    bullet_list(slide, MARGIN, top + 2.66, LEFT_COL_W, 1.55, [
        ("伤害口径", "按最大生命 3%，不吃「早期伤害下调」，永远不会变挠痒。"),
        ("格点对齐", "48×48 对齐（HAZARD_TILE 16 × SPAN 3），玩家能学会「这块地危险」。"),
        ("每轮换位置", "结壳后重新掷点，所以不能靠背位置，只能靠读预警。"),
    ], size=10.5, gap=7)
    demo_slot(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.06, "DEMO ⑩",
              "站在预警圈里不动 → 岩浆亮起 → 掉血；走开就没事")
    footer(slide, "常量：HAZARD_TILE 16 / SPAN 3 / ACTIVE 2.0 / CRUST 3.0 / TICK 0.5 / DAMAGE_RATIO 0.03")
    add_notes(slide, "（约 35 秒）自动攻击类游戏最大的设计陷阱是「站着不动收益最高」。"
                     "场地危害把站位重新变成必须处理的问题——它是一台四相位状态机，位置每轮重掷。")


def s_mirror(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "17 / 其它系统 ④ 镜面反射", "把敌人的子弹，原样还回去")
    code_panel(slide, MARGIN, top + 0.12, LEFT_COL_W, 1.60, [
        "direction = -bullet.velocity.normalize()   # 原路反射",
        "self._projectiles.append(Projectile(",
        "    bullet.position.copy(), direction * BASTION_REFLECT_SPEED,",
        "    damage=bullet.damage * BASTION_REFLECT_RATIO))",
    ], title="镜面堡垒", size=10)
    bullet_list(slide, MARGIN, top + 1.98, LEFT_COL_W, 2.00, [
        ("数值 ×1.20、速度 260", "反弹要比原弹更强，否则玩家没有造镜墙的动机。"),
        ("口径统一", "反弹弹走玩家弹体列表，元素、暴击、连锁全部复用。"),
        ("小型镜阵", "同一套几何的另一面：折射自己的子弹，闪避撞镜还能转 45°。"),
    ], size=11.5, gap=9)
    demo_slot(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.06, "DEMO ⑪",
              "敌弹撞上镜墙 → 原路弹回，命中开火的那个法术怪自己")
    footer(slide, "常量：BASTION_REFLECT_RATIO 1.20 / BASTION_REFLECT_SPEED 260 / BASTION_FLASH_TIME 0.12")
    add_notes(slide, "（约 30 秒）\n反射只有一个公式，但它换思路最彻底：敌人越爱打弹幕，镜墙越强。")


def s_boss(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "18 / 其它系统 ⑤ 首领阶段", "按血量换题，而不是加血")
    code_panel(slide, MARGIN, top + 0.12, LEFT_COL_W, 1.55, [
        "ratio = self.health / max(1.0, self.max_health)",
        "self.boss_phase = 0 if ratio > 0.66 else (1 if ratio > 0.33 else 2)",
        "self._update_final_boss_mechanics(dt)",
        "if phase >= 1 and not self.boss_adds_spawned: 首唤造物（一次）",
    ], title="阶段切换", size=10)
    rows = [
        ("阶段", "机制", "玩家要做的"),
        ("Ⅰ >66%", "核心亮点：站错位置就挨打", "跟住亮点"),
        ("Ⅱ 66–33%", "安全扇区轮换（半角 42°）", "站进扇形"),
        ("Ⅲ <33%", "元素节点：按元素抗性", "换武器/换元素"),
    ]
    data_table(slide, MARGIN, top + 1.85, LEFT_COL_W, 1.80, rows,
               widths=(1.00, 2.35, 1.35), size=10)
    demo_slot(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.06, "DEMO ⑫",
              "9 秒内血量压过两道线：Ⅰ 亮点 → Ⅱ 安全扇区 → Ⅲ 元素节点",
              note="实测：三个阶段都出现，安全扇区与元素节点都触发")
    footer(slide, "常量：SECTOR_HALF_WIDTH 42°、阶段阈值 0.66/0.33、移速 ×(1.6+0.5×phase)")
    add_notes(slide, "（约 40 秒）\n首领不是血包。血量只是换题的触发器：亮点 → 安全扇区 → 元素节点。")


def s_mainloop(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "20 / 主循环", "固定步长：同样的输入，同样的结果")
    code_panel(slide, MARGIN, top + 0.12, 6.30, 2.20, [
        "frame_dt = min(clock.tick(60) / 1000.0, 0.1)",
        "self.accumulator += frame_dt",
        "while self.accumulator >= self.fixed_dt:",
        "    self._update(self.fixed_dt)   # 逻辑只在固定步长里推进",
        "    self.accumulator -= self.fixed_dt",
        "self._render()                   # 逻辑画布 480×270，整数倍放大",
    ], title="GameApp.run()", size=10)
    bullet_list(slide, SLIDE_W - MARGIN - 5.10, top + 0.12, 5.10, 2.25, [
        ("为什么固定步长", "同一份输入能复现同一局：测试和演示录制都靠它。"),
        ("实体列表", "敌人 / 弹体 / 地面危害 / 召唤物 / 掉落挂在一个列表上，系统间不互相调用。"),
        ("渲染独立", "渲染只是画矩形和贴图，480×270 上 60 帧还有大量余量。"),
    ], size=11.5, gap=10)
    note_bar(slide, MARGIN, top + 2.58, CONTENT_W, "可复现带来的两个红利：",
             "① 演示 GIF 是脚本逐帧渲染出来的，不是手画的；② 600 多条用例每条都是「打一局、断言结果」。",
             height=0.74)
    stat_row(slide, MARGIN, top + 3.48, CONTENT_W, [
        ("1/60", "固定步长"), ("480×270", "逻辑画布"), ("整数倍", "窗口缩放"),
        ("26", "个测试文件"), ("612", "条用例"), ("0.24ms", "一帧逻辑更新"),
    ], size=15)
    footer(slide, "实跑：600 帧（11 只怪同屏 + 渲染）平均 5.66ms/帧，其中逻辑更新 0.24ms/帧")
    add_notes(slide, "（约 40 秒）\n支撑层：固定步长让一切可复现，实体列表让系统解耦。"
                     "这两个决定直接换来了可测性和演示的可复现。")


OOP_ENTITY_ROWS = [
    ("类", "状态（字段）", "行为（方法）"),
    ("Enemy", "位置 / 血量 / kind / 蓄力与冷却", "update（含 A* 与出手）"),
    ("AutoWeapon", "冷却 / 射程 / 弹速 / 锁向", "update（索敌+提前量+开火）"),
    ("Follower · Turret · Mine", "血量 / 位置 / 间隔", "update / draw / alive"),
    ("Projectile 系列", "速度 / 伤害 / 元素 / homing", "update（飞行与命中）"),
]


def s_oop_entities(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "21 / 面向对象 ①", "实体是对象：状态和行为放在一起")
    bullet_list(slide, MARGIN, top, LEFT_COL_W, 3.55, [
        ("战场实体都是类", "Enemy / Projectile / EnemyProjectile / AutoWeapon / Follower / "
                          "Turret / Mine / GroundStrike / Drop —— 状态和它自己的行为写在一起。"),
        ("字段用 slots", "@dataclass(slots=True)：只保留声明过的字段，少一层 __dict__，"
                       "每帧上万次属性访问也不拖后腿。"),
        ("统一签名", "update(dt, …) / draw(surface) / alive —— 主循环只认这三个名字，"
                   "不关心它到底是哪个类。"),
        ("值对象不可变", "GameConfig / RouteTuning / SpecialSpec / CurseDef 用 frozen=True："
                      "不可改、可哈希，能直接当表用。"),
    ], size=11.5, gap=11)
    code_panel(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.22, DEMO_W, 2.14, [
        "@dataclass(slots=True)",
        "class Follower:",
        "    position: pygame.Vector2",
        "    health: float = 24.0",
        "    variant: str = 'gunner'    # gunner / hound / bee / drone",
        "",
        "    @property",
        "    def alive(self) -> bool:",
        "        return self.health > 0",
        "",
        "    def update(self, dt, player_position, enemies, room_bounds):",
        "        ...                    # 走位与开火都归它自己",
    ], title="一个实体类长什么样（followers.py）", size=9.5)
    data_table(slide, SLIDE_W - MARGIN - DEMO_W, top + 2.52, DEMO_W, 1.90, OOP_ENTITY_ROWS,
               widths=(1.30, 1.70, 1.55), size=9.5)
    footer(slide, "类清单：app.py 的 23 个 dataclass、followers.py（Follower / Turret / Mine）、shop.py、route.py、profile.py、save.py、curses.py")
    add_notes(slide, "（约 40 秒）这一页讲实体：每个战场实体都是类，字段和它自己的行为放在一起；"
                     "统一的是三个方法名 update / draw / alive，这样主循环才能一视同仁。")


def s_oop_polymorphism(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "22 / 面向对象 ②", "主循环不关心你是什么类")
    code_panel(slide, MARGIN, top + 0.22, LEFT_COL_W, 2.24, [
        "for enemy in self._enemies:",
        "    enemy.update(dt, self._player, self._room, ...)",
        "for projectile in self._projectiles:",
        "    projectile.update(dt, self._enemies)      # 玩家弹：命中判定",
        "for turret in self._turrets:",
        "    shots = turret.update(dt, self._enemies)  # 炮台：返回要打的弹",
        "for mine in self._mines:",
        "    if mine.update(dt, self._enemies, self._room.bounds): ...",
    ], title="同一套循环推进所有实体", size=9.5)
    bullet_list(slide, MARGIN, top + 2.56, LEFT_COL_W, 2.05, [
        ("鸭子类型，不铺继承树", "三个方法名一致就够了：随从、炮台、地雷、弹体各自实现，"
                              "主循环里没有一个 isinstance。"),
        ("该用数据就别用继承", "36 种敌人共用 Enemy 一个类，差异在 kind 分支与数据表；"
                            "真开 36 个子类，状态帧装配会失控。"),
        ("组合优先", "GameApp 不继承任何东西，它拥有这些列表；A* 缓存挂在 Room 上，"
                  "诅咒判断走 has_hook()，系统之间不互相调用。"),
    ], size=11, gap=9)
    demo_slot(slide, SLIDE_W - MARGIN - DEMO_W, top + 0.06, "DEMO ⑬",
              "同一套 update/draw 循环里，不同类各自表现（炮台 / 随从 / 地雷同屏）",
              note="可选：这一章偏结构，demo 只作佐证")
    note_bar(slide, SLIDE_W - MARGIN - DEMO_W, top + DEMO_H + 0.20, DEMO_W,
             "数据与对象的分工：",
             "表格说「有什么」（33 把武器 / 234 条道具 / 36 种敌人），类说「怎么动」"
             "（怎么走、怎么打、怎么死）。加内容改表格，改玩法改类。", height=0.86)
    footer(slide, "调用点：app.py 的 _update 里对 _enemies / _projectiles / _turrets / _mines / _followers 的遍历；数据：data/*.json")
    add_notes(slide, "（约 45 秒）这一页讲多态与取舍：主循环靠三个方法名一视同仁地推进所有实体，"
                     "但不为每种敌人开子类——差异放数据和分支里；最后一句是分工：表格管有什么，类管怎么动。")


def s_full_fight(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "24 / 组合 ① 完整一房", "把前面所有东西放进同一间房")
    demo_slot(slide, MARGIN, top + 0.06, "DEMO ⑭",
              "12–15 秒连续战斗：多波次、连锁、场地危害、清场开门",
              note="已录好：demo/core_loop.gif（12.3s 原速）")
    box_x = MARGIN + DEMO_W + 0.32
    box_w = SLIDE_W - MARGIN - box_x
    bullet_list(slide, box_x, top + 0.10, box_w, 1.55, [
        ("同屏 10–11 只", "第 6 间真实参数：出生间隔 0.45s、同屏上限 11。"),
        ("系统同时在跑", "武器锁定 + 提前量、连锁、场地危害、敌人绕柱寻路、掉落与经验。"),
        ("清场即开门", "打完才出现传送门，走过去进结算。"),
    ], size=11, gap=8)
    code_panel(slide, box_x, top + 2.32, box_w, 2.40, [
        "# GameApp._update(dt) 里真正的一帧顺序",
        "self._player.update(dt, keys, move_config, self._room)   # 玩家",
        "self._update_spawns(dt)                                  # 刷怪",
        "for enemy in self._enemies:",
        "    enemy.update(dt, self._player, self._room, ...)      # 敌人含 A*",
        "for weapon in self._slot_weapons:",
        "    weapon.update(dt, self._player, self._enemies, ...)  # 索敌+开火",
        "self._update_projectiles(dt)                             # 命中结算",
        "self._update_terrain_hazards(dt)                         # 场地危害",
        "self._update_enemy_projectiles(dt)                       # 敌弹",
        "self._update_drops(dt)                                   # 掉落/经验",
    ], title="同一帧里谁先谁后", size=9.0)
    footer(slide, "画面口径：960×540、25fps 原速；演示房唯一摆拍是「清空随机障碍 + 敌人血量 0.32 折算」；脚本带断言，不清场不出片")
    add_notes(slide, "（约 45 秒）\n前面每段只演示一件事，这一页放回真实场景：三件事同时在跑。")


def s_full_boss(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "25 / 组合 ② 首领全流程", "一套机制从满血走到零血")
    demo_slot(slide, MARGIN, top + 0.06, "DEMO ⑮",
              "首领三阶段完整一战：亮点 → 安全扇区 → 元素节点，满血打到零血",
              note="实测：13.2 秒击杀，三个阶段都走到（20fps 原速播放）")
    box_x = MARGIN + DEMO_W + 0.32
    box_w = SLIDE_W - MARGIN - box_x
    bullet_list(slide, box_x, top + 0.10, box_w, 2.85, [
        ("阶段切换可读", "血量过阈值时预警、移速与出手间隔同时变化。"),
        ("造物只召唤一次", "二阶段放出的场景造物，处理它们本身就是一道题。"),
        ("输出窗口固定", "任何一招结束都留至少 0.6s 低压窗口，不会变成站桩互殴。"),
    ], size=11.5, gap=12)
    footer(slide, "常量：ENEMY_ATTACK_RECOVERY_WINDOW 0.6、BOSS_WINDUP_TIME 0.55、阶段阈值 0.66/0.33")
    add_notes(slide, "（约 40 秒）\n组合的第二段：首领。它把阶段机、安全扇区、造物三件事串起来。")


def s_full_run(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "26 / 组合 ③ 一局推进", "战斗 → 商店 → 首领，一口气放")
    demo_slot(slide, MARGIN, top + 0.06, "DEMO ⑯",
              "30–45 秒不剪辑：几间战斗 + 一次商店 + 一场首领", note="待录制（最长的一条）")
    box_x = MARGIN + DEMO_W + 0.32
    box_w = SLIDE_W - MARGIN - box_x
    bullet_list(slide, box_x, top + 0.10, box_w, 2.35, [
        ("路线随机", "战斗 / 精英 / 事件 / 商店 / 锻造 / 休息 / 奖励，七类节点按权重排。"),
        ("房间之间", "结算面板给本关所得，然后进下一间；每间房重新掷布局。"),
        ("这条要证明", "它不是一个 demo 场景，而是一局真实推进。"),
    ], size=11.5, gap=11)
    note_bar(slide, box_x, top + 2.62, box_w, "录这条的代价：",
             "必须真的打过去，不能摆；商店要用键盘操作，所以脚本是「控制器」而不是死按键。",
             height=0.86)
    footer(slide, "实现：route.py 的节点生成、_prepare_current_route_room()、商店 shop.py")
    add_notes(slide, "（约 40 秒）\n最后一条最长：一局推进，证明前面所有系统连起来是能玩的。")


def s_engineering(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "27 / 工程", "这些结论是可以被检验的")
    stat_row(slide, MARGIN, top + 0.06, CONTENT_W, [
        ("26", "个测试文件"), ("612", "条用例"), ("3", "道检查门"),
        ("1", "条打包命令"), ("13", "条寻路用例"), ("0", "个假开关"),
    ], size=15)
    bullet_list(slide, MARGIN, top + 1.24, 5.95, 2.55, [
        ("测试是「打一局，断言结果」", "不用框架，纯 assert 脚本；每条都跑真实战斗循环。"),
        ("三道检查门", "交付检查、美术覆盖检查、数值报告检查，跑不过不提交。"),
        ("打包自检", "build_exe.py --verify 构建后自动跑 --selftest。"),
        ("不写假 UI", "设置里每一项都真的生效；没有玩法的开关一律不做。"),
    ], size=11, gap=10)
    code_panel(slide, SLIDE_W - MARGIN - 6.05, top + 1.24, 6.05, 2.30, [
        "# tests/test_nav.py：一条用例就是「打一局，然后断言」",
        "def test_enemy_reaches_player_around_pillar():",
        "    app = make_app()",
        "    app._room.obstacles = (pillar,)          # 柱子挡在中间",
        "    frames, overlaps = walk_until_close(app, enemy)",
        "    assert frames is not None                # 真的绕过来了",
        "    assert overlaps == 0                     # 全程没穿模",
    ], title="真实用例（无框架）", size=9.0)
    footer(slide, "实跑：26 个测试文件 612 条用例全绿；tools/check_delivery.py、tools/check_art_coverage.py、tests/render_smoke.py")
    add_notes(slide, "（约 35 秒）\n这一页回答「凭什么信你」：测试、检查门、打包自检，都能当场跑。")


def s_end(prs, backgrounds):
    slide = add_slide(prs, backgrounds)
    top = title_block(slide, "28 / 结尾", "现在到哪一步了")
    bullet_list(slide, MARGIN, top, 5.95, 2.45, [
        ("能完整玩一局", "从第 1 间打到最终首领，含七类节点与商店/锻造。"),
        ("内容量", "33 把武器 / 234 条道具 / 36 种敌人 / 3 类区域主题。"),
        ("可交付", "免安装 exe，带 --selftest；存档与设置都已落盘。"),
    ], size=13, gap=14)
    panel(slide, SLIDE_W - MARGIN - 5.55, top, 5.55, 2.45, fill=CODE_BG)
    box = textbox(slide, SLIDE_W - MARGIN - 5.25, top + 0.16, 4.95, 0.28)
    paragraph(box.text_frame, [("下一步（按优先级）", CYAN, True)], size=11.5, first=True,
              space_after=0, line=1.0)
    box = textbox(slide, SLIDE_W - MARGIN - 5.25, top + 0.56, 4.95, 1.75)
    frame = box.text_frame
    for index, (head, body) in enumerate([
        ("内容量", "敌人招式组合与房间事件，把「每房都不一样」做实"),
        ("手感", "逐把武器调手感曲线与命中反馈"),
        ("可读性", "高难房的信息密度控制，别让预警糊成一片"),
    ]):
        paragraph(frame, [("▪ ", CYAN, True), (head + "　", TEXT, True), (body, MUTED, False)],
                  size=11, first=(index == 0), space_after=9, line=1.18)
    note_bar(slide, MARGIN, top + 2.66, CONTENT_W, "一句话结论：",
             "这不是原型——它有完整的局内循环、可复现的资产与演示管线、和能证明它没坏的测试。")
    footer(slide, "数据：items.json（234）、weapons.json（33）、enemies.json（36）；打包：dist/裂界炉心/裂界炉心.exe")
    add_notes(slide, "（约 20 秒）\n收尾：能完整玩一局、可交付、有证据。下一步是内容量、手感、可读性。")


# ---------------------------------------------------------------- 目录

def chapter_page(prs, bg, number, title, lines, demos, notes):
    s_chapter(prs, bg, number, title, lines, demos, notes)


PAGES = [
    s_cover,
    lambda prs, bg: chapter_page(
        prs, bg, "00", "先说清楚：这一版讲什么",
        ["玩家不做操作精度，所以技术重心不在「输入」，而在「谁在追谁」。",
         "第一章从最简的追踪做到网格寻路、提前量、目标锁定；后面两章讲其它系统与支撑层。",
         "最后一章把它们放回真实场景，拼成一局。"],
        "本章 demo：无",
        "（约 20 秒）\n先给听众一张地图：这份 PPT 是一条线，从一个最简单的追击，走到完整的一局。"),
    s_intro,
    lambda prs, bg: chapter_page(
        prs, bg, "01", "追踪与瞄准",
        ["游戏里 90% 的「手感」都在这里：谁在追谁、往哪打、什么时候出手。",
         "顺序是从最笨的做法开始，一层层加：直线追击 → 会动的目标 → 绕柱子 → 提前量 → 锁定。",
         "每一层配一个小 demo，只演示那一件事。"],
        "本章 demo：① 直线追击　② 会动的目标　③ 绕柱子　④ 提前量　⑤ 锁定　⑥ 边界情况（⑦ 变体可选）",
        "（约 15 秒）\n这一章是主线，从一行代码开始，每层只加一个复杂度。"),
    s_chase_basic,
    s_chase_moving,
    s_pathfind_algorithm,
    s_chase_pathfind,
    s_lead,
    s_lock,
    s_edge_cases,
    s_variants,
    lambda prs, bg: chapter_page(
        prs, bg, "02", "其它有意思的实现",
        ["同样的工程思路用在别处：连锁、元素地面、场地危害、镜面反射、首领阶段。",
         "每个只讲一件事：它解决什么问题、核心是几行什么代码。",
         "看完这一章，应该能感觉到这些系统不是数值堆出来的。"],
        "本章 demo：⑧ 导电连锁　⑨ 元素地面　⑩ 场地危害　⑪ 镜面反射　⑫ 首领阶段",
        "（约 12 秒）\n第二章换视角：同样的思路用在别处。"),
    s_chain,
    s_element_ground,
    s_hazard,
    s_mirror,
    s_boss,
    lambda prs, bg: chapter_page(
        prs, bg, "03", "主循环与数据",
        ["前面那些系统能同时跑，靠两个决定：固定步长的主循环，和把每个实体写成对象。",
         "这一章很短：主循环怎么转、实体与系统怎么用面向对象组织起来。"],
        "本章 demo：⑬（可选，结构章节 demo 只作佐证）",
        "（约 8 秒）\n第三章很短：支撑层。"),
    s_mainloop,
    s_oop_entities,
    s_oop_polymorphism,
    lambda prs, bg: chapter_page(
        prs, bg, "04", "组合起来",
        ["前面都是一件事一段；这一章把它们放回真实场景，不剪辑。",
         "三段：完整一房战斗 → 首领全流程 → 一局推进。"],
        "本章 demo：⑭ 完整一房　⑮ 首领全流程　⑯ 一局推进",
        "（约 10 秒）\n最后一章：拼起来。"),
    s_full_fight,
    s_full_boss,
    s_full_run,
    s_engineering,
    s_end,
]


def build() -> Path:
    backgrounds = build_backgrounds()
    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W)
    prs.slide_height = Inches(SLIDE_H)
    _state["total"] = len(PAGES)
    for builder in PAGES:
        builder(prs, backgrounds)
    _issues.extend(audit(prs))
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / OUT_NAME
    try:
        prs.save(path)
    except PermissionError:
        # 文件正在 PowerPoint 里打开着：改存成 _new，别让整次生成白跑
        alt = path.with_name(path.stem + "_new" + path.suffix)
        prs.save(alt)
        print(f"（原文件被占用，已改存到 {alt.name}）")
        return alt
    return path


def main() -> int:
    path = build()
    size = path.stat().st_size / 1024 / 1024
    print(f"已生成：{path}（{size:.2f} MB，{_state['total']} 页）")
    if _issues:
        print(f"版面检查：{len(_issues)} 条")
        for item in _issues:
            print("  -", item)
        return 1
    print("版面检查：通过（无溢出、无重叠、不压页脚）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
