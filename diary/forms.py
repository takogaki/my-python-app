from django import forms
from django.forms import ModelForm
from .models import Page


class PageForm(ModelForm):

    class Meta:
        model = Page
        fields = ["title", "body", "page_date", "picture", "is_public"]

        widgets = {
            "title": forms.TextInput(attrs={
                "class": "form-input"
            }),

            "body": forms.Textarea(attrs={
                "class": "form-textarea"
            }),

            "page_date": forms.DateInput(attrs={
                "type": "date",
                "class": "form-input"
            }),

            "picture": forms.ClearableFileInput(attrs={
                "class": "form-file"
            }),

            "is_public": forms.CheckboxInput(attrs={
                "class": "form-check-input"
            })
        }

class CreatePageForm(PageForm):
    submission = forms.CharField(widget=forms.HiddenInput)
    is_public = forms.TypedChoiceField(
        choices=(("1", "みんなに公開する"), ("0", "自分だけに公開する")),
        coerce=lambda value: value == "1", widget=forms.RadioSelect,
        required=False, empty_value=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].widget.attrs["placeholder"] = "今日のひとこと"
        self.fields["body"].widget.attrs.update(
            placeholder="今日はどんな一日でしたか？", rows=6,
        )
        self.fields["picture"].widget.attrs["accept"] = "image/*"

    def clean_picture(self):
        upload = self.cleaned_data["picture"]
        if not upload:
            return upload
        # Verify actual bytes before CloudinaryField.pre_save uploads the file.
        image = forms.ImageField().clean(upload)
        image.seek(0)
        return image
