from django import forms
from .models import CustomUser, KYCSubmission
from django.contrib.auth.forms import UserCreationForm
from datetime import datetime
from .models import Profile, JobCategory, Job
from django.contrib.auth import get_user_model
import re
from django.core.exceptions import ValidationError, ObjectDoesNotExist
from django.core.files.base import ContentFile
from io import BytesIO
from django.utils import timezone
from PIL import Image, ImageOps
from uuid import uuid4

from .profile_visibility import PUBLIC_PROFILE_LABELS

User = get_user_model()

# =========================
# 🔥 共通バリデーション
# =========================
def validate_profile_image(image):

    if not image:
        return image

    allowed_types = [
        "image/png",
        "image/jpeg",
        "image/webp",
    ]

    if image.content_type not in allowed_types:
        raise ValidationError(
            "画像形式は PNG / JPG / WEBP のみ対応しています。"
        )

    # 🔥 10MB
    max_size = 10 * 1024 * 1024

    if image.size > max_size:
        raise ValidationError(
            "画像サイズは10MB以内にしてください。"
        )

    return image


def validate_kyc_image(image):
    if not image:
        raise ValidationError("画像をアップロードしてください。")

    allowed_types = [
        "image/png",
        "image/jpeg",
        "image/webp",
    ]

    if image.content_type not in allowed_types:
        raise ValidationError("対応形式は PNG / JPG / WEBP のみです。")

    max_size = 5 * 1024 * 1024  # 5MB
    if image.size > max_size:
        raise ValidationError("画像サイズは5MB以内にしてください。")

    return image


def validate_username(value):
    """
    ユーザー名に使用できる文字を制限する。

    許可:
    ・日本語
    ・英字
    ・数字
    ・アンダースコア _
    ・ハイフン -
    ・ドット .

    禁止:
    ・スペース
    ・記号
    ・絵文字
    """

    if not value:
        raise ValidationError("ユーザー名を入力してください。")

    # Unicodeの文字・数字 + _ - . のみ許可
    if not re.match(r'^[\w.-]+$', value, re.UNICODE):
        raise ValidationError(
            "ユーザー名に使用できない文字が含まれています。"
        )

    # \w にはUnicode文字・数字・アンダースコアが含まれる
    # ただし、念のため連続する記号などをチェック

    if value.startswith((".", "-", "_")):
        raise ValidationError(
            "ユーザー名の最初に「.」「-」「_」は使用できません。"
        )

    if value.endswith((".", "-", "_")):
        raise ValidationError(
            "ユーザー名の最後に「.」「-」「_」は使用できません。"
        )

# =========================
# 🔥 ユーザー登録
# =========================


