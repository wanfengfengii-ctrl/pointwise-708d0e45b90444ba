from dataclasses import dataclass

from proof.layout import ProofLayout
from proof.screen import ScreenSpec, fits_screen, make_screen_spec


@dataclass(frozen=True)
class Caption:
    caption_id: str
    revision_id: int
    paragraph_id: str
    source: str
    lines: tuple[str, ...]


@dataclass(frozen=True)
class CaptionPackage:
    release_id: str
    revision_id: int
    screen: ScreenSpec
    captions: tuple[Caption, ...]


def build_package(release_id: str, layout: ProofLayout) -> CaptionPackage:
    captions = tuple(Caption(f'{release_id}:{position}', layout.revision_id,
                             item.paragraph_id, item.source, item.lines)
                     for position, item in enumerate(layout.captions, 1))
    return validate_package(CaptionPackage(release_id, layout.revision_id, layout.screen, captions))


def _valid_label(value):
    return isinstance(value, str) and bool(value.strip())


def validate_package(package: CaptionPackage) -> CaptionPackage:
    if not _valid_label(package.release_id) or package.release_id != package.release_id.strip():
        raise ValueError('发行号无效')
    if type(package.revision_id) is not int or package.revision_id <= 0:
        raise ValueError('修订号无效')
    screen = package.screen
    if screen != make_screen_spec(screen.columns, screen.max_lines):
        raise ValueError('展屏规格不一致')
    if not package.captions:
        raise ValueError('字幕包没有可播字幕')
    paragraphs = set()
    for position, caption in enumerate(package.captions, 1):
        if caption.caption_id != f'{package.release_id}:{position}':
            raise ValueError('字幕编号与发行号或包内顺序不符')
        if type(caption.revision_id) is not int or caption.revision_id != package.revision_id:
            raise ValueError('字幕与包的修订号不一致')
        if not _valid_label(caption.paragraph_id) or not _valid_label(caption.source):
            raise ValueError('字幕缺少原段出处')
        if caption.paragraph_id in paragraphs:
            raise ValueError('包内原段号重复')
        paragraphs.add(caption.paragraph_id)
        if (not all(isinstance(line, str) and '\r' not in line and '\n' not in line for line in caption.lines)
                or not any(caption.lines) or not fits_screen(caption.lines, screen)):
            raise ValueError('字幕行文或尺寸无效')
    return package


def find_caption(package: CaptionPackage, caption_id: str) -> Caption:
    for caption in package.captions:
        if caption.caption_id == caption_id:
            return caption
    raise KeyError(f'发行 {package.release_id} 下无字幕 {caption_id}')
