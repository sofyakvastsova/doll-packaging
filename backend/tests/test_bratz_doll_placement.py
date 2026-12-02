from io import BytesIO
from xml.etree import ElementTree

import pytest
from PIL import Image

from app.services.export.pdf_export import _bratz_half_doll_svg


@pytest.mark.parametrize('size', [(100, 100), (100, 300), (300, 100)])
def test_half_doll_cut_aligns_with_bottom_of_first_background(size):
    image = BytesIO()
    Image.new('RGBA', size, 'red').save(image, format='PNG')
    svg = ElementTree.fromstring(f'<svg xmlns="http://www.w3.org/2000/svg">{_bratz_half_doll_svg(image.getvalue())}</svg>')
    rectangle = svg.find('.//{http://www.w3.org/2000/svg}rect')
    rendered = svg.find('.//{http://www.w3.org/2000/svg}image')
    assert rectangle is not None and rendered is not None
    assert float(rectangle.get('y')) + float(rectangle.get('height')) == pytest.approx(829, abs=0.001)
    assert float(rectangle.get('height')) == pytest.approx(float(rendered.get('height')) / 2, abs=0.001)
    assert float(rendered.get('width')) == pytest.approx(595 * 0.30, abs=0.001)