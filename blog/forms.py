from django import forms
from django.core.exceptions import ValidationError
from django.core.validators import MaxLengthValidator
from pathlib import Path

from .models import Post, Comment, PrivatePost, PrivateVideo
from .validators import is_collection_video, validate_video_url

class CommentChoiceField(forms.ModelChoiceField):
    def to_python(self, value):
        if value not in self.empty_values:
            if isinstance(value, str) and 0 < len(value) <= 19 and value.isascii() and value.isdecimal():
                value = int(value)
            if type(value) is not int or not 1 <= value <= 9223372036854775807:
                raise ValidationError(self.error_messages["invalid_choice"], code="invalid_choice")
        return super().to_python(value)


def limit_body(field):
    field.validators.append(MaxLengthValidator(
        20000, "本文は%(limit_value)s文字以内で入力してください。",
    ))
    field.widget.attrs["maxlength"] = 20000


def reject_unexpected_uploads(form, accepted):
    if form.files.keys() - accepted:
        form.add_error(None, "動画ファイルはアップロードできません。外部動画のURLを入力してください。")


# =========================
# 複数画像アップロード用
# =========================

class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class BlogImageField(forms.ImageField):
    format_error = "この画像形式は投稿できません。"
    max_image_size = 10 * 1024 * 1024
    extensions = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif"}

    def clean(self, data, initial=None):
        if data and data.size > self.max_image_size:
            raise ValidationError("画像1枚の容量は10MB以下にしてください。")
        return super().clean(data, initial)

    def to_python(self, data):
        image = super().to_python(data)
        if image:
            extension = self.extensions.get(image.image.format)
            if not extension:
                raise ValidationError(self.format_error)
            if Path(image.name).suffix.lower() != extension:
                image.name = Path(image.name).stem + extension
        return image


class MultipleImageField(BlogImageField):
    format_error = "JPEG・PNG・WEBP形式のみ投稿できます。"
    extensions = {key: value for key, value in BlogImageField.extensions.items() if key != "GIF"}

    def clean(self, data, initial=None):
        files = data or []
        if len(files) > 10:
            raise ValidationError("画像は最大10枚まで投稿できます。")
        clean_image = super().clean
        return [clean_image(file, initial) for file in files]


# =======================
# Post の投稿フォーム
# =======================
class PostForm(forms.ModelForm):

    visibility = forms.ChoiceField(
        label="公開範囲", choices=[("public", "全体公開"), ("private", "プライベート（自分のみ）")],
        initial="public", required=False,
    )

    images = MultipleImageField(
        required=False,
        label="画像（最大10枚）",
        help_text="JPEG・PNG・WEBP、1枚10MBまで。画像だけでも投稿できます。",
        widget=MultipleFileInput(
            attrs={
                "accept": "image/jpeg,image/png,image/webp",
            }
        ),
    )

    class Meta:
        model = Post
        fields = [
            "title",
            "body",
            "video_url",
            "visibility",
        ]

        widgets = {
            "title": forms.TextInput(
                attrs={
                    "placeholder": "タイトル"
                }
            ),

            "body": forms.Textarea(
                attrs={
                    "placeholder": "本文を入力してください",
                    "rows": 6,
                }
            ),

        }

    def __init__(self, *args, **kwargs):

        self.user = kwargs.pop("user", None)

        super().__init__(*args, **kwargs)
        self.fields["title"].required = False
        self.fields["title"].error_messages["max_length"] = "タイトルは%(limit_value)s文字以内で入力してください。"
        self.fields["title"].widget.attrs["data-title-counter"] = "blog-title-count"
        self.fields["body"].required = False
        limit_body(self.fields["body"])

    def clean_video_url(self):
        return validate_video_url(
            self.cleaned_data["video_url"],
            supported_only=not (self.user and self.user.is_authenticated),
        )

    def clean(self):
        data = super().clean()
        if self.data.get("video_type", "normal") not in {"", "normal"}:
            self.add_error(None, "ライブ配信として投稿することはできません。")
        reject_unexpected_uploads(self, {"images"})
        if data.get("visibility") == "private":
            if not self.user or not self.user.is_authenticated:
                self.add_error("visibility", "プライベート投稿にはログインが必要です。")
            if data.get("video_url") and not is_collection_video(data["video_url"]):
                self.add_error("video_url", "対応する動画サービスのURLを入力してください。")
            if not data.get("images") and not data.get("video_url"):
                self.add_error("visibility", "プライベート投稿には画像または動画URLを追加してください。")
        if data.get("images") or data.get("video_url"):
            if not data.get("title") and "title" not in self.errors:
                data["title"] = "動画の投稿" if data.get("video_url") else "画像の投稿"
        elif "images" not in self.errors:
            for field, label in (("title", "タイトル"), ("body", "本文")):
                if not data.get(field) and field not in self.errors:
                    self.add_error(field, f"{label}を入力してください。")
        return data

# =======================
# コメントフォーム
# =======================
class CommentForm(forms.ModelForm):
    image = BlogImageField(required=False, label="画像")
    parent_id = CommentChoiceField(
        queryset=Comment.objects.none(),
        required=False,
        widget=forms.HiddenInput,
        error_messages={"invalid_choice": "返信先のコメントを表示できません。"},
    )


    class Meta:
        model = Comment
        fields = ["body", "image", "video_url"]
        widgets = {
            "body": forms.Textarea(attrs={
                "placeholder": "コメントを書く",
                "rows": 3,
            }),
        }

    def __init__(self, *args, **kwargs):
        post = kwargs.pop("post")
        self.user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)
        self.fields["parent_id"].queryset = Comment.objects.filter(
            post=post, is_hidden=False
        ).select_related("author")
        self.fields["body"].label = "コメント本文"
        limit_body(self.fields["body"])
        self.fields["image"].label = "画像"
        self.fields["video_url"].label = "動画URL"

    def clean_video_url(self):
        return validate_video_url(
            self.cleaned_data["video_url"],
            supported_only=not (self.user and self.user.is_authenticated),
        )

    def clean(self):
        reject_unexpected_uploads(self, {"image"})
        if self.data.get("video_type", "normal") not in {"", "normal"}:
            self.add_error(None, "ライブ配信として投稿することはできません。")
        return super().clean()


class PrivatePostEditForm(forms.ModelForm):
    class Meta:
        model = PrivatePost
        fields = ["title", "body", "video_url"]
        labels = {"title": "タイトル", "body": "本文", "video_url": "動画URL"}

    def clean(self):
        reject_unexpected_uploads(self, set())
        return super().clean()

    def clean_video_url(self):
        url = validate_video_url(self.cleaned_data["video_url"])
        if url and not is_collection_video(url):
            raise ValidationError("対応する動画サービスのURLを入力してください。")
        has_video = PrivateVideo.objects.filter(post=self.instance).exists()
        if url and has_video:
            raise ValidationError("動画ファイルがある投稿には動画URLを追加できません。")
        if not url and not self.instance.images.exists() and not has_video:
            raise ValidationError("画像がない投稿には動画URLが必要です。")
        return url


class ReportForm(forms.Form):
    reason = forms.ChoiceField(label="通報理由")
    details = forms.CharField(label="補足（任意）", max_length=500, required=False)

    def __init__(self, *args, choices, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["reason"].choices = choices
