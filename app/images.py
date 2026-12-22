"""
Product pictures: uploaded photos, or a drawn placeholder until a photo exists.
"""

import secrets
from pathlib import Path

from flask import current_app

ALLOWED_TYPES = {
    # file signature (first bytes) -> extension. We check the content,
    # not just the file name, so a renamed file cannot sneak through.
    b"\xff\xd8\xff": "jpg",
    b"\x89PNG\r\n\x1a\n": "png",
}


def detect_image_type(head: bytes) -> str | None:
    for signature, ext in ALLOWED_TYPES.items():
        if head.startswith(signature):
            return ext
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


def save_upload(file_storage) -> str:
    """Save an uploaded image with a random name. Returns the file name.
    Raises ValueError if the file is not a JPG, PNG or WebP image."""
    data = file_storage.read()
    ext = detect_image_type(data[:12])
    if ext is None:
        raise ValueError("Bilden måste vara JPG, PNG eller WebP.")
    name = f"{secrets.token_hex(12)}.{ext}"
    (Path(current_app.config["UPLOAD_FOLDER"]) / name).write_bytes(data)
    return name


def delete_upload(name: str | None) -> None:
    if name:
        path = Path(current_app.config["UPLOAD_FOLDER"]) / Path(name).name
        path.unlink(missing_ok=True)


# ---------- Drawn placeholder pictures ----------

SHAPES = {
    "jar": """
      <rect x="70" y="80" width="100" height="22" rx="6" fill="#ffffff" opacity=".85"/>
      <rect x="62" y="100" width="116" height="78" rx="14" fill="{c}"/>
      <rect x="62" y="128" width="116" height="22" fill="#ffffff" opacity=".35"/>""",
    "bottle": """
      <rect x="104" y="40" width="32" height="26" rx="4" fill="#ffffff" opacity=".85"/>
      <rect x="82" y="64" width="76" height="120" rx="18" fill="{c}"/>
      <rect x="82" y="104" width="76" height="34" fill="#ffffff" opacity=".35"/>""",
    "dropper": """
      <ellipse cx="120" cy="44" rx="14" ry="12" fill="#ffffff" opacity=".85"/>
      <rect x="108" y="52" width="24" height="26" rx="3" fill="#ffffff" opacity=".85"/>
      <rect x="90" y="76" width="60" height="106" rx="14" fill="{c}"/>
      <rect x="90" y="112" width="60" height="28" fill="#ffffff" opacity=".35"/>""",
    "tube": """
      <path d="M86 46 H154 L146 160 H94 Z" fill="{c}"/>
      <rect x="100" y="160" width="40" height="26" rx="4" fill="#ffffff" opacity=".85"/>
      <rect x="90" y="88" width="60" height="26" fill="#ffffff" opacity=".35"/>""",
    "lipstick": """
      <path d="M108 52 L132 40 L132 92 L108 92 Z" fill="{c}"/>
      <rect x="102" y="90" width="36" height="22" rx="3" fill="#d9c08a"/>
      <rect x="96" y="110" width="48" height="74" rx="6" fill="#2f2a2b"/>""",
    "palette": """
      <rect x="52" y="74" width="136" height="96" rx="12" fill="#2f2a2b"/>
      <circle cx="84" cy="104" r="15" fill="{c}"/>
      <circle cx="120" cy="104" r="15" fill="{c}" opacity=".7"/>
      <circle cx="156" cy="104" r="15" fill="{c}" opacity=".45"/>
      <circle cx="84" cy="142" r="15" fill="{c}" opacity=".55"/>
      <circle cx="120" cy="142" r="15" fill="{c}" opacity=".85"/>
      <circle cx="156" cy="142" r="15" fill="{c}" opacity=".3"/>""",
    "perfume": """
      <rect x="108" y="42" width="24" height="18" rx="3" fill="#d9c08a"/>
      <rect x="114" y="58" width="12" height="14" fill="#d9c08a"/>
      <rect x="76" y="70" width="88" height="110" rx="22" fill="{c}" opacity=".9"/>
      <rect x="92" y="108" width="56" height="30" rx="4" fill="#ffffff" opacity=".5"/>""",
}


BG = "#F4ECF2"   # lilac mist – the same colour as the arched image frames


def placeholder_svg(shape: str, color: str, transparent: bool = False) -> str:
    # Only allow a plain #rrggbb colour, so nothing else can be injected into the SVG
    if not (len(color) == 7 and color.startswith("#")
            and all(ch in "0123456789abcdefABCDEF" for ch in color[1:])):
        color = "#d8a7b1"
    body = SHAPES.get(shape, SHAPES["bottle"]).format(c=color)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 220">'
        + ("" if transparent else f'<rect width="240" height="220" fill="{BG}"/>')
        + '<ellipse cx="120" cy="190" rx="70" ry="8" fill="#2E1A2B" opacity=".07"/>'
        f"{body}</svg>"
    )