class CustomUserCreationForm(UserCreationForm):

    agree = forms.BooleanField(
        required=True,
        label="利用規約に同意する"
    )

    profile_image = forms.ImageField(
        required=True,
        validators=[validate_profile_image],
        widget=forms.FileInput(attrs={
            "accept": "image/png,image/jpeg,image/webp"
        }),
        label="プロフィール画像"
    )

    username = forms.CharField(
        label="ユーザー名",
        validators=[validate_username],
    )

    email = forms.EmailField(
        required=True,
        label="メールアドレス",
        widget=forms.EmailInput(attrs={
            "placeholder": "example@gmail.com",
            "autocomplete": "email",
        }),
        error_messages={
            "required": "メールアドレスを入力してください",
            "invalid": "正しいメールアドレスを入力してください",
        }
    )

    gender = forms.ChoiceField(
        required=True,
        choices=CustomUser.GENDER_CHOICES,
        label="性別",
        error_messages={
            "required": "性別を選択してください",
        }
    )

    birth_date_input = forms.CharField(
        max_length=8,
        label="生年月日（8桁の数字）",
        required=True,
        widget=forms.TextInput(attrs={
            "placeholder": "例：19901114",
            "inputmode": "numeric",
            "pattern": "[0-9]{8}",
        })
    )

    class Meta(UserCreationForm.Meta):
        model = CustomUser
        fields = [
            "username",
            "password1",
            "password2",
            "gender",
            "email",
            "birth_date_input",
            "profile_image",
            "agree",
        ]

    # =========================
    # 🔥 利用規約
    # =========================
    def clean(self):
        cleaned_data = super().clean()

        if not cleaned_data.get("agree"):
            raise ValidationError(
                "利用規約に同意してください"
            )

        return cleaned_data

    # =========================
    # 🔥 ユーザー名
    # =========================
    def clean_username(self):
        username = self.cleaned_data["username"]

        # 本登録済みユーザーだけ重複チェック
        qs = CustomUser.objects.filter(
            username=username,
            is_active=True,
        )

        if self.instance.pk:
            qs = qs.exclude(
                pk=self.instance.pk
            )

        if qs.exists():
            raise ValidationError(
                "このユーザー名はすでに使われています"
            )

        return username

    # =========================
    # 🔥 メールアドレス
    # =========================
    def clean_email(self):
        email = self.cleaned_data.get("email")

        if not email:
            raise ValidationError(
                "メールアドレスを入力してください"
            )

        email = email.lower().strip()

        # 本登録済みユーザーだけ重複チェック
        if CustomUser.objects.filter(
            email=email,
            is_active=True,
        ).exists():
            raise ValidationError(
                "このメールアドレスは既に登録されています"
            )

        return email

    # =========================
    # 🔥 Django標準のuniqueチェックを
    #    仮登録ユーザーについて無効化
    # =========================
    def validate_unique(self):
        return

    # =========================
    # 🔥 生年月日
    # =========================
    def clean_birth_date_input(self):
        value = self.cleaned_data["birth_date_input"]

        if not value.isdigit() or len(value) != 8:
            raise ValidationError(
                "生年月日は数字8桁で入力してください（例：19901114）"
            )

        try:
            birth_date = datetime.strptime(
                value,
                "%Y%m%d"
            ).date()

        except ValueError:
            raise ValidationError(
                "存在しない日付です"
            )

        if birth_date > datetime.now().date():
            raise ValidationError(
                "未来の日付は指定できません"
            )

        return birth_date

    # =========================
    # 🔥 保存
    # =========================
    def save(self, commit=True):
        user = super().save(commit=False)

        user.birth_date = self.cleaned_data[
            "birth_date_input"
        ]

        # メール認証が完了するまでは無効
        user.is_active = False

        user.agreed_terms_at = timezone.now()

        if commit:
            user.save()

            profile, created = Profile.objects.get_or_create(
                user=user
            )

            profile.profile_image = self.cleaned_data[
                "profile_image"
            ]

            profile.save()

        return user

    def clean_birth_date_input(self):
        value = self.cleaned_data["birth_date_input"]

        if not value.isdigit() or len(value) != 8:
            raise ValidationError("生年月日は数字8桁で入力してください（例：19901114）")

        try:
            birth_date = datetime.strptime(value, "%Y%m%d").date()
        except ValueError:
            raise ValidationError("存在しない日付です")

        if birth_date > datetime.now().date():
            raise ValidationError("未来の日付は指定できません")

        return birth_date

    def save(self, commit=True):
        user = super().save(commit=False)
        user.birth_date = self.cleaned_data["birth_date_input"]
        user.is_active = False

        user.agreed_terms_at = timezone.now()

        if commit:
            user.save()

            profile, created = Profile.objects.get_or_create(
                user=user
            )

            profile.profile_image = self.cleaned_data["profile_image"]
            profile.save()

        return user
    
# =========================
# 🔥 ユーザー情報編集
# =========================
class UserForm(forms.ModelForm):

    username = forms.CharField(
        label="ユーザー名",
        validators=[validate_username],
        widget=forms.TextInput(attrs={
            "placeholder": "ユーザー名を入力",
            "class": "form-input",
        }),
    )

    class Meta:
        model = User
        fields = [
            "username",
            "home_screen",
        ]

        labels = {"home_screen": "アプリを開いたときの画面"}

    def clean_username(self):
        username = self.cleaned_data["username"].strip()

        # 自分以外に同じユーザー名が存在するか確認
        qs = User.objects.filter(username=username).exclude(
            pk=self.instance.pk
        )

        if qs.exists():
            raise ValidationError(
                "このユーザー名はすでに使われています。"
            )

        return username

