"""文字起こしから個人情報を見つけて伏せる。通信は一切しない。"""
import re
from functools import lru_cache

from janome.tokenizer import Tokenizer

D = "[0-9０-９〇零一二三四五六七八九]"
SEP = r"[-‐－―ーの、,\s]{0,2}"
PREF = "(?:東京都|北海道|大阪府|京都府|[一-龥]{2,3}県)"
BANCHI = f"{D}+(?:丁目|番地|番|号)(?:{SEP}{D}+(?:番地|番|号)?)*"
HONOR = "さん|くん|君|ちゃん|氏|先生|先輩|様|さま|殿"

DATE = re.compile(rf"{D}{{4}}\s*[-/年]\s*{D}{{1,2}}\s*[-/月]\s*{D}{{1,2}}日?")
PATTERNS = [
    ("メール", re.compile(r"[\w.+-]+\s?[@＠]\s?[\w-]+(?:\.[\w-]+)+", re.A)),
    ("URL", re.compile(r"(?:https?://|www\.)[^\s、。]+")),
    ("メール", re.compile(r"[A-Za-z0-9][\w.-]*\.(?:com|net|org|jp|info)(?![A-Za-z])", re.A)),
    ("住所", re.compile(rf"{PREF}[^。、\s]{{0,25}}?{BANCHI}")),
    ("住所", re.compile(rf"[一-龥ァ-ヶー]{{1,12}}{BANCHI}")),
    ("郵便番号", re.compile(rf"〒\s?{D}{{3}}{SEP}{D}{{4}}|(?<=郵便番号は){SEP}{D}{{3}}{SEP}{D}{{4}}")),
    ("生年月日", re.compile(rf"(?:{D}{{2,4}}年|(?:昭和|平成|令和)[0-9０-９元一二三四五六七八九十]+年)"
                        r"[0-9０-９一二三四五六七八九十]+月[0-9０-９一二三四五六七八九十]+日(?=\s?生まれ)")),
    ("電話番号", re.compile(rf"(?<!{D})[0０〇零](?:{SEP}{D}){{9,10}}(?!{D})")),
    ("番号", re.compile(rf"(?<!{D}){D}(?:{SEP}{D}){{6,}}(?!{D}|円|人|名|万|千)")),
    ("氏名", re.compile(r"(?<![A-Za-z])[A-Z][a-z]+\s[A-Z][A-Za-z]+")),
    ("団体名", re.compile(r"(?:株式会社|有限会社)[一-龥ァ-ヶーA-Za-z]{2,12}|[一-龥ァ-ヶーA-Za-z]{2,12}(?:株式会社|有限会社)")),
]
ORG_TAIL = ("小学校", "中学校", "高校", "高等学校", "大学", "幼稚園", "保育園", "病院", "クリニック", "教会", "寺", "支部")

# 「さん」「様」などが付いても、特定の個人を指さない言葉
NOT_NAME = set(
    "皆 みな 皆々 お客 客 お母 母 お父 父 お兄 兄 お姉 姉 お子 子 お孫 孫 おじい おばあ お爺 お婆 奥 旦那 神 仏 "
    "お地蔵 地蔵 阿弥陀 阿弥陀如来 生徒 保護者 親御 担当 担当者 業者 参加者 学生 医者 お医者 看護師 店員 "
    "方 どちら 学校 担任 校長 教頭 顧問 部長 会長 青年部 各 他 王 殿 同 女 男 赤 小学生 中学生 高校生 主治医".split())

