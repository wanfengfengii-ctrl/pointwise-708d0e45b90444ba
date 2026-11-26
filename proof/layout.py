from dataclasses import dataclass

from proof.linebreak import wrap_caption_lines
from proof.screen import ScreenSpec, fits_screen
from source.revisions import FrozenRevision


@dataclass(frozen=True)
class CaptionLayout:
    paragraph_id: str
    source: str
    lines: tuple[str, ...]


@dataclass(frozen=True)
class ProofLayout:
    revision_id: int
    screen: ScreenSpec
    captions: tuple[CaptionLayout, ...]
    diagnostics: tuple[str, ...]


def build_layout(revision: FrozenRevision, screen: ScreenSpec) -> ProofLayout:
    captions = []
    diagnostics = []
    for paragraph in revision.paragraphs:
        if not paragraph.text.strip('\r\n'):
            continue
        lines = wrap_caption_lines(paragraph.text, screen.columns)
        captions.append(CaptionLayout(paragraph.paragraph_id, paragraph.source, lines))
        if not fits_screen(lines, screen):
            diagnostics.append(f'段落 {paragraph.paragraph_id} 需要 {len(lines)} 行，展屏最多 {screen.max_lines} 行')
    if not captions:
        diagnostics.append('全稿没有可播放的字幕')
    return ProofLayout(revision.revision_id, screen, tuple(captions), tuple(diagnostics))
