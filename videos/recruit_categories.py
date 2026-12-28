"""Stable recruitment taxonomy shared by authoring and search."""
TAXONOMY = {
    "drink": ("飲み会", ("居酒屋", "バー", "宅飲み", "飲み歩き")),
    "food": ("食事・グルメ", ("ランチ", "ディナー", "食べ歩き", "焼肉", "ラーメン")),
    "cafe": ("カフェ", ("カフェ巡り", "スイーツ", "喫茶店")),
    "karaoke": ("カラオケ", ("カラオケ", "歌仲間")),
    "game": ("ゲーム", ("オンラインゲーム", "ボードゲーム", "カードゲーム")),
    "sports": ("スポーツ", ("野球", "サッカー", "ゴルフ", "筋トレ", "その他の競技")),
    "outdoor": ("アウトドア", ("BBQ", "キャンプ", "釣り", "登山")),
    "drive": ("ドライブ", ("ドライブ", "ツーリング")),
    "travel": ("旅行・お出かけ", ("国内旅行", "海外旅行", "観光", "日帰り旅行")),
    "entertainment": ("映画・音楽", ("映画", "ライブ", "フェス", "音楽鑑賞")),
    "hobby": ("趣味", ("写真", "アニメ", "漫画", "読書", "創作")),
    "social": ("交流", ("友達作り", "交流会", "オフ会")),
    "study": ("勉強・仕事", ("勉強会", "資格", "プログラミング", "作業会")),
    "online": ("オンライン交流", ("雑談", "通話", "オンライン交流会")),
    "other": ("その他", ()),
}

CATEGORY_CHOICES = [(key, label) for key, (label, _) in TAXONOMY.items()]
SUBCATEGORY_CHOICES = [
    (label, [(f"{key}-{index}", child) for index, child in enumerate(children, 1)])
    for key, (label, children) in TAXONOMY.items() if children
]
SUBCATEGORY_LABELS = dict(option for _, choices in SUBCATEGORY_CHOICES for option in choices)
