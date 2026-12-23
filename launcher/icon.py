"""Build the Windows icon from the desktop assistant's cube mark."""

from pathlib import Path
from PIL import Image, ImageDraw


def build():
    image = Image.new("RGBA", (1024, 1024))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((24, 24, 999, 999), 226, fill="#122728", outline="#385753", width=17)
    draw.polygon([(512, 148), (798, 312), (512, 480), (226, 312)], fill="#adf6d0")
    draw.polygon([(195, 365), (482, 532), (482, 869), (195, 700)], fill="#63d9ae")
    draw.polygon([(829, 365), (542, 532), (542, 869), (829, 700)], fill="#309c91")
    draw.polygon([(828, 73), (853, 151), (931, 176), (853, 201), (828, 279),
                  (803, 201), (725, 176), (803, 151)], fill="#f3ffeb")
    sizes = [(s, s) for s in (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)]
    image.save(Path(__file__).with_name("assistant.ico"), sizes=sizes)


if __name__ == "__main__":
    build()
