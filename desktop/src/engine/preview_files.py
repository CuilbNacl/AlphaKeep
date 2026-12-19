from pathlib import Path
from tempfile import TemporaryDirectory
from PIL import Image, ImageOps
from pipeline import digest

class Leases:
    def __init__(self, cache):
        self.cache, self.active = cache, {}

    def open(self, names, hashes):
        if hashes is not None and [digest(n) for n in names] != hashes:
            raise ValueError("原图或成品已改变，请重新生成预览")
        paths, lease = [], ""
        try:
            for i, name in enumerate(names):
                path = Path(name)
                with Image.open(path) as im:
                    if im.format not in ("PNG","JPEG","BMP") or im.getexif().get(274,1)!=1:
                        if not lease:
                            temp = TemporaryDirectory(prefix="pair-", dir=self.cache)
                            lease = Path(temp.name).name
                            self.active[lease] = temp
                        path = Path(temp.name)/f"full-{i}.png"
                        ImageOps.exif_transpose(im).convert("RGBA").save(path,compress_level=1)
                paths.append(str(path))
            return paths, lease
        except Exception:
            self.release(lease)
            raise

    def release(self, lease):
        if lease in self.active:
            self.active.pop(lease).cleanup()

    def close(self):
        for lease in list(self.active):
            self.release(lease)

