from dataclasses import dataclass, field
from html import escape
from urllib.parse import urlencode


@dataclass(frozen=True)
class Request:
    query: dict[str, list[str]] = field(default_factory=dict)
    form: dict[str, list[str]] = field(default_factory=dict)
    upload: bytes | None = None


@dataclass(frozen=True)
class Page:
    title: str
    body: str
    data: dict
    status: int = 200


@dataclass(frozen=True)
class RawResponse:
    body: bytes
    content_type: str
    filename: str | None = None
    status: int = 200


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def text(value):
    return escape(str(value), quote=True)


def one(fields, name, default=None):
    values = fields.get(name)
    if values is None and default is not None:
        return default
    if values is None or len(values) != 1 or not values[0].strip():
        raise ValueError(f'请提供一项有效的 {name}')
    return values[0].strip()


def positive_int(fields, name):
    value = one(fields, name)
    if not value.isascii() or not value.isdecimal() or len(value) > 19:
        raise ValueError(f'{name} 须为正整数')
    result = int(value)
    if not 0 < result <= 9223372036854775807:
        raise ValueError(f'{name} 超出正整数存储范围')
    return result


def link(path, label, **query):
    url = path + ('?' + urlencode(query) if query else '')
    return f'<a href="{text(url)}">{text(label)}</a>'


def hidden(name, value):
    return f'<input type="hidden" name="{text(name)}" value="{text(value)}">'


def field_input(name, label, value='', input_type='text'):
    return (f'<label>{text(label)}<input type="{text(input_type)}" '
            f'name="{text(name)}" value="{text(value)}" required></label>')


def post_form(path, label, fields):
    return (f'<form method="post" action="{text(path)}">{fields}'
            f'<button type="submit">{text(label)}</button></form>')


def caption_lines(lines):
    rows = ''.join(f'<span>{text(line) if line else "&#160;"}</span>' for line in lines)
    return f'<div class="caption">{rows}</div>'


def html_document(role_title, page):
    title = text(page.title)
    return ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{title} · 榆桥科学馆</title><link rel="stylesheet" href="/style.css">'
            f'</head><body><header>{link("/", role_title)}</header>'
            f'<main><h1>{title}</h1>{page.body}</main></body></html>').encode('utf-8')
