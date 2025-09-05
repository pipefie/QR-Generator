#!/usr/bin/env python3
from __future__ import annotations

import base64
import hashlib
import mimetypes
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Tuple

import typer

# ---- QR generation (PNG/styled) ----
import qrcode
from qrcode.exceptions import DataOverflowError
from qrcode.image.pil import PilImage
from qrcode.image.styledpil import StyledPilImage
from qrcode.image.styles import moduledrawers as md
from PIL import Image, ImageDraw, ImageOps

# ---- Vector output ----
import segno

# ---- Decoding ----
import cv2  # OpenCV

app = typer.Typer(add_completion=False, help="QR code generator / decoder / restyler")

# -------- Utilities --------

ECC_MAP = {
    "L": qrcode.constants.ERROR_CORRECT_L,
    "M": qrcode.constants.ERROR_CORRECT_M,
    "Q": qrcode.constants.ERROR_CORRECT_Q,
    "H": qrcode.constants.ERROR_CORRECT_H,
}


def _resolve_module_drawer(style: str):
    style = style.lower()
    if style == "square":
        return md.SquareModuleDrawer()
    if style == "rounded":
        return md.RoundedModuleDrawer()
    if style == "circle":
        return md.CircleModuleDrawer()
    if style == "gapped":
        return md.GappedSquareModuleDrawer()
    raise typer.BadParameter(f"Unknown style '{style}'. Options: square, rounded, circle, gapped.")


def _prepare_payload_from_file(
    file_path: Path,
    *,
    embed_file: bool,
    max_embed_bytes: int = 2048,
    force: bool = False,
) -> Tuple[str, str]:
    """
    Returns (payload_text, note).
    If embed_file=True and file small enough (or force=True), returns a data: URI.
    Otherwise returns a short descriptor with name + size + sha256 (human-useful).
    """
    data = file_path.read_bytes()
    size = len(data)
    mime, _ = mimetypes.guess_type(str(file_path))
    mime = mime or "application/octet-stream"

    if embed_file:
        if size <= max_embed_bytes or force:
            b64 = base64.b64encode(data).decode("ascii")
            payload = f"data:{mime};base64,{b64}"
            note = f"Embedded {size} bytes as data URI ({mime})."
            return payload, note
        else:
            raise typer.BadParameter(
                f"File is {size} bytes which exceeds the default embed limit ({max_embed_bytes}). "
                f"Use --force-embed to override or consider hosting the file and encoding a URL instead."
            )

    # Non-embedded: include a compact descriptor
    sha = hashlib.sha256(data).hexdigest()[:16]
    payload = f"FILE:{file_path.name}|size={size}|sha256={sha}"
    note = (
        "Did not embed file bytes. Encoded a short descriptor instead. "
        "Typically you should encode a URL to the file, not raw bytes."
    )
    return payload, note


def _add_logo_center(img: Image.Image, logo_path: Path, size_frac: float = 0.2, pad: int = 10, corner_radius: int = 20) -> Image.Image:
    """
    Overlays a logo in the center. size_frac is relative to the QR min dimension.
    Adds a white rounded rectangle backdrop to preserve contrast.
    """
    logo = Image.open(logo_path).convert("RGBA")
    qr_w, qr_h = img.size
    target = int(min(qr_w, qr_h) * size_frac)
    # Preserve aspect ratio
    logo.thumbnail((target, target), Image.LANCZOS)

    # Backdrop rectangle
    bx, by = logo.size
    backdrop = Image.new("RGBA", (bx + 2 * pad, by + 2 * pad), (255, 255, 255, 255))
    # Rounded corners
    mask = Image.new("L", backdrop.size, 0)
    draw = ImageDraw.Draw(mask)
    draw.rounded_rectangle([0, 0, backdrop.size[0], backdrop.size[1]], corner_radius, fill=255)
    backdrop.putalpha(mask)

    # Composite backdrop + logo
    composite = Image.new("RGBA", backdrop.size, (0, 0, 0, 0))
    composite.alpha_composite(backdrop, (0, 0))
    composite.alpha_composite(logo, (pad, pad))

    # Paste at center
    px = (qr_w - composite.size[0]) // 2
    py = (qr_h - composite.size[1]) // 2
    base = img.convert("RGBA")
    base.alpha_composite(composite, (px, py))
    return base


@dataclass
class Style:
    style: str = "square"      # square|rounded|circle|gapped
    fill_color: str = "black"  # CSS-like color or hex
    back_color: str = "white"
    border: int = 4            # quiet zone in modules
    box_size: int = 10         # pixel size of one module (PNG only)


