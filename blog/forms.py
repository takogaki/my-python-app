from django import forms
from django.core.exceptions import ValidationError
from pathlib import Path

from .models import Post, Comment
from .validators import validate_video_url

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
            "video_type",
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

            "video_type": forms.RadioSelect,
        }

    def __init__(self, *args, **kwargs):

        self.user = kwargs.pop("user", None)

        super().__init__(*args, **kwargs)
        self.fields["title"].required = False
        self.fields["body"].required = False

    def clean_video_url(self):
        return validate_video_url(self.cleaned_data["video_url"])

    def clean(self):
        data = super().clean()
        if data.get("images"):
            if not data.get("title") and "title" not in self.errors:
                data["title"] = "画像の投稿"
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
    parent_id = forms.ModelChoiceField(
        queryset=Comment.objects.none(),
        required=False,
        widget=forms.HiddenInput,
        error_messages={"invalid_choice": "返信先のコメントを表示できません。"},
    )


    class Meta:
        model = Comment
        fields = ["body", "image", "video_url", "video_type"]
        widgets = {
            "body": forms.Textarea(attrs={
                "placeholder": "コメントを書く",
                "rows": 3,
            }),
            "video_type": forms.RadioSelect
        }

    def __init__(self, *args, **kwargs):
        post = kwargs.pop("post")
        self.user = kwargs.pop("user", None)
        super().__init__(*args, **kwargs)
        self.fields["parent_id"].queryset = Comment.objects.filter(
            post=post, is_hidden=False
        ).select_related("author")
        self.fields["body"].label = "コメント本文"
        self.fields["image"].label = "画像"
        self.fields["video_url"].label = "動画URL"
        self.fields["video_type"].label = "動画タイプ"

    def clean_video_url(self):
        return validate_video_url(self.cleaned_data["video_url"])


class ReportForm(forms.Form):
    reason = forms.ChoiceField(label="通報理由")
    details = forms.CharField(label="補足（任意）", max_length=500, required=False)

    def __init__(self, *args, choices, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["reason"].choices = choices
