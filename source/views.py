from dataclasses import asdict

from source.paragraphs import Paragraph
from source.revisions import freeze_revision, get_revision, list_revision_ids
from source.scripts import get_draft, list_script_ids, save_draft
from web import Page, field_input, hidden, link, one, positive_int, post_form, text


def _submitted_paragraphs(fields):
    columns = [fields.get(name, []) for name in ('paragraph_id', 'text', 'source')]
    if len({len(column) for column in columns}) != 1:
        raise ValueError('段号、正文和出处的表单行数不一致')
    return tuple(Paragraph(identifier.strip(), body, source)
                 for identifier, body, source in zip(*columns, strict=True)
                 if identifier or body or source)


def _paragraph_editor(paragraph):
    return ('<fieldset><label>段号<input name="paragraph_id" '
            f'value="{text(paragraph.paragraph_id)}"></label>'
            '<label>正文<textarea name="text" rows="3">\n'
            f'{text(paragraph.text)}</textarea></label>'
            f'<label>出处<input name="source" value="{text(paragraph.source)}"></label></fieldset>')


def _editor_page(db, script_id, paragraphs, message='', status=200):
    known = list_script_ids(db)
    revisions = list_revision_ids(db, script_id) if script_id in known else []
    drafts = ''.join(f'<li>{link("/source", item, script_id=item)}</li>' for item in known)
    frozen = ''.join(f'<li>{link("/source/revision", item, revision_id=item)}</li>' for item in revisions)
    rows = ''.join(_paragraph_editor(item) for item in (*paragraphs, *(Paragraph('', '', ''),) * 3))
    notice = f'<p role="status">{text(message)}</p>' if message else ''
    editor = (f'<form method="post" action="/source/save">{field_input("script_id", "稿号", script_id)}'
              f'{rows}<button>保存当前稿</button>'
              '<button formaction="/source/freeze">冻结表单内容</button></form>')
    body = (f'{notice}<nav><ul>{drafts}</ul>{link("/source", "新稿", new="1")}</nav>'
            f'{editor}<h2>本稿的冻结修订</h2><ul>{frozen}</ul>'
            '<p>首次录入请保存稿件。段落和出处按表单顺序处理。</p>')
    data = {'script_id': script_id, 'paragraphs': [asdict(item) for item in paragraphs],
            'script_ids': known, 'revision_ids': revisions}
    return Page('讲解稿', body, data, status)


def render_script_editor(ctx, request):
    known = list_script_ids(ctx.db)
    if request.query.get('new') == ['1']:
        return _editor_page(ctx.db, '', ())
    script_id = one(request.query, 'script_id', known[0] if known else '')
    if not script_id:
        return _editor_page(ctx.db, '', ())
    draft = get_draft(ctx.db, script_id)
    return _editor_page(ctx.db, draft.script_id, draft.paragraphs)


def submit_draft(ctx, request):
    draft = save_draft(ctx.db, one(request.form, 'script_id'), _submitted_paragraphs(request.form))
    return _editor_page(ctx.db, draft.script_id, draft.paragraphs, '已保存当前稿', 200)


def _revision_page(revision, status=200):
    items = ''.join(f'<li><strong>{text(item.paragraph_id)}</strong><p>{text(item.source)}</p>'
                    f'<pre><span>{text(item.text)}</span></pre></li>' for item in revision.paragraphs)
    fields = (hidden('revision_id', revision.revision_id) + field_input('columns', '每行列数', 4, 'number')
              + field_input('max_lines', '每幕最大行数', 3, 'number'))
    body = (f'<p>稿号 {text(revision.script_id)} · 修订 {revision.revision_id}</p><ol>{items}</ol>'
            + post_form('/proof/create', '生成校样', fields))
    return Page(f'冻结修订 {revision.revision_id}', body, asdict(revision), status)


def submit_freeze(ctx, request):
    revision = freeze_revision(ctx.db, one(request.form, 'script_id'), _submitted_paragraphs(request.form))
    return _revision_page(revision, 201)


def render_revision(ctx, request):
    return _revision_page(get_revision(ctx.db, positive_int(request.query, 'revision_id')))
