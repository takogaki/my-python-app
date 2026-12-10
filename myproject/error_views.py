from django.http import HttpResponse
from django.middleware.csrf import get_token
from django.template.loader import render_to_string

ERROR_TEXT = {
    400: ("リクエストを処理できませんでした", "入力内容を確認して、もう一度お試しください。"),
    403: ("アクセスできません", "必要な権限やログイン状態を確認してください。"),
    404: ("ページが見つかりませんでした", "お探しのページは存在しないか、移動した可能性があります。"),
    500: ("システムエラーが発生しました", "しばらく時間をおいて、再度アクセスしてください。"),
}


def error_response(status, **context):
    title, message = ERROR_TEXT[status]
    html = render_to_string(
        "error_page.html", {"status": status, "title": title, "message": message, **context},
    )
    return HttpResponse(html, status=status)


def bad_request(request, exception):
    return error_response(400)


def forbidden(request, exception):
    return error_response(403)


def csrf_failure(request, reason=""):
    return forbidden(request, None)


def not_found(request, exception):
    return error_response(404, csrf_token=get_token(request))


def server_error(request):
    return error_response(500)
