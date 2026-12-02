import base64
import hashlib
import json
import os
import re
from io import BytesIO
from pathlib import Path

import cairosvg
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont
from PIL import Image
from pypdf import PdfReader, PdfWriter

PROJECT_ROOT = Path(__file__).resolve().parents[4]
BACKEND_ROOT = PROJECT_ROOT / 'backend'
LOBSTER_FONT = BACKEND_ROOT / 'assets' / 'fonts' / 'Lobster-Regular.ttf'
PAGE_WIDTH = 595
PAGE_HEIGHT = 842

MONSTER_SHEET_FILES = ['A4 - 26.svg', 'A4 - 27.svg', 'A4 - 28.svg', 'A4 - 29.svg']
BRATZ_SHEET_FILES = ['A4 - 20.svg', 'A4 - 21.svg', 'A4 - 24.svg', 'A4 - 25.svg', 'блитсер.svg']

BRATZ_COLORS = {
    'text': (('#833F91', '#8D3A95'), '#8D3A95'),
    'background1': (('#FFF4DF', '#FFF4DD'), '#FFF4DD'),
    'background2': (('#F7EAFF', '#FAE9FF'), '#FAE9FF'),
    'decoration1': (('#F5D596', '#FBD48D'), '#FBD48D'),
    'decoration2': (('#E6B6F0', '#EEB4F4'), '#EEB4F4'),
}


class PDFExportError(Exception):
    pass


def can_export_pdf() -> bool:
    return os.getenv('PDF_EXPORT_ACCESS', 'allow').strip().lower() in {'allow', 'free', '1', 'true', 'yes'}


