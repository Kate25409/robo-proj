#!/usr/bin/env python3
"""
Конвертер лиц из PNG (папка faces/) в готовый модуль MicroPython (firmware/faces.py)
для OLED SSD1306 128x64 (формат framebuf.MONO_VLSB, 1024 байта на кадр).

Использование:
    python3 tools/build_faces.py

После редактирования любой картинки в faces/*.png просто запустите скрипт заново —
он обновит firmware/faces.py и превью faces/_preview_sheet.png.
"""

import base64
import json
import re
from pathlib import Path
from PIL import Image, ImageDraw
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
FACES_DIR = ROOT / "faces"
OUTPUT_PY = ROOT / "firmware" / "faces.py"
GUIDE_HTML = ROOT / "docs" / "assembly-guide.html"
INDEX_HTML = ROOT / "docs" / "index.html"
PREVIEW_PNG = FACES_DIR / "_preview_sheet.png"

WIDTH = 128
HEIGHT = 64

# Порядок эмоций для Кнопки 2 на роботе (все 11 нарисованных эмоций)
ORDERED_MOODS = [
    "neutral",
    "sad",
    "cry",
    "surprised",
    "devil",
    "coffee",
    "smile",
    "happy",
    "laugh",
    "sleep",
    "love",
]

# Служебные кадры (моргание), не попадают в круговое переключение эмоций
AUX_FRAMES = ["blink_1", "blink_2"]

# На этих эмоциях автоматическое моргание отключено (нет открытых глаз)
NO_BLINK_MOODS = ("sleep", "coffee", "love")