TOPICS = {
    "連絡先など（聞き間違いで伏せ漏れしやすい）": "電話番号|携帯番号|メールアドレス|住所|口座|暗証番号|パスワード|生年月日|マイナンバー|ID番号",
    "健康・障害": "病気|持病|喘息|ぜんそく|アレルギー|入院|通院|手術|障害|発達|うつ|鬱|精神科|診断|妊娠|服薬|薬を|がん|癌",
    "家庭の事情": "離婚|別居|母子家庭|父子家庭|シングル|生活保護|借金|虐待|家庭の事情|夫婦げんか|親権",
    "子どもの悩み": "不登校|いじめ|行き渋|引きこもり|ひきこもり|自傷|自殺|死にたい|非行|万引き",
    "信仰・思想": "信仰|信者|入信|脱会|宗教|宗派|支持政党|選挙",
    "犯罪・トラブル": "逮捕|前科|犯罪|警察|訴訟|裁判|被害届|ハラスメント|セクハラ|パワハラ|不倫",
    "お金・人事": "年収|給料|給与|借入|滞納|解雇|懲戒|人事評価",
    "口外しない話": "ここだけの話|オフレコ|内緒|秘密|口外|他言",
}
TOPICS = {k: re.compile(v) for k, v in TOPICS.items()}
# 自動では伏せず「要確認」にするもの：一文字の名字の名乗り、文中のひらがなの名前
NAME_FLAG = "名前かもしれない言葉"
MAYBE_NAME = re.compile(
    r"(?<![一-龥])([林森原関東南北西堀岡辻谷星菅島浜泉桂城])(?=です|と申し|といいます|と言います)"
    r"|(?<!お)(?<!みな)(?<!たく)(?<![一-龥ァ-ヶーA-Za-z])(?<=[ぁ-ん]{2})(?:くん|ちゃん|さん(?!か|ぽ|せい))")


@lru_cache(1)
def tokenizer():
    return Tokenizer()


@lru_cache(20000)
def tokens(text):
    out, pos = [], 0
    for t in tokenizer().tokenize(text):
        s = text.find(t.surface, pos)
        if s < 0:
            continue
        pos = s + len(t.surface)
        out.append((s, pos, t.surface, t.part_of_speech.split(",")))
    return out


def parse_words(text):
    """1行に1つ。「能城、のしろ、野城」のように区切ると同じ人として扱う。"""
    groups = []
    for line in text.splitlines():
        g = [w.strip() for w in re.split(r"[、,，]", line) if w.strip()]
        if g:
            groups.append(g)
    return groups


def find_names(text):
    """(開始, 終了, 種類, 姓) を返す。"""
    toks, found, i = tokens(text), [], 0
    while i < len(toks):
        s, e, surf, pos = toks[i]
        if pos[1] == "固有名詞" and pos[2] == "人名":
            j = i + 1
            while j < len(toks) and toks[j][3][1:3] == ["固有名詞", "人名"] and j - i < 2 and toks[j][0] == toks[j - 1][1]:
                j += 1
            e = toks[j - 1][1]
            if (e - s >= 2 or re.match(HONOR, text[e:])) and text[s:e] not in NOT_NAME:
                found.append((s, e, "氏名", surf if j > i + 1 else None))
            i = j
        elif pos[1] == "固有名詞" and pos[2] == "地域" and pos[3] != "国":
            j = i + 1
            while j < len(toks) and (toks[j][3][2] == "地域" or toks[j][2] in ("市", "区", "町", "村", "県", "府", "都")):
                j += 1
            e = toks[j - 1][1]
            tail = next((t for t in ORG_TAIL if text.startswith(t, e)), "")
            if tail:
                found.append((s, e + len(tail), "団体名", None))
            elif e - s >= 2 and not re.match(HONOR, text[e:]):
                found.append((s, e, "地名", None))
            i = j
        else:
            i += 1
    # 辞書にない名前も「○○さん」の形なら拾う（漢字・カタカナ・英字の連なり）
    for m in re.finditer(rf"([一-龥々]{{1,5}}|[ァ-ヶー]{{2,8}}|[A-Za-z]{{2,12}})(?={HONOR})", text):
        w = m.group(1)
        if w not in NOT_NAME and not any(w.endswith(x) for x in NOT_NAME if len(x) >= 2):
            found.append((m.start(), m.end(), "氏名", None))
    # ひらがなの名前：文の切れ目の直後だけ（助詞の巻き込みを防ぐ）
    for m in re.finditer(rf"(?:^|(?<=[、。\s「]))([ぁ-ん]{{2,5}})(?={HONOR})", text):
        if m.group(1) not in NOT_NAME and not m.group(1).startswith("お"):
            found.append((m.start(1), m.end(1), "氏名", None))
    for m in re.finditer(r"(?<![一-龥ァ-ヶー])([一-龥ァ-ヶー]{2,8}?)(" + "|".join(ORG_TAIL[:-2]) + ")", text):
        if m.group(1) not in ("地元", "公立", "私立", "市立", "県立", "近所", "総合", "林間", "全国"):
            found.append((m.start(), m.end(), "団体名", None))
    return found