# =========================
# 🔥 プロフィール編集
# =========================
class ProfileForm(forms.ModelForm):

    profile_image = forms.ImageField(
        required=False,
        widget=forms.FileInput(attrs={
            "accept": "image/png,image/jpeg,image/webp",
            "id": "imageInput"
        })
    )

    # ==========================================================
    # 職業大分類
    # ==========================================================
    job_category = forms.ModelChoiceField(
        queryset=JobCategory.objects.all(),
        required=False,
        empty_label="職業の大分類を選択",
        label="職業大分類",
        widget=forms.Select(attrs={
            "id": "jobCategory",
            "class": "job-select",
        })
    )

    # ==========================================================
    # 職業
    # ==========================================================
    job = forms.ModelChoiceField(
        queryset=Job.objects.none(),
        required=False,
        empty_label="職業を選択",
        label="職業",
        widget=forms.Select(attrs={
            "id": "jobSelect",
            "class": "job-select",
        })
    )

    class Meta:
        model = Profile
        fields = [
            "bio",
            "profile_image",
            "job",
        ]

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)

        # ------------------------------------------------------
        # 現在登録されている職業
        # ------------------------------------------------------
        from .profile_catalog import available_choices

        current_job = self.instance.job
        self.fields["job_category"].queryset = available_choices(
            JobCategory.objects.all(), [current_job.category_id] if current_job else (),
        )
        jobs = available_choices(Job.objects.all(), [current_job.pk] if current_job else ())

        # ------------------------------------------------------
        # POSTされた職業大分類
        # ------------------------------------------------------
        category_id = self.data.get("job_category")

        # ------------------------------------------------------
        # POST時
        # 選択された大分類の職業だけ表示
        # ------------------------------------------------------
        if category_id:
            try:
                self.fields["job"].queryset = jobs.filter(
                    category_id=category_id
                ).order_by("order", "id")
            except (ValueError, TypeError):
                self.fields["job"].queryset = Job.objects.none()

        # ------------------------------------------------------
        # 既存プロフィールに職業がある場合
        # ------------------------------------------------------
        elif current_job:

            self.fields["job"].queryset = jobs.filter(
                category=current_job.category
            ).order_by("order", "id")

            self.fields["job_category"].initial = current_job.category

    # ==========================================================
    # プロフィール画像チェック
    # ==========================================================
    def clean_profile_image(self):
        image = self.cleaned_data.get("profile_image")

        if not image:
            return image

        try:
            img = Image.open(image)
            img.verify()
            image.seek(0)

        except Exception:
            raise forms.ValidationError(
                "有効な画像ファイルをアップロードしてください"
            )

        if image.size > 5 * 1024 * 1024:
            raise forms.ValidationError(
                "画像サイズは5MB以下にしてください"
            )

        return image

    # ==========================================================
    # 職業チェック
    # ==========================================================
    def clean(self):

        cleaned_data = super().clean()

        job_category = cleaned_data.get("job_category")
        job = cleaned_data.get("job")

        if job and job_category:

            if job.category_id != job_category.id:
                self.add_error(
                    "job",
                    "選択した職業大分類と職業が一致していません。"
                )

        return cleaned_data

    # ==========================================================
    # 保存
    # ==========================================================
    def save(self, commit=True):

        profile = super().save(commit=False)

        if commit:
            profile.save()

        return profile


# =========================
# 🔥 初回プロフィール画像
# =========================
class ActivateProfileImageForm(forms.ModelForm):
    profile_image = forms.ImageField(
        required=False,
        widget=forms.ClearableFileInput(attrs={
            "accept": "image/png,image/jpeg,image/webp"
        })
    )

    class Meta:
        model = User
        fields = ["profile_image"]

    def clean_profile_image(self):
        image = self.cleaned_data.get("profile_image")
        return validate_profile_image(image)


