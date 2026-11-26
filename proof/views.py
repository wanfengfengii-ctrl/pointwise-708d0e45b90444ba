from dataclasses import asdict

from proof.approval import ProofStateError, approve_proof, create_proof, get_proof
from proof.screen import make_screen_spec
from web import Page, caption_lines, hidden, link, positive_int, post_form, text


def _proof_page(proof, status=200, error=None):
    layout = proof.layout
    source_page = link('/source/revision', f'修订 {layout.revision_id}', revision_id=layout.revision_id)
    items = ''.join(f'<li><p>{text(item.paragraph_id)} · {text(item.source)}</p>'
                    f'{caption_lines(item.lines)}</li>' for item in layout.captions)
    diagnostics = ''.join(f'<li>{text(message)}</li>' for message in layout.diagnostics)
    if proof.approved:
        action = link('/release', '办理发行', proof_id=proof.proof_id)
        state = '已批准'
    else:
        action = post_form('/proof/approve', '批准这份校样', hidden('proof_id', proof.proof_id))
        state = '不能批准' if layout.diagnostics else '待批准'
    notice = f'<p role="alert">{text(error)}</p>' if error else ''
    body = (f'{notice}<p>{source_page} · {text(layout.screen.name)} · {state}</p>'
            f'<ul>{diagnostics}</ul><ol>{items}</ol>{action}')
    data = asdict(proof)
    if error:
        data['error'] = error
    return Page(f'校样 {proof.proof_id}', body, data, status)


def submit_proof(ctx, request):
    form = request.form
    screen = make_screen_spec(positive_int(form, 'columns'), positive_int(form, 'max_lines'))
    return _proof_page(create_proof(ctx.db, positive_int(form, 'revision_id'), screen), 201)


def render_proof(ctx, request):
    return _proof_page(get_proof(ctx.db, positive_int(request.query, 'proof_id')))


def submit_approval(ctx, request):
    proof_id = positive_int(request.form, 'proof_id')
    try:
        return _proof_page(approve_proof(ctx.db, proof_id))
    except ProofStateError as error:
        return _proof_page(get_proof(ctx.db, proof_id), 409, str(error))