def redact(texts, words="", manual=(), allow=()):
    """各行の伏せる範囲と、確認が必要な話題を返す。

    words: 必ず伏せる言葉  manual: 画面で追加した言葉  allow: 伏せないと決めた言葉
    """
    allow, labels, counts = set(allow), {}, {}
    groups = parse_words(words) + [[w] for w in manual if w]
    listed = {w: g[0] for g in groups for w in g}

    raw, names, surnames = [], {}, {}
    for t in texts:
        found = []
        dates = [m.span() for m in DATE.finditer(t)]
        for kind, p in PATTERNS:
            for m in p.finditer(t):
                if kind == "番号" and any(a < m.end() and m.start() < b for a, b in dates):
                    continue
                found.append((m.start(), m.end(), kind))
        for s, e, kind, sur in find_names(t):
            found.append((s, e, kind))
            if kind in ("氏名", "団体名") and e - s >= 2:
                names[t[s:e]] = kind
            if sur:
                surnames.setdefault(sur, set()).add(t[s:e])
                if len(sur) >= 2:
                    names.setdefault(sur, "氏名")
        raw.append(found)

    def label(kind, surf):
        key = surf
        if kind == "氏名" and len(surnames.get(surf, ())) == 1:
            key = next(iter(surnames[surf]))
        if (kind, key) not in labels:
            counts[kind] = counts.get(kind, 0) + 1
            labels[kind, key] = f"[{kind}{counts[kind]}]"
        return labels[kind, key]

    def everywhere(t, table):
        for w in sorted(table, key=len, reverse=True):
            for m in re.finditer(re.escape(w), t, re.I):
                yield m.start(), m.end(), w

    rows = []
    for t, found in zip(texts, raw):
        taken = []

        def add(s, e, kind, key=None):
            surf = t[s:e]
            if surf in allow and kind != "伏せ字":
                return
            if not any(a < e and s < b for a, b, *_ in taken):
                taken.append((s, e, kind, key or surf))

        for s, e, w in everywhere(t, listed):
            add(s, e, "伏せ字", listed[w])
        order = {"氏名": 2, "団体名": 1, "地名": 3}
        for s, e, kind in sorted(found, key=lambda f: (order.get(f[2], 0), f[0] - f[1])):
            add(s, e, kind)
        # 一度見つけた名前は、敬称なしの箇所も含めて全体で伏せる
        for s, e, w in everywhere(t, names):
            add(s, e, names[w])
        taken.sort()
        spans = [{"s": s, "e": e, "label": label(kind, key)} for s, e, kind, key in taken]
        flags = [k for k, p in TOPICS.items() if p.search(t)]
        if any(m.group(1) not in allow and not any(a < m.end() and m.start() < b for a, b, *_ in taken)
               for m in MAYBE_NAME.finditer(t)):
            flags.append(NAME_FLAG)
        rows.append({"text": t, "spans": spans, "flags": flags})
    return rows


def apply(row):
    out, pos = [], 0
    for sp in row["spans"]:
        out += [row["text"][pos:sp["s"]], sp["label"]]
        pos = sp["e"]
    return "".join(out) + row["text"][pos:]
