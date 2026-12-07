"""Prepare chat images using TalkApp's bounded JPEG and EXIF workflow."""

import base64
from pathlib import Path
from uuid import uuid4

from PIL import Image, ImageOps


def prepare_chat_image(path, folder):
    folder = Path(folder) / 'chat_images'
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f'{uuid4().hex}.jpg'
    with Image.open(path) as original:
        original.draft('RGB', (1600, 1600))
        original.thumbnail((1600, 1600))
        with ImageOps.exif_transpose(original) as image, image.convert('RGB') as rgb:
            rgb.save(target, format='JPEG', quality=85)
    return str(target)


def chat_image_data(path):
    return 'data:image/jpeg;base64,' + base64.b64encode(Path(path).read_bytes()).decode('ascii')
