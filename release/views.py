from release.archive import list_release_ids, read_release
from release.publish import publish_release
from web import Page, RawResponse, field_input, link, one, positive_int, post_form, text


def render_release_form(ctx, request):
    proof_id = one(request.query, 'proof_id', '')
    release_ids = list_release_ids(ctx.db)
    items = ''.join(f'<li>{link("/release/package", item, release_id=item)}</li>' for item in release_ids)
    body = post_form('/release/publish', '签发字幕包', field_input('proof_id', '已批准校样号', proof_id, 'number'))
    body += f'<h2>封存发行</h2><ul>{items}</ul>'
    return Page('发行归档', body, {'release_ids': release_ids})


def submit_release(ctx, request):
    package = publish_release(ctx.db, positive_int(request.form, 'proof_id'))
    download = link('/release/package', '下载字幕包', release_id=package.release_id)
    body = f'<p>发行号 {text(package.release_id)}，共 {len(package.captions)} 条字幕。</p><p>{download}</p>'
    return Page('发行已封存', body, {'release_id': package.release_id,
                                  'caption_ids': [item.caption_id for item in package.captions]}, 201)


def download_release(ctx, request):
    release_id = one(request.query, 'release_id')
    return RawResponse(read_release(ctx.db, release_id), 'application/json', f'{release_id}.json')
