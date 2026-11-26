def wrap_caption_lines(body: str, columns: int) -> tuple[str, ...]:
    if type(columns) is not int or columns <= 0:
        raise ValueError('每行列数须为正整数')
    normalized = body.replace('\r\n', '\n').replace('\r', '\n')
    lines = []
    for logical_line in normalized.split('\n'):
        if not logical_line:
            lines.append('')
            continue
        for start in range(0, len(logical_line), columns):
            lines.append(logical_line[start:start + columns])
    return tuple(lines)
