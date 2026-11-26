from dataclasses import dataclass


@dataclass(frozen=True)
class ScreenSpec:
    name: str
    columns: int
    max_lines: int


def make_screen_spec(columns: int, max_lines: int) -> ScreenSpec:
    if type(columns) is not int or type(max_lines) is not int or columns <= 0 or max_lines <= 0:
        raise ValueError('展屏列数和最大行数须为正整数')
    return ScreenSpec(f'{columns}列×{max_lines}行', columns, max_lines)


def fits_screen(lines: tuple[str, ...], screen: ScreenSpec) -> bool:
    return 0 < len(lines) <= screen.max_lines and all(len(line) <= screen.columns for line in lines)