def png_to_1bit(path: Path, threshold: int = 127) -> np.ndarray:
    """Загружает PNG любого размера и возвращает булеву матрицу 64x128 (белый на чёрном)."""
    img = Image.open(path)
    # Если есть прозрачность — кладём на чистый чёрный фон
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
        bg.paste(rgba, mask=rgba.split()[3])
        gray = bg.convert("L")
    else:
        gray = img.convert("L")

    if gray.size != (WIDTH, HEIGHT):
        # Масштабируем с сохранением пропорций и центрируем на чёрном холсте 128x64
        scale = min(WIDTH / gray.width, HEIGHT / gray.height)
        new_w = max(1, round(gray.width * scale))
        new_h = max(1, round(gray.height * scale))
        resized = gray.resize((new_w, new_h), Image.Resampling.LANCZOS)
        canvas = Image.new("L", (WIDTH, HEIGHT), 0)
        canvas.paste(resized, ((WIDTH - new_w) // 2, (HEIGHT - new_h) // 2))
        gray = canvas

    return np.array(gray) > threshold


def pack_mono_vlsb(bits: np.ndarray) -> bytes:
    """
    Упаковывает булеву матрицу 64x128 в ровно 1024 байта формата framebuf.MONO_VLSB
    (родная раскладка памяти контроллера SSD1306: 8 страниц по 8 пикселей в высоту).
    """
    assert bits.shape == (HEIGHT, WIDTH)
    buf = bytearray(WIDTH * (HEIGHT // 8))
    for page in range(HEIGHT // 8):
        y0 = page * 8
        row_offset = page * WIDTH
        for x in range(WIDTH):
            byte = 0
            for bit in range(8):
                if bits[y0 + bit, x]:
                    byte |= 1 << bit
            buf[row_offset + x] = byte
    return bytes(buf)


def format_bytes_literal(data: bytes, indent: str = "        ", per_line: int = 16) -> str:
    """Форматирует байты в аккуратный многострочный литерал Python."""
    lines = []
    for i in range(0, len(data), per_line):
        chunk = data[i : i + per_line]
        hex_str = "".join(f"\\x{b:02x}" for b in chunk)
        lines.append(f'{indent}b"{hex_str}"')
    return "\n".join(lines)


def save_preview_sheet(frames_bits: dict[str, np.ndarray], order: list[str]) -> None:
    """Сохраняет сводную картинку-превью всех 1-битных кадров 128x64 (увеличение 3x)."""
    scale = 3
    cols = 4
    rows = (len(order) + cols - 1) // cols
    pad = 16
    label_h = 22
    cell_w = WIDTH * scale
    cell_h = HEIGHT * scale + label_h
    sheet = Image.new(
        "RGB",
        (cols * (cell_w + pad) + pad, rows * (cell_h + pad) + pad),
        (244, 244, 245),
    )
    draw = ImageDraw.Draw(sheet)

    for idx, name in enumerate(order):
        r, c = divmod(idx, cols)
        x0 = pad + c * (cell_w + pad)
        y0 = pad + r * (cell_h + pad)
        draw.rectangle(
            [x0 - 2, y0 - 2, x0 + cell_w + 1, y0 + HEIGHT * scale + 1],
            outline=(24, 24, 27),
            width=2,
        )
        img_1bit = Image.fromarray((frames_bits[name].astype(np.uint8)) * 255).convert("RGB")
        up = img_1bit.resize((cell_w, HEIGHT * scale), Image.Resampling.NEAREST)
        sheet.paste(up, (x0, y0))
        draw.text((x0 + 2, y0 + HEIGHT * scale + 5), f"{idx + 1}. {name}", fill=(24, 24, 27))

    sheet.save(PREVIEW_PNG)


def sync_html_guide(moods: list[str], frames_vlsb: dict[str, bytes]) -> bool:
    """Обновляет встроенные MONO_VLSB битовые карты в docs/assembly-guide.html."""
    if not GUIDE_HTML.exists():
        return False
    html = GUIDE_HTML.read_text(encoding="utf-8")
    pattern = re.compile(r"/\* FACES_DATA_START \*/.*?/\* FACES_DATA_END \*/", re.DOTALL)
    if not pattern.search(html):
        return False

    b64_map = {k: base64.b64encode(v).decode("ascii") for k, v in frames_vlsb.items()}
    block = (
        "/* FACES_DATA_START */\n"
        f"  const MOODS = {json.dumps(moods)};\n"
        f"  const NO_BLINK_MOODS = new Set({json.dumps(list(NO_BLINK_MOODS))});\n"
        f"  const FACES_B64 = {json.dumps(b64_map, separators=(',', ':'))};\n"
        "  /* FACES_DATA_END */"
    )
    updated = pattern.sub(lambda _: block, html, count=1)
    GUIDE_HTML.write_text(updated, encoding="utf-8")
    if INDEX_HTML.exists():
        INDEX_HTML.write_text(updated, encoding="utf-8")
    return True


def build() -> None:
    # Собираем все PNG, кроме исходного листа и превью
    png_files = {
        p.stem: p
        for p in sorted(FACES_DIR.glob("*.png"))
        if not p.name.startswith("_") and p.stem != "source_sheet"
    }

    # Сохраняем канонический порядок + любые новые добавленные вручную эмоции
    moods = [m for m in ORDERED_MOODS if m in png_files]
    extra_moods = [k for k in png_files if k not in ORDERED_MOODS and k not in AUX_FRAMES]
    moods.extend(extra_moods)

    all_keys = moods + [k for k in AUX_FRAMES if k in png_files]

    frames_bits: dict[str, np.ndarray] = {}
    frames_vlsb: dict[str, bytes] = {}
    for key in all_keys:
        bits = png_to_1bit(png_files[key])
        frames_bits[key] = bits
        frames_vlsb[key] = pack_mono_vlsb(bits)

    # Генерируем firmware/faces.py
    lines = [
        "# Автоматически сгенерировано из faces/*.png скриптом tools/build_faces.py",
        "# Формат каждого кадра: 1024 байта framebuf.MONO_VLSB (128x64 для OLED SSD1306).",
        "",
        f"MOODS = {tuple(moods)!r}",
        f"NO_BLINK_MOODS = {NO_BLINK_MOODS!r}",
        "",
        "FACES = {",
    ]
    for key in all_keys:
        lines.append(f'    "{key}": (')
        lines.append(format_bytes_literal(frames_vlsb[key]))
        lines.append("    ),")
    lines.extend(
        [
            "}",
            "",
            "",
            'def draw_face(oled, mood="neutral", blink_stage=0):',
            '    """',
            "    Выводит готовый 1-битный кадр лица (128x64) в буфер OLED и обновляет экран.",
            "",
            "    mood: одно из значений MOODS",
            "    blink_stage: 0 (обычно), 1 (полузакрытые глаза), 2 (закрытые глаза)",
            '    """',
            "    if blink_stage == 2 and mood not in NO_BLINK_MOODS and 'blink_2' in FACES:",
            '        key = "blink_2"',
            "    elif blink_stage == 1 and mood not in NO_BLINK_MOODS and 'blink_1' in FACES:",
            '        key = "blink_1"',
            "    else:",
            "        key = mood",
            '    oled.buffer[:] = FACES.get(key, FACES["neutral"])',
            "    oled.show()",
            "",
        ]
    )

    OUTPUT_PY.write_text("\n".join(lines), encoding="utf-8")
    save_preview_sheet(frames_bits, all_keys)
    html_synced = sync_html_guide(moods, frames_vlsb)

    total_kb = sum(len(v) for v in frames_vlsb.values()) / 1024
    print(f"Собрано {len(all_keys)} кадров ({len(moods)} эмоций + моргание), {total_kb:.1f} КБ -> {OUTPUT_PY}")
    if html_synced:
        print(f"Обновлён симулятор OLED -> {GUIDE_HTML}")
    print(f"Эмоции: {', '.join(moods)}")


if __name__ == "__main__":
    build()