# =========================
# 🔥 KYCフォーム（超重要）
# =========================
class KYCForm(forms.ModelForm):
    class Meta:
        model = KYCSubmission
        fields = ["id_image", "selfie_image"]

    def clean_id_image(self):
        image = self.cleaned_data.get("id_image")
        return validate_kyc_image(image)

    def clean_selfie_image(self):
        image = self.cleaned_data.get("selfie_image")
        return validate_kyc_image(image)

    def clean(self):
        cleaned_data = super().clean()

        user = None

        # 🔥 ここが最重要（例外を握り潰す）
        try:
            user = self.instance.user
        except ObjectDoesNotExist:
            user = None

        # 🔥 requestから取得（これが本命）
        if not user and hasattr(self, "request"):
            user = self.request.user

        if not user:
            return cleaned_data

        if user.verification_attempts >= 3:
            raise ValidationError(
                "認証の試行回数が上限に達しました。サポートにお問い合わせください。"
            )

        return cleaned_data
    

# =========================
# 🌟 SPIRIT称号選択フォーム
# =========================
class SpiritTitleForm(forms.ModelForm):

    class Meta:
        from .models import SpiritTitle

        model = SpiritTitle

        fields = [
            "slot1",
            "slot2",
            "slot3",
            "slot4",
            "slot5",
        ]

        widgets = {
            "slot1": forms.Select(attrs={
                "class": "spirit-title-select",
            }),
            "slot2": forms.Select(attrs={
                "class": "spirit-title-select",
            }),
            "slot3": forms.Select(attrs={
                "class": "spirit-title-select",
            }),
            "slot4": forms.Select(attrs={
                "class": "spirit-title-select",
            }),
            "slot5": forms.Select(attrs={
                "class": "spirit-title-select",
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        from .models import SpiritTitlePart

        for slot_number in range(1, 6):
            field_name = f"slot{slot_number}"

            parts = SpiritTitlePart.objects.filter(
                slot=slot_number,
                is_active=True,
            ).order_by("order", "id")

            choices = [("", "（空欄）")]

            choices += [
                (part.text, part.text)
                for part in parts
            ]

            self.fields[field_name] = forms.ChoiceField(choices=choices, widget=self.fields[field_name].widget)
            self.fields[field_name].label = f"第{slot_number}枠"
            self.fields[field_name].required = False

class ProfileEditorForm(forms.ModelForm):
    from .profile_catalog import DECLINE_CHOICE, DRINKING, INCOME, PREFECTURES, PURPOSES, SMOKING

    residence = forms.ChoiceField(
        label="居住地域", choices=(("", "都道府県を選択"), DECLINE_CHOICE, *((area, area) for area in PREFECTURES)),
        required=False,
    )
    drinking = forms.ChoiceField(label="飲酒", choices=(("", "未選択"), *DRINKING, DECLINE_CHOICE),
                                 required=False, widget=forms.RadioSelect)
    smoking = forms.ChoiceField(label="喫煙", choices=(("", "未選択"), *SMOKING, DECLINE_CHOICE),
                                required=False, widget=forms.RadioSelect)
    income = forms.ChoiceField(label="年収", choices=(("", "未選択"), *INCOME, DECLINE_CHOICE),
                               required=False)
    purpose = forms.ChoiceField(label="利用目的", choices=(("", "未選択"), *PURPOSES.items(), DECLINE_CHOICE),
                                 required=False)
    tags = forms.ModelMultipleChoiceField(queryset=None, required=False, label="趣味・興味")
    decline_job = forms.BooleanField(required=False, label="職業を回答しない")
    decline_industry = forms.BooleanField(required=False, label="業種を回答しない")
    decline_tags = forms.BooleanField(required=False, label="趣味・興味を回答しない")

    class Meta:
        model = Profile
        fields = (
            "profile_image", "bio", "job", "industry", "drinking", "smoking", "income", "purpose",
            *PUBLIC_PROFILE_LABELS, "allow_matching",
        )
        labels = {
            "profile_image": "プロフィール画像", "bio": "自己紹介", "job": "職業", "industry": "業種",
            **PUBLIC_PROFILE_LABELS,
            "allow_matching": "プロフィール情報をユーザー検索・募集・通話の条件照合に利用する",
        }
        widgets = {
            "profile_image": forms.FileInput(attrs={"accept": "image/png,image/jpeg,image/webp"}),
            "bio": forms.Textarea(attrs={"rows": 4, "maxlength": 2000}),
        }

    def __init__(self, *args, **kwargs):
        from itertools import groupby
        from .models import Tag
        from .profile_catalog import DECLINED, available_choices

        super().__init__(*args, **kwargs)
        self.retained_tag_levels = dict(self.instance.profile_tags.values_list("tag_id", "level")) if self.instance.pk else {}
        self.fields["tags"].queryset = available_choices(Tag.objects.all(), self.retained_tag_levels)
        self.fields["industry"].queryset = available_choices(JobCategory.objects.all(), [self.instance.industry_id])
        jobs = available_choices(
            Job.objects.select_related("category"), [self.instance.job_id],
        ).order_by("category__order", "category_id", "order", "pk")
        for key in ("job", "industry", "residence"):
            self.fields[key].widget.attrs["data-choice-chips"] = ""
        self.fields["job"].queryset = jobs
        self.fields["job"].widget.choices = [
            ("", "職業を選択"),
            *((group, [(job.pk, job.name) for job in items])
              for group, items in groupby(jobs, lambda job: job.category.name)),
        ]
        for key in ("drinking", "smoking", "income"):
            field = self.fields[key]
            legacy = getattr(self.instance, key)
            if legacy and legacy not in dict(field.choices):
                field.choices = [*field.choices, (legacy, f"保存済みの旧回答 · {legacy}")]
        existing = self.initial.get("tag_levels")
        if existing is None:
            existing = self.retained_tag_levels
        declined = self.instance.declined_fields
        self.tag_levels = existing
        if self.is_bound:
            values = self.fields["tags"].widget.value_from_datadict(self.data, self.files, self.add_prefix("tags"))
            selected = {int(value) for value in map(str, values) if value.isascii() and value.isdecimal() and len(value) <= 10}
            self.tag_levels = {
                tag_id: self.data.get(self.add_prefix(f"level_{tag_id}"), "2")
                for tag_id in self.fields["tags"].queryset.filter(pk__in=selected).values_list("pk", flat=True)
            }
        for item in ("job", "industry", "tags"):
            self.initial.setdefault(f"decline_{item}", item in declined)
        if "residence" in declined and not self.initial.get("from_draft"):
            self.initial["residence"] = DECLINED

    def clean_profile_image(self):
        image = self.cleaned_data.get("profile_image")
        if not image or not hasattr(image, "content_type"):
            return image
        if image.size > 5 * 1024 * 1024:
            raise ValidationError("画像サイズは5MB以下にしてください。")
        image_format = image.image.format
        suffix = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}.get(image_format)
        if not suffix or image.image.width * image.image.height > 25_000_000:
            raise ValidationError("PNG、JPEG、WebP形式で、2500万画素以下の画像を選択してください。")
        image.seek(0)
        try:
            with Image.open(image) as original:
                photo = ImageOps.exif_transpose(original)
                photo.thumbnail((1600, 1600))
                if image_format == "JPEG":
                    photo = photo.convert("RGB")
                elif photo.mode not in {"RGB", "RGBA"}:
                    photo = photo.convert("RGBA")
                photo.info.clear()
                output = BytesIO()
                photo.save(output, format=image_format)
        except (OSError, ValueError) as error:
            raise ValidationError("画像を読み込めませんでした。別の画像を選択してください。") from error
        return ContentFile(output.getvalue(), name=f"{uuid4()}{suffix}")

    def clean_bio(self):
        bio = self.cleaned_data["bio"].strip()
        if len(bio) > 2000:
            raise ValidationError("自己紹介は2000文字以下で入力してください。")
        return bio

    def clean(self):
        data = super().clean()
        for item in ("job", "industry", "tags"):
            if data.get(f"decline_{item}") and data.get(item):
                self.add_error(item, "選択肢を解除するか、「回答しない」のチェックを外してください。")
        if any(str(level) not in {"1", "2", "3"} for level in self.tag_levels.values()):
            self.add_error("tags", "趣味・興味のレベルを選択してください。")
        return data
