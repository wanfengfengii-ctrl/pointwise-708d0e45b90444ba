from dataclasses import dataclass


@dataclass(frozen=True)
class Paragraph:
    paragraph_id: str
    text: str
    source: str


class DuplicateParagraphError(ValueError):
    pass


def validate_ordered_paragraphs(paragraphs):
    ordered = tuple(paragraphs)
    seen = set()
    for paragraph in ordered:
        if not isinstance(paragraph, Paragraph):
            raise ValueError('段落格式无效')
        if not all(isinstance(value, str) for value in
                   (paragraph.paragraph_id, paragraph.text, paragraph.source)):
            raise ValueError('段号、正文和出处须为文字')
        if not paragraph.paragraph_id.strip() or paragraph.paragraph_id != paragraph.paragraph_id.strip():
            raise ValueError('段号必填且首尾不得有空白')
        if not paragraph.source.strip():
            raise ValueError(f'段落 {paragraph.paragraph_id} 缺少出处')
        if paragraph.paragraph_id in seen:
            raise DuplicateParagraphError(f'段号重复：{paragraph.paragraph_id}')
        seen.add(paragraph.paragraph_id)
    return ordered
