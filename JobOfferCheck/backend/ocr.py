"""Bounded local English OCR. No image files or outbound requests."""

from io import BytesIO
from pathlib import Path
import re
import subprocess
import sys
from time import monotonic

import numpy as np
from PIL import Image, ImageOps


def _opencv():
    try:
        import cv2
    except ModuleNotFoundError:
        # Optional project-local wheel for machines using a shared Python.
        local = Path(__file__).resolve().parents[1] / ".local/opencv"
        if not local.is_dir():
            return None
        sys.path.insert(0, str(local))
        try:
            import cv2
        finally:
            sys.path.remove(str(local))
    return cv2


try:
    cv = _opencv()
except (OSError, ImportError):
    cv = None


class OCRUnavailable(Exception):
    pass


def variants(gray):
    if cv is None or min(gray.size) < 16:
        yield gray
        yield gray.point(lambda p: 0 if p > 155 else 255)
        return
    img = np.asarray(gray)
    if np.median(img[::5, ::5]) < 115:
        img = cv.bitwise_not(img)
    if max(gray.size) <= 1200:
        # Smoothing before Otsu separates tiny type from JPEG blocks.
        blur = cv.GaussianBlur(img, (0, 0), 1.4)
        yield Image.fromarray(blur)
        yield Image.fromarray(
            cv.threshold(blur, 0, 255, cv.THRESH_BINARY + cv.THRESH_OTSU)[1]
        )
        yield Image.fromarray(cv.fastNlMeansDenoising(img, None, 16, 7, 17))
        return
    # Preserve stroke edges on compressed, small text before local thresholding.
    smooth = cv.GaussianBlur(img, (0, 0), 1.2)
    sharp = cv.addWeighted(img, 1.6, smooth, -0.6, 0)
    yield Image.fromarray(sharp)
    if max(gray.size) >= 1600 and min(gray.size) >= 650:
        # Opposite polarity often recovers light text in coloured salary banners.
        yield Image.fromarray(
            cv.threshold(np.asarray(gray), 155, 255, cv.THRESH_BINARY_INV)[1]
        )
    enhanced = cv.createCLAHE(clipLimit=1.6, tileGridSize=(8, 8)).apply(img)
    filtered = cv.medianBlur(enhanced, 3)
    binary = cv.adaptiveThreshold(
        filtered, 255, cv.ADAPTIVE_THRESH_GAUSSIAN_C, cv.THRESH_BINARY, 35, 10
    )
    yield Image.fromarray(binary)


def read_screenshot(data: bytes) -> str:
    with Image.open(BytesIO(data)) as image:
        image = ImageOps.exif_transpose(image).convert("RGBA")
        image.thumbnail((3200, 3200), Image.Resampling.LANCZOS)
        background = Image.new("RGB", image.size, "white")
        background.paste(image, mask=image.getchannel("A"))
        gray = ImageOps.autocontrast(ImageOps.grayscale(background))
        factor = min(3, 2800 // max(gray.size))
        if factor > 1:
            gray = gray.resize(
                (gray.width * factor, gray.height * factor), Image.Resampling.LANCZOS
            )
    deadline = monotonic() + 10
    readings: list[tuple[float, str]] = []
    for variant in variants(gray):
        buffer = BytesIO()
        variant.save(buffer, format="PNG")
        try:
            result = subprocess.run(
                ["tesseract", "stdin", "stdout", "-l", "eng", "--psm", "6", "tsv"],
                input=buffer.getvalue(),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                check=True,
                timeout=max(0.01, deadline - monotonic()),
            )
        except subprocess.TimeoutExpired as exc:
            if readings:
                break
            raise OCRUnavailable("Screenshot reading timed out.") from exc
        except (OSError, subprocess.CalledProcessError) as exc:
            if readings:
                break
            raise OCRUnavailable("Local English OCR is unavailable.") from exc
        lines: dict[tuple, list[str]] = {}
        quality = 0.0
        confidences = []
        for row in result.stdout.decode("utf-8", errors="replace").splitlines()[
            1:10001
        ]:
            cols = row.split("\t", 11)
            if len(cols) != 12 or cols[0] != "5" or not cols[11].strip():
                continue
            try:
                confidence = float(cols[10])
            except ValueError:
                continue
            word = cols[11].strip()
            lines.setdefault(tuple(cols[1:5]), []).append(word)
            confidences.append(confidence)
            quality += (confidence - 40) * min(12, len(re.sub(r"\W", "", word)))
        if lines:
            output = "\n".join(" ".join(words) for words in lines.values())[:20000]
            readings.append((quality, output))
            if (
                len(readings) > 1
                and sum(confidences) / len(confidences) > 90
                and min(confidences) > 60
            ):
                break
    return max(readings, key=lambda pair: pair[0], default=(0.0, ""))[1]