def generate_png(
    payload: str,
    out_path: Path,
    ecc: str = "M",
    style: Style = Style(),
    version: Optional[int] = None,
    logo: Optional[Path] = None,
) -> Path:
    """Generate a styled PNG using qrcode+Pillow."""
    if ecc not in ECC_MAP:
        raise typer.BadParameter("ecc must be one of L,M,Q,H")
    qr = qrcode.QRCode(
        version=version,  # None => auto
        error_correction=ECC_MAP[ecc],
        box_size=style.box_size,
        border=style.border,
    )
    qr.add_data(payload)
    try:
        qr.make(fit=True)
    except DataOverflowError:
        raise typer.BadParameter(
            "Data too large for selected version/error correction. "
            "Try higher version (or None), lower ECC, or reduce payload."
        )

    module_drawer = _resolve_module_drawer(style.style)
    img = qr.make_image(
        image_factory=StyledPilImage if style.style != "square" else PilImage,
        module_drawer=module_drawer if style.style != "square" else None,
        fill_color=style.fill_color,
        back_color=style.back_color,
    ).convert("RGBA")

    # Optional logo: recommend ECC 'H' when using a sizable logo
    if logo:
        img = _add_logo_center(img, logo, size_frac=0.20 if style.box_size >= 8 else 0.15)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)
    return out_path


def generate_vector(
    payload: str,
    out_path: Path,
    ecc: str = "M",
    dark: str = "black",
    light: str = "white",
    version: Optional[int] = None,
    border: int = 4,
) -> Path:
    """Generate SVG/PDF/EPS with segno (vector, color only, no fancy shapes)."""
    if ecc not in "LMQH":
        raise typer.BadParameter("ecc must be one of L,M,Q,H")
    q = segno.make(payload, error=ecc, version=version)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ext = out_path.suffix.lower()
    if ext == ".svg":
        q.save(out_path, scale=1, border=border, dark=dark, light=light)
    elif ext == ".pdf":
        q.save(out_path, border=border, dark=dark, light=light)
    elif ext == ".eps":
        q.save(out_path, border=border, dark=dark, light=light)
    else:
        raise typer.BadParameter("Vector output supports .svg, .pdf, .eps")
    return out_path


def decode_qr(image_path: Path) -> Tuple[Optional[str], int]:
    """Decode QR(s) using OpenCV. Returns (first_payload, count)."""
    img = cv2.imread(str(image_path))
    if img is None:
        raise typer.BadParameter(f"Could not open image: {image_path}")
    detector = cv2.QRCodeDetector()

    # Try multi first
    try:
        retval, decoded_info, points, _ = detector.detectAndDecodeMulti(img)
        if retval and decoded_info:
            texts = [t for t in decoded_info if t]
            return (texts[0] if texts else None, len(decoded_info))
    except Exception:
        pass

    txt, pts = detector.detectAndDecode(img)
    if txt:
        return txt, 1
    return None, 0

# -------- CLI Commands --------

