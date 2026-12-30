"""Render our original SVG branding assets; uses the existing Qt/Pillow stack."""
import os
from pathlib import Path
import subprocess

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]


def render(source, destination, width, height):
    image = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
    image.fill(0)
    renderer = QSvgRenderer(str(source))
    if not renderer.isValid():
        raise ValueError('Invalid branding SVG: '+str(source))
    painter = QPainter(image)
    renderer.render(painter)
    painter.end()
    if not image.save(str(destination)):
        raise RuntimeError('Cannot save asset: '+str(destination))


def main():
    app = QGuiApplication.instance() or QGuiApplication([])
    assets = ROOT/'release/assets'
    iconset = ROOT/'out/release-build/branding/AppIcon.iconset'
    iconset.mkdir(parents=True, exist_ok=True)
    for size in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            name = f'icon_{size}x{size}'+('@2x' if scale == 2 else '')+'.png'
            render(assets/'app-icon.svg', iconset/name, size*scale, size*scale)
    render(assets/'app-icon.svg', assets/'app-icon.png', 1024, 1024)
    Image.open(assets/'app-icon.png').save(assets/'app-icon.ico', sizes=[(s,s) for s in (16,32,48,64,128,256)])
    subprocess.run(['iconutil','--convert','icns','--output',str(assets/'app-icon.icns'),str(iconset)],check=True)
    render(assets/'dmg-background.svg', assets/'dmg-background.png', 700, 440)
    render(assets/'dmg-background.svg', assets/'dmg-background@2x.png', 1400, 880)


if __name__ == '__main__':
    main()
