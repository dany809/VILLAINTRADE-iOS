"""Reference input cannot enter frozen payloads; original product imagery can."""
import importlib.util
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('vt_build_media_test', ROOT / 'scripts/build-backend.py')
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)

@pytest.mark.parametrize('name', ['public/assets/reference.mp4', 'apps/mobile/dist/reference.WEBM',
    'public/reference-frames/frame.png', 'public/reference-video/original.dat'])
def test_backend_freeze_rejects_reference_media_before_packaging(tmp_path, name):
    file = tmp_path / name
    file.parent.mkdir(parents=True)
    file.write_bytes(b'CONTROLLED_REFERENCE_FIXTURE')
    with pytest.raises(ValueError, match='Reference media'):
        build.validate_release_assets(tmp_path)

def test_original_generated_product_images_remain_allowed(tmp_path):
    file = tmp_path / 'public/assets/penthouse-dusk.webp'
    file.parent.mkdir(parents=True)
    file.write_bytes(b'ORIGINAL_GENERATED_IMAGE_FIXTURE')
    build.validate_release_assets(tmp_path)