def export_snapshot_hash(snapshot: dict) -> str:
    settings = snapshot.get('settings') if isinstance(snapshot.get('settings'), dict) else {}
    design_assets = []
    for asset in snapshot.get('assets', []):
        if asset.get('asset_type') in {'original_photo', 'generated_doll', 'transparent_doll'}:
            design_assets.append((asset.get('asset_type'), asset.get('id'), asset.get('size_bytes')))

    style = snapshot.get('style')
    sheet_files = MONSTER_SHEET_FILES if style == 'monster_high' else BRATZ_SHEET_FILES
    template_dir = PROJECT_ROOT / 'templates' / ('monster-high' if style == 'monster_high' else 'bratz')
    template_versions = []
    for filename in sheet_files:
        template_path = template_dir / filename
        if template_path.is_file():
            template_versions.append((filename, hashlib.sha256(template_path.read_bytes()).hexdigest()))

    payload = {
        'renderer_version': 'bratz-background-aligned-v22',
        'style': style,
        'template_id': snapshot.get('template_id'),
        'settings': settings,
        'design_assets': sorted(design_assets),
        'template_versions': template_versions,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def _replace_svg_colors(svg_source: str, style: str, settings: dict) -> str:
    if style == 'monster_high':
        accent = settings.get('accentColor', '#FF0081')
        if not isinstance(accent, str) or not re.fullmatch(r'#[0-9A-Fa-f]{6}', accent):
            accent = '#FF0081'
        return svg_source.replace('#FF0081', accent)

    bratz_colors = settings.get('bratzColors') if isinstance(settings.get('bratzColors'), dict) else {}
    for zone, (sources, default) in BRATZ_COLORS.items():
        value = bratz_colors.get(zone, default)
        if not isinstance(value, str) or not re.fullmatch(r'#[0-9A-Fa-f]{6}', value):
            value = default
        for source in sources:
            svg_source = svg_source.replace(source, value)
    return svg_source


def _doll_name(settings: dict) -> str:
    name = settings.get('dollName', '')
    if not isinstance(name, str):
        return ''
    return ''.join(ch for ch in name.upper() if ch.isascii() and (ch.isalpha() or ch == ' ')).strip()


def _png_image_svg(doll_bytes: bytes, x: float, y: float, width: float, height: float) -> str:
    image = Image.open(BytesIO(doll_bytes)).convert('RGBA')
    scale = min(width / image.width, height / image.height)
    rendered_width = image.width * scale
    rendered_height = image.height * scale
    left = x + (width - rendered_width) / 2
    top = y + (height - rendered_height)
    encoded = base64.b64encode(doll_bytes).decode('ascii')
    return (f'<image x="{left:.3f}" y="{top:.3f}" width="{rendered_width:.3f}" height="{rendered_height:.3f}" '
            f'preserveAspectRatio="xMidYMax meet" href="data:image/png;base64,{encoded}"/>')


def _lobster_name_paths(name: str, left: float, top: float, width: float, height: float, text_color: str) -> str:
    if not name:
        return ''
    if not LOBSTER_FONT.is_file():
        raise PDFExportError('Шрифт Lobster не найден для экспорта имени.')

    font = TTFont(str(LOBSTER_FONT))
    cmap = font.getBestCmap()
    glyph_set = font.getGlyphSet()
    glyf = font['glyf']
    hmtx = font['hmtx'].metrics
    units = font['head'].unitsPerEm

    glyph_names = [cmap.get(ord(ch), '.notdef') for ch in name]
    advances = [hmtx[glyph][0] for glyph in glyph_names]
    total_advance = sum(advances)

    size = 60
    while size > 10:
        if total_advance * size / units <= width - 6:
            break
        size -= 1

    scale = size / units
    paths = []
    cursor = 0
    bbox_x_min = bbox_x_max = None
    bbox_y_min = bbox_y_max = None

    for glyph_name, advance in zip(glyph_names, advances):
        glyph = glyph_set[glyph_name]
        pen = SVGPathPen(glyph_set)
        glyph.draw(pen)
        path = pen.getCommands()
        if path:
            paths.append((cursor, path))

        if glyph_name in glyf:
            bounds_pen = BoundsPen(glyph_set)
            glyph.draw(bounds_pen)
            bounding = bounds_pen.bounds
        else:
            bounding = None
        if bounding:
            x_min, y_min, x_max, y_max = bounding
            sx_min = (cursor + x_min) * scale
            sx_max = (cursor + x_max) * scale
            sy_min = y_min * scale
            sy_max = y_max * scale
            bbox_x_min = sx_min if bbox_x_min is None else min(bbox_x_min, sx_min)
            bbox_x_max = sx_max if bbox_x_max is None else max(bbox_x_max, sx_max)
            bbox_y_min = sy_min if bbox_y_min is None else min(bbox_y_min, sy_min)
            bbox_y_max = sy_max if bbox_y_max is None else max(bbox_y_max, sy_max)
        cursor += advance

    rendered_width = bbox_x_max - bbox_x_min if bbox_x_min is not None and bbox_x_max is not None else total_advance * scale
    rendered_height = bbox_y_max - bbox_y_min if bbox_y_min is not None and bbox_y_max is not None else size
    origin_x = left + (width - rendered_width) / 2 - (bbox_x_min or 0)
    origin_y = top + (height - rendered_height) / 2 - (bbox_y_min or 0)

    path_elements = []
    for cursor, path in paths:
        path_elements.append(
            f'<path d="{path}" transform="translate({origin_x:.3f} {origin_y:.3f}) '
            f'translate({cursor * scale:.3f} 0) scale({scale:.6f} {-scale:.6f})"/>'
        )

    return (f'<g fill="white" fill-rule="evenodd" stroke="{text_color}" stroke-width="2" '
            f'stroke-linejoin="round" paint-order="stroke fill">{"".join(path_elements)}</g>')


def _lobster_description_text(description: str, left: float, top: float, width: float, height: float, text_color: str) -> str:
    if not description or not LOBSTER_FONT.is_file():
        return ''

    font = TTFont(str(LOBSTER_FONT))
    cmap = font.getBestCmap()
    hmtx = font['hmtx'].metrics
    units = font['head'].unitsPerEm
    font_size = 20

    def wrapped_lines(text: str) -> list[str]:
        result = []
        for source_line in text.replace('\r', '').split('\n'):
            words = source_line.split()
            if not words:
                result.append('')
                continue
            line = words[0]
            for word in words[1:]:
                candidate = f'{line} {word}'
                candidate_width = sum(hmtx[cmap.get(ord(ch), '.notdef')][0] for ch in candidate) * font_size / units
                if candidate_width <= width:
                    line = candidate
                else:
                    result.append(line)
                    line = word
            result.append(line)
        return result

    description = ''.join(ch for ch in description if ch.isascii() and (ch.isalnum() or ch in " ,.!?' -\t\n"))
    description = description.replace('\t', '    ')
    lines = wrapped_lines(description)
    line_height = font_size * 1.15
    max_lines = max(1, int(height / line_height))
    lines = lines[:max_lines]
    text_elements = []
    for line_index, line in enumerate(lines):
        glyph_names = [cmap.get(ord(ch), '.notdef') for ch in line]
        advance = sum(hmtx[glyph][0] for glyph in glyph_names) * font_size / units
        x = left
        y = top + font_size + line_index * line_height
        glyph_paths = []
        cursor = 0
        glyph_set = font.getGlyphSet()
        for ch in line:
            glyph_name = cmap.get(ord(ch), '.notdef')
            glyph = glyph_set[glyph_name]
            pen = SVGPathPen(glyph_set)
            glyph.draw(pen)
            path = pen.getCommands()
            if path:
                glyph_paths.append(
                    f'<path d="{path}" transform="translate({x + cursor * font_size / units:.3f} {y:.3f}) '
                    f'scale({font_size / units:.6f} {-font_size / units:.6f})"/> '
                )
            cursor += hmtx[glyph_name][0]
        text_elements.append(f'<g fill="{text_color}" stroke="none">{"".join(glyph_paths)}</g>')
    font_face = base64.b64encode(LOBSTER_FONT.read_bytes()).decode('ascii')
    style = f'<style>@font-face{{font-family:Lobster;src:url(data:font/ttf;base64,{font_face}) format("truetype")}}</style>'
    return f'{style}{"".join(text_elements)}'


PIRATA_FONT = BACKEND_ROOT / 'assets' / 'fonts' / 'PirataOne-Regular.woff'


def _pirata_text_svg(text: str, left: float, top: float, width: float, height: float, font_size: int, latin_only: bool = True, centered: bool = False) -> str:
    if not text or not PIRATA_FONT.is_file():
        return ''
    if latin_only:
        text = ''.join(ch for ch in text if ch.isascii() and (ch.isalnum() or ch in " ,.!?' -\t\n"))

    font = TTFont(str(PIRATA_FONT))
    cmap = font.getBestCmap()
    glyph_set = font.getGlyphSet()
    hmtx = font['hmtx'].metrics
    units = font['head'].unitsPerEm
    size = font_size * PAGE_WIDTH / 311
    scale = size / units
    line_height = size * 1.15

    def wrap_line(source_line: str) -> list[str]:
        words = source_line.replace('\t', '    ').split()
        if not words:
            return ['']
        wrapped = []
        line = ''
        for word in words:
            candidate = f'{line} {word}'.strip()
            candidate_width = sum(hmtx[cmap.get(ord(ch), '.notdef')][0] for ch in candidate) * scale
            if candidate_width <= width:
                line = candidate
            else:
                if line:
                    wrapped.append(line)
                line = word
        if line:
            wrapped.append(line)
        return wrapped

    lines = [line for source_line in text.replace('\r', '').split('\n') for line in wrap_line(source_line)]
    lines = lines[:max(1, int(height / line_height))]
    path_groups = []
    for line_index, line in enumerate(lines):
        glyph_names = [cmap.get(ord(ch), '.notdef') for ch in line]
        line_width = sum(hmtx[glyph_name][0] for glyph_name in glyph_names) * scale
        cursor = (width - line_width) / 2 if centered else 0
        baseline = top + size * 0.88 + line_index * line_height
        for glyph_name in glyph_names:
            glyph = glyph_set[glyph_name]
            pen = SVGPathPen(glyph_set)
            glyph.draw(pen)
            path = pen.getCommands()
            if path:
                path_groups.append(
                    f'<path d="{path}" transform="translate({left + cursor:.3f} {baseline:.3f}) '
                    f'scale({scale:.7f} {-scale:.7f})"/>'
                )
            cursor += hmtx[glyph_name][0] * scale
    return f'<g fill="white" stroke="none">{"".join(path_groups)}</g>'

MONSTER_LOGO_1_TEMPLATE = PROJECT_ROOT / 'templates' / 'monster-high' / 'Monster-High-Logo.png'
MONSTER_LOGO_2_TEMPLATE = PROJECT_ROOT / 'templates' / 'monster-high' / 'Monster-high-logo2.png'


def _png_logo_svg(path: Path, left: float, top: float, width: float, height: float, rotate_deg: float = 0) -> str:
    if not path.is_file():
        return ''
    image = Image.open(path).convert('RGBA')
    encoded = base64.b64encode(path.read_bytes()).decode('ascii')
    scale = min(width / image.width, height / image.height)
    rendered_width = image.width * scale
    rendered_height = image.height * scale
    left += (width - rendered_width) / 2
    top += (height - rendered_height) / 2
    markup = (f'<image x="{left:.3f}" y="{top:.3f}" width="{rendered_width:.3f}" height="{rendered_height:.3f}" '
              f'preserveAspectRatio="xMidYMid meet" href="data:image/png;base64,{encoded}"/>')
    if rotate_deg:
        cx = left + rendered_width / 2
        cy = top + rendered_height / 2
        markup = f'<g transform="rotate({rotate_deg:.1f} {cx:.3f} {cy:.3f})">{markup}</g>'
    return markup


def _svg_overlay(doll_bytes: bytes | None, name: str, style: str, index: int, settings: dict) -> bytes:
    parts = []
    if doll_bytes:
        if style == 'monster_high' and index == 1:
            parts.append(_png_image_svg(doll_bytes, 267.775, 244.38, 274, 404))
        elif style == 'bratz' and index in (0, 1):
            if index == 0:
                parts.append(_bratz_half_doll_svg(doll_bytes))
            else:
                parts.append(_png_image_svg(doll_bytes, 190.4, 210.7, 417, 589))
    if style == 'monster_high':
        monster_name = settings.get('dollName', '')
        if not isinstance(monster_name, str):
            monster_name = ''
        monster_name = ''.join(ch for ch in monster_name if ch.isascii() and (ch.isalnum() or ch in " ,.!?' -"))
        if index == 0:
            parts.append(_pirata_text_svg(monster_name, 595 * 0.26, 842 * 0.84, 595 * 0.20, 842 * 0.04, 12, True, centered=True))
        elif index == 1:
            parts.append(_pirata_text_svg(monster_name, 595 * 0.08, 842 * 0.215, 595 * 0.26, 842 * 0.16, 12, True, centered=True))
        if index == 1:
            monster_description = settings.get('description', '')
            if isinstance(monster_description, str):
                parts.append(_pirata_text_svg(monster_description, 595 * 0.10, 842 * 0.30, 595 * 0.40, 842 * 0.26, 6, True))

    if style == 'bratz' and index == 1:
        bratz_colors = settings.get('bratzColors') if isinstance(settings.get('bratzColors'), dict) else {}
        text_color = bratz_colors.get('text', '#8D3A95')
        if not isinstance(text_color, str) or not re.fullmatch(r'#[0-9A-Fa-f]{6}', text_color):
            text_color = '#8D3A95'
        parts.append(_lobster_name_paths(name, 59.5, 665.98, 238, 92.62, text_color))
        description = settings.get('description', '')
        if isinstance(description, str) and description.strip():
            parts.append(_lobster_description_text(description, 59.5, 292.06, 196.35, 252.6, text_color))
    elif style == 'monster_high':
        if index == 0:
            parts.append(_png_logo_svg(MONSTER_LOGO_1_TEMPLATE, 595 * 0.80, 842 * 0.27, 595 * 0.15, 842 * 0.45))
        elif index == 1:
            parts.append(_png_logo_svg(MONSTER_LOGO_1_TEMPLATE, 595 * 0.45, 842 * -0.15, 595 * 0.15, 842 * 0.45, -90))
            parts.append(_png_logo_svg(MONSTER_LOGO_2_TEMPLATE, 595 * 0.37, 842 * 0.81, 595 * 0.26, 842 * 0.16))
        elif index == 2:
            parts.append(_png_logo_svg(MONSTER_LOGO_1_TEMPLATE, 595 * 0.20, 842 * 0.05, 595 * 0.15, 842 * 0.55))
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" width="595" height="842" viewBox="0 0 595 842">{"".join(parts)}</svg>'
    return cairosvg.svg2pdf(bytestring=svg.encode('utf-8'), output_width=595, output_height=842)


def _bratz_half_doll_svg(doll_bytes: bytes) -> str:
    image = Image.open(BytesIO(doll_bytes)).convert('RGBA')
    left = 595 * 0.62
    width = 595 * 0.30
    natural_height = width * image.height / image.width
    visible_height = natural_height / 2
    top = 829 - visible_height
    encoded = base64.b64encode(doll_bytes).decode('ascii')
    markup = (
        f'<image x="{left:.3f}" y="{top:.3f}" width="{width:.3f}" height="{natural_height:.3f}" '
        f'preserveAspectRatio="xMidYMax meet" href="data:image/png;base64,{encoded}"/>'
    )
    return (
        f'<clipPath id="dollClip"><rect x="{left:.3f}" y="{top:.3f}" '
        f'width="{width:.3f}" height="{visible_height:.3f}"/></clipPath>'
        f'<g clip-path="url(#dollClip)">{markup}</g>'
    )


def _pirata_text_paths(
    text: str,
    left: float,
    top: float,
    width: float,
    height: float,
    font_size: float,
    *,
    centered: bool = False,
) -> str:
    font_path = BACKEND_ROOT / 'assets' / 'fonts' / 'PirataOne-Regular.woff'
    if not text or not font_path.is_file():
        return ''

    text = ''.join(ch for ch in text if ch.isascii() and (ch.isalnum() or ch in " ,.!?' -\t\n"))
    font = TTFont(str(font_path))
    cmap = font.getBestCmap()
    glyph_set = font.getGlyphSet()
    advances = font['hmtx'].metrics
    units = font['head'].unitsPerEm
    scale = font_size / units
    line_height = font_size * 1.15

    def wrapped_lines(source_line: str) -> list[str]:
        words = source_line.replace('\t', '    ').split()
        if not words:
            return ['']
        lines: list[str] = []
        line = ''
        for word in words:
            candidate = f'{line} {word}'.strip()
            candidate_width = sum(advances[cmap.get(ord(char), '.notdef')][0] for char in candidate) * scale
            if candidate_width <= width:
                line = candidate
            else:
                if line:
                    lines.append(line)
                line = word
        if line:
            lines.append(line)
        return lines

    lines = [line for source_line in text.replace('\r', '').split('\n') for line in wrapped_lines(source_line)]
    lines = lines[:max(1, int(height / line_height))]
    path_groups = []

    for line_index, line in enumerate(lines):
        glyph_names = [cmap.get(ord(char), '.notdef') for char in line]
        line_width = sum(advances[glyph_name][0] for glyph_name in glyph_names) * scale
        cursor = (width - line_width) / 2 if centered else 0
        baseline = top + font_size * 0.88 + line_index * line_height
        for glyph_name in glyph_names:
            glyph = glyph_set[glyph_name]
            pen = SVGPathPen(glyph_set)
            glyph.draw(pen)
            path = pen.getCommands()
            if path:
                path_groups.append(
                    f'<path d="{path}" transform="translate({left + cursor:.3f} {baseline:.3f}) '
                    f'scale({scale:.7f} {-scale:.7f})"/>'
                )
            cursor += advances[glyph_name][0] * scale

    return f'<g fill="white" stroke="none">{"".join(path_groups)}</g>'


def build_pdf(snapshot: dict, transparent_doll_bytes: bytes | None) -> bytes:
    if not can_export_pdf():
        raise PDFExportError('Скачивание PDF недоступно до подтверждения права экспорта.')

    style = snapshot.get('style')
    if style not in {'monster_high', 'bratz'}:
        raise PDFExportError('Стиль проекта не поддерживает PDF.')
    settings = snapshot.get('settings') if isinstance(snapshot.get('settings'), dict) else {}

    template_dir = PROJECT_ROOT / 'templates' / ('monster-high' if style == 'monster_high' else 'bratz')
    sheet_files = MONSTER_SHEET_FILES if style == 'monster_high' else BRATZ_SHEET_FILES
    output = PdfWriter()

    for index, filename in enumerate(sheet_files):
        template_path = template_dir / filename
        if not template_path.is_file():
            raise PDFExportError(f'Шаблон не найден: {filename}')
        svg_source = _replace_svg_colors(template_path.read_text(encoding='utf-8'), style, settings)
        base_pdf = cairosvg.svg2pdf(bytestring=svg_source.encode('utf-8'), output_width=595, output_height=842)
        base_page = PdfReader(BytesIO(base_pdf)).pages[0]
        base_page.scale_to(595.28, 841.89)

        overlay_pdf = _svg_overlay(transparent_doll_bytes, _doll_name(settings), style, index, settings)
        overlay_page = PdfReader(BytesIO(overlay_pdf)).pages[0]
        overlay_page.scale_to(595.28, 841.89)
        base_page.merge_page(overlay_page)
        output.add_page(base_page)

    result = BytesIO()
    output.write(result)
    pdf_bytes = result.getvalue()
    if not pdf_bytes.startswith(b'%PDF-'):
        raise PDFExportError('Не удалось сформировать PDF.')
    return pdf_bytes
