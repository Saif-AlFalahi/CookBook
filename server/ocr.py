"""Text and barcode reader. Runs in its own venv (/opt/littlebylittle/ocr, see setup.sh), called by scan.py.
stdin: JSON list of base64 JPEGs. stdout: {"barcode": str|null, "reads": [[items per photo] x2]}, item = [text, score, [[x, y] x4]]."""
import base64, io, json, logging, os, sys
import numpy as np, zxingcpp
from PIL import Image, ImageOps
from rapidocr import RapidOCR

SIDE = 2000  # the reader shrinks anything larger itself
logging.disable(logging.CRITICAL)
if hasattr(os, "nice"): os.nice(10)  # the VPS also runs other sites
engine = RapidOCR(params={"EngineConfig.onnxruntime.intra_op_num_threads": 4, "EngineConfig.onnxruntime.inter_op_num_threads": 1})


def read(im):
    r = engine(np.asarray(im)[:, :, ::-1], use_cls=False)
    return [] if r.boxes is None else [[t, float(s), b.tolist()] for t, s, b in zip(r.txts, r.scores, r.boxes)]


def upright(im):
    """The photo the right way up, and its text. A sideways table would swap rows and columns."""
    first = read(im); words = [i for i in first if len(i[0]) > 3]
    if not words: return im, first
    tall = sum(abs(b[3][1] - b[0][1]) > 1.5 * abs(b[1][0] - b[0][0]) for _, _, b in words) * 2 > len(words)
    if not tall and sum(i[1] for i in words) / len(words) > .75: return im, first
    turned = [(t, read(t)) for t in (im.rotate(a, expand=True) for a in ((90, 270) if tall else (180,)))]
    return max(turned + [(im, first)] * (not tall), key=lambda p: sum(s * len(t) for t, s, _ in p[1]))


def main():
    barcode, reads = None, [[], []]
    for data in json.load(sys.stdin):
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(base64.b64decode(data)))).convert("RGB")
        found = [c.text for c in zxingcpp.read_barcodes(im) if c.text.isdigit() and len(c.text) in (8, 12, 13)]
        barcode = barcode or (found[0] if found else None)
        im, first = upright(ImageOps.contain(im, (SIDE, SIDE)))
        # A second size gives the reader different pixels, so a shaky digit rarely comes out the same wrong way twice.
        second = read(ImageOps.autocontrast(im.resize((int(im.width * .77), int(im.height * .77)), Image.LANCZOS)))
        reads[0].append(first); reads[1].append(second)
    json.dump({"barcode": barcode, "reads": reads}, sys.stdout)


if __name__ == "__main__": main()
