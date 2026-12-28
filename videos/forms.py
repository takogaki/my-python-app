from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from .models import Recruit
from .recruit_access import PREFECTURES
from .recruit_areas import checked_municipality
from .recruit_publication import MEETING_RELEASE_CHOICES
from .recruit_safety import clean_recruit_image, public_location_warning


class SearchableRecruitFieldsForm(forms.Form):
    subcategory = forms.ChoiceField(choices=[("", "指定なし"), *Recruit.SUBCATEGORY_CHOICES], required=False, label="小カテゴリー")
    event_format = forms.ChoiceField(choices=[("", "未設定"), *Recruit.FORMAT_CHOICES], required=False, label="開催形式")
    host_attends = forms.NullBooleanField(label="募集主の参加")
    budget_state = forms.ChoiceField(choices=Recruit.BUDGET_CHOICES, required=False, label="参加費の設定")
    budget_yen = forms.IntegerField(min_value=0, max_value=2147483647, required=False, label="1人当たりの参加費（円）")
    verified_only = forms.BooleanField(required=False, label="本人確認済み限定")
    online_join_details = forms.CharField(
        max_length=500, required=False, label="オンライン参加情報（非公開）",
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="オンライン開催の場合のみ入力できます。参加者への表示は詳細集合場所と同じ公開設定に従います。",
    )


class RecruitFieldsForm(SearchableRecruitFieldsForm):
    title = forms.CharField(max_length=100, label="募集タイトル")
    category = forms.ChoiceField(choices=Recruit.CATEGORY_CHOICES, label="カテゴリー")
    description = forms.CharField(max_length=10000, required=False, label="募集内容")
    place = forms.CharField(max_length=100, required=False, label="詳細集合場所")
    industry = forms.CharField(max_length=50, required=False, label="業界")
    prefecture = forms.ChoiceField(choices=[(name, name) for name in PREFECTURES], required=False, label="都道府県")
    municipality = forms.CharField(required=False, label="市区町村")
    meeting_release = forms.ChoiceField(choices=MEETING_RELEASE_CHOICES, required=False, label="公開方法")
    target_gender = forms.ChoiceField(choices=Recruit.GENDER_CHOICES, required=False, label="性別")
    max_people = forms.IntegerField(min_value=1, max_value=100, required=False, label="募集人数")
    latitude = forms.FloatField(min_value=-90, max_value=90, required=False, label="緯度")
    longitude = forms.FloatField(min_value=-180, max_value=180, required=False, label="経度")
    start_time = forms.DateTimeField(required=False, label="開催日時", error_messages={"invalid": "正しい日時を入力してください。"})
    end_time = forms.DateTimeField(required=False, label="終了日時", error_messages={"invalid": "正しい日時を入力してください。"})
    expires_at = forms.DateTimeField(required=False, label="応募締切日時", error_messages={"invalid": "正しい日時を入力してください。"})
    image = forms.FileField(required=False, label="写真")

    def __init__(self, *args, new_recruit=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.new_recruit = new_recruit

    def clean(self):
        data = super().clean()
        if data.get("subcategory") and "category" in data and not data["subcategory"].startswith(data["category"] + "-"):
            self.add_error("subcategory", "大カテゴリーに対応する小カテゴリーを選んでください。")
        if "budget_state" in data and "budget_yen" in data and (
            (data["budget_state"] == "fixed") != (data["budget_yen"] is not None)
        ):
            self.add_error("budget_yen", "金額指定を選んだ場合だけ参加費を入力してください。")
        if data.get("online_join_details") and data.get("event_format") != "online":
            self.add_error("online_join_details", "オンライン開催の場合のみ入力できます。")
        if not self.errors:
            if public_location_warning(data["title"], data["description"], data["industry"], data["place"]):
                raise ValidationError("公開するタイトル・本文・業界欄から住所、地図URL、座標、集合場所の名称を取り除いてください。")
            if (data["latitude"] is None) != (data["longitude"] is None):
                raise ValidationError("地図の地点は緯度と経度を両方指定してください。")
            start, end, expires = (data[name] for name in ("start_time", "end_time", "expires_at"))
            if self.new_recruit:
                now = timezone.now()
                for name in ("start_time", "expires_at"):
                    if data[name] is not None and data[name] < now:
                        self.add_error(name, "現在より後の日時を設定してください。")
            if start and end and start >= end:
                self.add_error("end_time", "終了日時は開始日時より後にしてください。")
            if expires and (start and expires > start or end and expires > end):
                self.add_error("expires_at", "応募締切日時は開催日時以前に設定してください。")
            try:
                data["municipality"] = checked_municipality(data["municipality"], data["prefecture"])
            except ValidationError as error:
                self.add_error("municipality", error)
        data["meeting_release"] = data.get("meeting_release") or "manual"
        data["target_gender"] = data.get("target_gender") or "all"
        data["max_people"] = data.get("max_people") or 2
        return data

    def clean_image(self):
        photo = self.cleaned_data["image"]
        if photo and not settings.RECRUIT_PHOTO_UPLOAD_ENABLED:
            raise ValidationError("募集写真の添付は現在停止しています。写真を外して保存してください。")
        return clean_recruit_image(photo)