@app.command(help="Generate a QR code (PNG by default; SVG/PDF/EPS for vector).")
def generate(
    content: Optional[str] = typer.Option(None, "--content", "-c", help="Text/URL to encode (if not provided you'll be prompted)."),
    file: Optional[Path] = typer.Option(None, "--file", "-f", exists=True, file_okay=True, dir_okay=False, help="Path to a file to encode."),
    output: Path = typer.Option(Path("qr.png"), "--output", "-o", help="Output path (.png/.svg/.pdf/.eps)."),
    ecc: str = typer.Option("M", "--ecc", help="Error correction (L/M/Q/H). Use H for logos."),
    version: Optional[int] = typer.Option(None, "--version", help="QR version (1-40) or None=auto."),
    style_name: str = typer.Option("square", "--style", help="square|rounded|circle|gapped (PNG only)."),
    fill_color: str = typer.Option("black", "--fill-color", help="Dark color (PNG). For vector use --dark."),
    back_color: str = typer.Option("white", "--back-color", help="Light color (PNG). For vector use --light."),
    border: int = typer.Option(4, "--border", help="Quiet zone in modules."),
    box_size: int = typer.Option(10, "--box-size", help="Module pixel size (PNG)."),
    logo: Optional[Path] = typer.Option(None, "--logo", help="Optional center logo (PNG w/ transparency works best)."),
    embed_file: bool = typer.Option(False, "--embed-file", help="If --file given, embed bytes as data: URI when small."),
    force_embed: bool = typer.Option(False, "--force-embed", help="Allow embedding a large file (not recommended)."),
    dark: str = typer.Option("black", "--dark", help="Vector dark color (.svg/.pdf/.eps)."),
    light: str = typer.Option("white", "--light", help="Vector light color (.svg/.pdf/.eps)."),
):
    if (content is None) and (file is None):
        # Interactive prompt
        choice = typer.prompt("What do you want to encode? (text/url/file)", default="text").strip().lower()
        if choice.startswith("f"):
            p = Path(typer.prompt("Enter file path"))
            if not p.exists() or not p.is_file():
                raise typer.BadParameter(f"Not a file: {p}")
            file = p
            embed_file = typer.confirm("Embed bytes as data: URI? (only for small files)", default=False)
            if embed_file:
                force_embed = typer.confirm("Force embed even if large? (not recommended)", default=False)
        else:
            content = typer.prompt("Paste the text or URL to encode")

    if file:
        payload, note = _prepare_payload_from_file(file, embed_file=embed_file, force=force_embed)
        typer.echo(f"[info] {note}")
    elif content is not None:
        payload = content
    else:
        raise typer.BadParameter("You must provide --content or --file")

    ext = output.suffix.lower()
    if ext in {".svg", ".pdf", ".eps"}:
        # vector path (no fancy module shapes or logos)
        generate_vector(payload, output, ecc=ecc, dark=dark, light=light, version=version, border=border)
        typer.echo(f"[ok] wrote {output}")
        if logo:
            typer.echo("[warn] Logos and styled modules are PNG-only; vector backends ignore --logo/--style.")
        return

    # raster path (PNG)
    style = Style(style=style_name, fill_color=fill_color, back_color=back_color, border=border, box_size=box_size)
    if logo and ecc != "H":
        typer.echo("[tip] Consider --ecc H when using a logo to keep it scannable.")
    path = generate_png(payload, output, ecc=ecc, style=style, version=version, logo=logo)
    typer.echo(f"[ok] wrote {path}")


@app.command(help="Decode a QR image and print the payload.")
def decode(
    image: Path = typer.Argument(..., exists=True, file_okay=True, dir_okay=False),
):
    text, count = decode_qr(image)
    if text:
        typer.echo(f"[ok] decoded {count} QR(s). First payload:\n{text}")
    else:
        typer.echo("[err] could not decode a QR from the image", err=True)
        raise typer.Exit(2)


@app.command(help="Restyle or change the payload of an existing QR (decode then regenerate).")
def edit(
    image: Path = typer.Argument(..., exists=True, help="Existing QR image to decode."),
    output: Path = typer.Option(Path("qr_edited.png"), "--output", "-o"),
    new_content: Optional[str] = typer.Option(None, "--new-content", "-c", help="If omitted, reuse decoded payload."),
    ecc: str = typer.Option("M", "--ecc"),
    style_name: str = typer.Option("square", "--style"),
    fill_color: str = typer.Option("black", "--fill-color"),
    back_color: str = typer.Option("white", "--back-color"),
    border: int = typer.Option(4, "--border"),
    box_size: int = typer.Option(10, "--box-size"),
    logo: Optional[Path] = typer.Option(None, "--logo"),
):
    text, count = decode_qr(image)
    if not text:
        typer.echo("[err] could not decode the source image; cannot edit.", err=True)
        raise typer.Exit(2)
    typer.echo(f"[ok] decoded payload from {count} QR(s).")

    payload = new_content if new_content is not None else text
    style = Style(style=style_name, fill_color=fill_color, back_color=back_color, border=border, box_size=box_size)
    out = generate_png(payload, output, ecc=ecc, style=style, version=None, logo=logo)
    typer.echo(f"[ok] wrote {out}")


def main():
    """
    If run with no args: launch an interactive wizard (friendly first-run).
    Otherwise, treat as normal Typer CLI.
    """
    if len(sys.argv) == 1:
        typer.echo("QR Tool Wizard\n--------------")
        choice = typer.prompt("Action (generate/decode/edit)", default="generate").strip().lower()
        if choice.startswith("d"):
            img = Path(typer.prompt("Image path to decode"))
            typer.run(lambda: decode(img))  # simple bridge
        elif choice.startswith("e"):
            img = Path(typer.prompt("Existing QR image to edit"))
            out = Path(typer.prompt("Output image", default="qr_edited.png"))
            typer.run(lambda: edit(img, out))
        else:
            # generate flow
            typer.run(generate)
    else:
        app()


if __name__ == "__main__":
    main()
