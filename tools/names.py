"""名前 (艦船・航空機・地上部隊・地名・人物など) の対訳表を作る・取り込む。

名前はシナリオのデータ SCEN\\wp?NNN.dat に、20 バイトの欄 (19 文字 + 終端) で入っている。
全シナリオから名前を集め、種類ごとの対訳表にする。

公開方針 (PLAN.md 1.1) に合わせて、対訳表は2層にする。
  translation/names/<種類>.tsv  公開する。「キー<TAB>日本語<TAB>メモ」。キーは英語名の FNV-1a 64bit
  work/names/<種類>.tsv         編集用 (Git 管理外)。「キー<TAB>英語<TAB>日本語<TAB>メモ<TAB>件数」

使い方:
  python tools/names.py export   # 編集用の対訳表を作る (今の日本語を入れて)
  python tools/names.py import   # 編集用の対訳表の日本語とメモを、公開する対訳表に書き戻す
  python tools/names.py batch 種類 [件数]  # 訳していない名前を work/names/batches/<種類>_NNN.tsv に分ける (既定 400)
  python tools/names.py verify FILE        # 訳のファイル <種類>_NNN.out.tsv (key<TAB>日本語<TAB>メモ) を検査する
  python tools/names.py merge              # 訳のファイルを編集用の対訳表に入れ、公開する対訳表に書き戻す
  python tools/names.py rules              # 番号つきの日本の艦艇 (伊58、第5号駆潜艇など) を規則で訳す
  python tools/names.py surnames [件数]    # 人物の姓 (訳していないもの) を work/names/batches/surnames_NNN.tsv に分ける
  python tools/names.py surname-merge      # surnames_NNN.out.tsv の訳を translation/surnames.tsv に入れる
  python tools/names.py persons            # 姓の訳から leaders / pilots の訳 (姓の訳 + 頭文字) を組み立てる
  python tools/names.py surname-export     # 編集用の姓の表 work/names/surnames.tsv (英語つき) を作る
  python tools/names.py surname-import     # 編集用の姓の表を translation/surnames.tsv に書き戻し、人名を組み立て直す
  python tools/names.py aliases            # 末尾に空白のある名前の訳を、空白なしの形のキーにも入れる (訳を足したあとに実行)
  python tools/names.py pool               # 補充の人物の名前 (exe の姓の一覧 + 頭文字) の訳を generated.tsv に作る (persons でも作る)
"""
import glob
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sheet  # noqa: E402

SCEN = os.path.join(sheet.GAME, "SCEN")
PUB = os.path.join(sheet.ROOT, "translation", "names")
WORK = os.path.join(sheet.ROOT, "work", "names")

# 種類 -> (ファイルの頭文字, 説明)
# wpl には拠点の地名と地上部隊・司令部が一緒に入っているので、UNIT_RE で振り分ける
KINDS = {
    "ships":        ("wps", "艦船の名前"),
    "ship_classes": ("wpc", "艦型の名前"),
    "aircraft":     ("wpa", "航空機の型式"),
    "air_groups":   ("wpg", "航空隊の名前"),
    "ground_units": ("wpl", "地上部隊・司令部の名前"),
    "places":       ("wpl", "拠点・地名"),
    "leaders":      ("wph", "指揮官などの人物"),
    "pilots":       ("wpp", "パイロット"),
}

# 地上部隊・司令部らしい名前 (数字を含む、部隊を表す語を含む、すべて大文字の見出し)
UNIT_RE = re.compile(
    rb"\d|\b(Div|Division|Bde|Brigade|Regt|Regiment|Bn|Battalion|Co|Company|Corps|Army|Area|Fleet|"
    rb"HQ|HQs|Group|Grp|Det|Detachment|Force|Command|Cmd|Base|Unit|Squadron|Sqn|Sentai|Ku|Tank|Cav|"
    rb"Inf|Infantry|Artillery|Arty|Gun|Guns|Cannon|Engineer|Eng|Const|Construction|Naval|Marine|Marines|"
    rb"Mtn|Mountain|AA|AAA|Fld|Field|Garrison|Gar|Defense|Defence|Combat|Temp|Ind|Indep|SNLF|Rikusentai|"
    rb"Coastal|CD|Support|Fortress|Militia|Police|Bty|Battery|Rifles|Light|Heavy|Mixed|Special|Signal|Deploy|Invasion|Coy|Depot|Convoy|Reinforcements|RCAF|RAAF|RAF|USN|USMC|IJA|IJN|Type)\b"
    rb"|^[A-Z0-9 &'.-]+$")

SLOT = 20
NAME_RE = re.compile(rb"[A-Za-z0-9'\"(.][\x20-\x7e]*")
FULL_RE = re.compile(rb"[A-Z0-9][A-Za-z0-9 .,'()&/-]{19}")


def names_in(path):
    """20 バイトの欄に並んだ名前を返す。名前の並びが 3000 欄以上途切れたら終わり"""
    d = open(path, "rb").read()
    out = []
    gap = 0
    for i in range(len(d) // SLOT):
        s = d[i * SLOT:(i + 1) * SLOT]
        z = s.find(b"\0")
        if z > 0 and NAME_RE.fullmatch(s[:z]) and not s[z:].strip(b"\0"):
            out.append(s[:z])
            gap = 0
        elif z < 0 and FULL_RE.fullmatch(s) and re.search(rb"[a-z]{3}", s) and not re.search(rb"(.)\1\1", s):
            # 20 バイトちょうどで \0 のない名前 (Takeshita, Yoshiharu など)。ごみを拾わないよう条件を絞る
            out.append(s)
            gap = 0
        else:
            gap += 1
            if gap > 3000 and out:
                break
    return out


def read_pub(kind):
    d = {}
    path = os.path.join(PUB, kind + ".tsv")
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig") as f:
            for line in f:
                line = line.rstrip("\r\n")
                if not line or line.startswith("#"):
                    continue
                col = (line.split("\t") + ["", ""])[:3]
                d[col[0]] = (col[1], col[2])
    return d


def write_pub(kind, d):
    os.makedirs(PUB, exist_ok=True)
    with open(os.path.join(PUB, kind + ".tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("# %s の対訳。key\\t日本語\\tメモ。key は英語名の FNV-1a 64bit (tools/names.py)\n" % KINDS[kind][1])
        for k, (ja, memo) in sorted(d.items(), key=lambda x: x[0]):
            if ja or memo:
                f.write("%s\t%s\t%s\n" % (k, ja, memo))


def export():
    os.makedirs(WORK, exist_ok=True)
    for kind, (prefix, desc) in KINDS.items():
        counts = {}
        files = sorted(glob.glob(os.path.join(SCEN, prefix + "*.dat")))
        for path in files:
            for b in names_in(path):
                if prefix == "wpl" and (kind == "places") == bool(UNIT_RE.search(b)):
                    continue
                counts[b] = counts.get(b, 0) + 1
        pub = read_pub(kind)
        keys = set()
        with open(os.path.join(WORK, kind + ".tsv"), "w", encoding="utf-8", newline="\n") as f:
            f.write("key\tenglish\tja\tmemo\tcount\n")
            for b in sorted(counts, key=lambda x: x.lower()):
                k = sheet.key_of(b)
                keys.add(k)
                ja, memo = pub.get(k, ("", ""))
                f.write("%s\t%s\t%s\t%s\t%d\n" % (k, b.decode("latin-1"), ja, memo, counts[b]))
            for k, (ja, memo) in pub.items():
                if k not in keys:
                    f.write("%s\t\t%s\t%s\t0\n" % (k, ja, memo))
        done = sum(1 for k in keys if pub.get(k, ("", ""))[0])
        print("%-13s %-22s files=%3d names=%6d translated=%d" % (kind, desc, len(files), len(counts), done))


def do_import():
    for kind in KINDS:
        path = os.path.join(WORK, kind + ".tsv")
        if not os.path.exists(path):
            continue
        pub = read_pub(kind)
        with open(path, encoding="utf-8") as f:
            head = next(f).rstrip("\r\n").split("\t")
            ik, ij, im = head.index("key"), head.index("ja"), head.index("memo")
            for line in f:
                col = line.rstrip("\r\n").split("\t")
                col += [""] * (len(head) - len(col))
                k, ja, memo = col[ik], col[ij], col[im]
                if ja or memo:
                    pub[k] = (ja, memo)
                else:
                    pub.pop(k, None)
        write_pub(kind, pub)
        print("%-13s %d entries" % (kind, sum(1 for v in pub.values() if v[0])))


BATCHES = os.path.join(WORK, "batches")

# 番号つきの日本の艦艇を規則で訳す (艦船の名前)。(正規表現, 訳の書式)
SHIP_RULES = [
    (r"I-(\d+)", "伊{}"),               # 伊号潜水艦
    (r"RO-(\d+)", "呂{}"),              # 呂号潜水艦
    (r"Ha-(\d+)", "波{}"),              # 波号潜水艦
    (r"Ch (\d+)", "第{}号駆潜艇"),
    (r"CHa-(\d+)", "第{}号駆潜特務艇"),
    (r"W-(\d+)", "第{}号掃海艇"),
    (r"Wa (\d+)", "第{}号掃海特務艇"),
    (r"T-(\d+)", "第{}号輸送艦"),
    (r"Yu-(\d+)", "ゆ{}"),              # 陸軍の潜航輸送艇
]


_ORD = r"(\d+)(?:st|nd|rd|th)?"
# 航空隊・地上部隊の決まった形。訳の書式の {0} {1} は正規表現の組 (数字は先頭の 0 を落とす)
UNIT_RULES = {
    "air_groups": [
        (_ORD + r" Sentai", "飛行第{0}戦隊"),
        (_ORD + r" Ku ([A-Z]-\d+)", "{0}空 {1}"),
        (_ORD + r" Ku", "{0}空"),
        (_ORD + r" Shinbu-tai", "第{0}振武隊"),
        (_ORD + r" Fighter Group", "第{0}戦闘機群"),
        (_ORD + r" Bomber Group", "第{0}爆撃群"),
        (_ORD + r" Troop Carrier Group", "第{0}輸送機群"),
        (_ORD + r" Photo Group", "第{0}写真偵察群"),
        (_ORD + r" Night Fighter Group", "第{0}夜戦群"),
        (_ORD + r" BG", "第{0}爆撃群"),
        (_ORD + r" FG", "第{0}戦闘機群"),
        (_ORD + r" BS", "第{0}爆撃飛行隊"),
        (_ORD + r" FS", "第{0}戦闘飛行隊"),
    ],
    "ground_units": [
        (_ORD + r" (?:Division|Div)", "第{0}師団"),
        (_ORD + r" Ind\.? ?Mixed", "独立混成第{0}旅団"),
        (_ORD + r" Garrison(?: Unit)?", "第{0}守備隊"),
    ],
}
# 英語のまま残す形 (略記や見出し)。バッチに入れない
KEEP_RE = {
    "air_groups": re.compile(
        _ORD + r" [A-Z]{2,5}/" + _ORD + r" [A-Z]{2,5}( [A-Z]{2,4})?"   # 93rd BG/329th BS
        r"|\d?/?V[A-Z]{1,4}-\d+[A-Z]?(/\d)?"                          # VF-3, 1/VCS-13
        r"|\d+ [A-Za-z]+-?[A-Za-z]*/\d+ [A-Za-z]+"                    # 316 ShAD/336 ShAP
        r"|(Det/)?\d?/?V[A-Z]{1,4}(\([A-Z]+\))*-\d+"                  # VC(F)-10, VMF(CVS)(P)-514, Det/VP-45
        r"( Det( \d+| [A-Z])?| [A-Z][a-z]+ Det)?"                     #   VP-23 Det 1, VJ-10 Det A, VS-70 Sitka Det
        r"|" + _ORD + r" [A-Z]{2,5}( \([A-Z]\))?( Det)?"              # 12th PRS, 13rd PS (P), 18th PMS Det
        r"|" + _ORD + r" [A-Z]{2,5}/(Hq Sqn|HqS|" + _ORD + r" [A-Z]{2,5} Det)"  # 11th BG/Hq Sqn, 7th BG/9th BS Det
        r"|" + _ORD + r" ?[A-Za-z]{2,5}/" + _ORD + r" ?[A-Za-z]{2,5}( \(C\)| Cdo)?"  # 1st ACG/6th FS (C), 49thFG/7th FS
        r"|" + _ORD + r" [A-Z]{2,5}/(BS|FS|TS)( \(Comp\))?|\d+ [A-Z]+/\d+ (Gv )?[A-Z]+(-TOF)?"  # 5318th PAU/BS
        r"|" + _ORD + r" [A-Z]{2,5}/Hq sqn|" + _ORD + r" [A-Z][a-z]?S( Det)?"         # 8th PhS Det
        r"|\d?e?-?\d-V[Il]\.G[.-][IV]+( Groep)?"                     # 2e-1-VI.G-V Groep (オランダ)
        r"|" + _ORD + r" (Sqd|BS|PS|PhS|OS) PAAC"                     # 10th Sqd PAAC
        r"|\d+ [A-Z]+/\d+ [A-Za-z]+-[A-Z]+|" + _ORD + r" [A-Z]{2}/\d+ th [A-Z]{2}"  # 4 MTAP/29 BABr-TOF, 457th BG/789 th BS
        r"|.*\*\*.*|NavTeam Slot \w+|\S{1,2}|.*[!{].*"               # データのごみ (USN Landbased****** など)
        r"|\d+(st|nd|rd|th)? AAFBU"                                   # 1345th AAFBU
        r"|\d?-?V[kl]\.[AG]([.-][IV]+|[.-]\d)?|D\.V[kl]\.A"           # 1-Vl.G-I, Vk.A-1 (オランダ)
        r"|(?!I\.\d+-\d+$)[A-Z0-9 ./*-]+"),                           # 見出し (伊号潜の I.7-1 は除く)
    "ground_units": re.compile(r"[A-Z0-9 ./*-]+"),
}


def _num(s):
    return str(int(s)) if s.isdigit() else s


def apply_rules():
    """SHIP_RULES / UNIT_RULES に合う名前に訳を入れる (訳が空のものだけ)"""
    rules = {"ships": [(p, f.replace("{}", "{0}")) for p, f in SHIP_RULES]}
    rules.update(UNIT_RULES)
    for kind, rl in rules.items():
        head, rows = read_work(kind)
        ie, ij = head.index("english"), head.index("ja")
        n = 0
        for r in rows:
            if r[ij]:
                continue
            e = r[ie].strip()
            for pat, fmt in rl:
                m = re.fullmatch(pat, e)
                if m:
                    ja = fmt.format(*[_num(g) for g in m.groups()])
                    if len(ja.encode("cp932")) <= 19:
                        r[ij] = ja
                        n += 1
                    break
        write_work(kind, head, rows)
        print("%s: %d names by rules" % (kind, n))
    do_import()


def read_work(kind):
    """編集用の対訳表 -> (見出し, 行のリスト)"""
    with open(os.path.join(WORK, kind + ".tsv"), encoding="utf-8") as f:
        head = next(f).rstrip("\r\n").split("\t")
        rows = []
        for line in f:
            col = line.rstrip("\r\n").split("\t")
            rows.append(col + [""] * (len(head) - len(col)))
    return head, rows


def write_work(kind, head, rows):
    with open(os.path.join(WORK, kind + ".tsv"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\t".join(head) + "\n")
        for r in rows:
            f.write("\t".join(r) + "\n")


def make_batches(kind, size):
    """訳していない名前を work/names/batches/<種類>_NNN.tsv (key, english, count) に分ける"""
    head, rows = read_work(kind)
    ik, ie, ij, ic = head.index("key"), head.index("english"), head.index("ja"), head.index("count")
    todo = [r for r in rows if r[ie] and not r[ij]]
    os.makedirs(BATCHES, exist_ok=True)
    n = 0
    for i in range(0, len(todo), size):
        n += 1
        with open(os.path.join(BATCHES, "%s_%03d.tsv" % (kind, n)), "w", encoding="utf-8", newline="\n") as f:
            f.write("key\tenglish\tcount\n")
            for r in todo[i:i + size]:
                f.write("%s\t%s\t%s\n" % (r[ik], r[ie], r[ic]))
    print("%s: %d names -> %d batches" % (kind, len(todo), n))


def check_out(path, english):
    """訳のファイル (key<TAB>日本語<TAB>メモ) を検査し、(訳の辞書, 問題の一覧) を返す"""
    out, probs = {}, []
    with open(path, encoding="utf-8-sig") as f:
        for no, line in enumerate(f, 1):
            line = line.rstrip("\r\n")
            if not line or line.startswith("#") or line.startswith("key\t"):
                continue
            col = (line.split("\t") + ["", ""])[:3]
            k, ja, memo = col
            if k not in english:
                probs.append("%d行目: 知らないキー %s" % (no, k))
                continue
            if not ja:
                continue
            try:
                b = ja.encode("cp932")
            except UnicodeEncodeError:
                probs.append("%d行目: CP932 にない文字 %r" % (no, ja))
                continue
            if len(b) > 19:
                probs.append("%d行目: 19 バイトを超える (%d) %s" % (no, len(b), ja))
            if "~" in ja or "～" in ja or "%" in ja:
                probs.append("%d行目: ~ や %% がある %s" % (no, ja))
            out[k] = (ja, memo)
    return out, probs


def merge_batches():
    """work/names/batches/<種類>_NNN.out.tsv の訳を編集用の対訳表に入れ、公開する対訳表に書き戻す"""
    for kind in KINDS:
        files = sorted(glob.glob(os.path.join(BATCHES, kind + "_[0-9][0-9][0-9].out.tsv")))
        if not files:
            continue
        head, rows = read_work(kind)
        ik, ie, ij, im = head.index("key"), head.index("english"), head.index("ja"), head.index("memo")
        english = {r[ik]: r[ie] for r in rows}
        got = {}
        for p in files:
            out, probs = check_out(p, english)
            for msg in probs:
                print("%s: %s" % (os.path.basename(p), msg))
            got.update(out)
        n = 0
        for r in rows:
            if r[ik] in got and not r[ij]:
                r[ij], memo = got[r[ik]]
                if memo and not r[im]:
                    r[im] = memo
                n += 1
        write_work(kind, head, rows)
        print("%s: merged %d from %d files" % (kind, n, len(files)))
    do_import()


# ---------------------------------------------------------------- 人物名 (姓だけ訳す)
# 人物名は「姓, 頭文字」(例 Nagumo, C.) の形。姓ごとに訳し (translation/surnames.tsv)、
# 「姓の訳 + 空白 + 頭文字」を組み立てて leaders / pilots の表に入れる。
# 姓の表はゲームに配置しない (姓だけの訳が DLL の辞書に入ると、ほかの文の %s に効いてしまうため)。
SURNAMES = os.path.join(sheet.ROOT, "translation", "surnames.tsv")
PERSON_KINDS = ("leaders", "pilots")


def split_person(e):
    """人物名 -> (姓, 残り)。コンマがなければ最初の空白で分ける"""
    e = e.strip()
    if "," in e:
        s, rest = e.split(",", 1)
    elif " " in e:
        s, rest = e.split(" ", 1)
    else:
        s, rest = e, ""
    return s.strip(), rest.strip()


def read_surnames():
    d = {}
    if os.path.exists(SURNAMES):
        with open(SURNAMES, encoding="utf-8") as f:
            for line in f:
                line = line.rstrip("\r\n")
                if line and not line.startswith("#"):
                    col = (line.split("\t") + ["", ""])[:3]
                    d[col[0]] = (col[1], col[2])
    return d


def write_surnames(d):
    with open(SURNAMES, "w", encoding="utf-8", newline="\n") as f:
        f.write("# 人物の姓の訳。key\\t日本語\\tメモ。key は姓 (英語) の FNV-1a 64bit。ゲームには配置しない (tools/names.py persons で人名を組み立てる)\n")
        for k, (ja, memo) in sorted(d.items()):
            if ja:
                f.write("%s\t%s\t%s\n" % (k, ja, memo))


def surname_batches(size):
    """訳していない姓を work/names/batches/surnames_NNN.tsv (key, surname, count, examples) に分ける"""
    done = read_surnames()
    info = {}
    for kind in PERSON_KINDS:
        head, rows = read_work(kind)
        ie = head.index("english")
        for r in rows:
            if not r[ie]:
                continue
            s, _ = split_person(r[ie])
            if not s:
                continue
            k = sheet.key_of(s.encode("latin-1"))
            if done.get(k, ("", ""))[0]:
                continue
            c, ex = info.get(s, (0, []))
            if len(ex) < 3:
                ex = ex + ["%s(%s)" % (r[ie], "指揮官" if kind == "leaders" else "パイロット")]
            info[s] = (c + 1, ex)
    todo = sorted(info, key=lambda x: x.lower())
    os.makedirs(BATCHES, exist_ok=True)
    n = 0
    for i in range(0, len(todo), size):
        n += 1
        with open(os.path.join(BATCHES, "surnames_%03d.tsv" % n), "w", encoding="utf-8", newline="\n") as f:
            f.write("key\tsurname\tcount\texamples\n")
            for s in todo[i:i + size]:
                c, ex = info[s]
                f.write("%s\t%s\t%d\t%s\n" % (sheet.key_of(s.encode("latin-1")), s, c, " / ".join(ex)))
    print("surnames: %d -> %d batches" % (len(todo), n))


def surname_merge():
    """work/names/batches/surnames_NNN.out.tsv (key<TAB>日本語<TAB>メモ) を translation/surnames.tsv に入れる"""
    d = read_surnames()
    n = 0
    for p in sorted(glob.glob(os.path.join(BATCHES, "surnames_[0-9][0-9][0-9].out.tsv"))):
        src = p.replace(".out.tsv", ".tsv")
        keys = set()
        with open(src, encoding="utf-8") as f:
            next(f)
            for line in f:
                keys.add(line.split("\t")[0])
        with open(p, encoding="utf-8-sig") as f:
            for no, line in enumerate(f, 1):
                col = (line.rstrip("\r\n").split("\t") + ["", ""])[:3]
                k, ja, memo = col
                if not k.startswith("h:") or not ja:
                    continue
                if k not in keys:
                    print("%s %d行目: 知らないキー" % (os.path.basename(p), no))
                    continue
                try:
                    b = ja.encode("cp932")
                except UnicodeEncodeError:
                    print("%s %d行目: CP932 にない文字 %r" % (os.path.basename(p), no, ja))
                    continue
                if len(b) > 19 or "~" in ja or "～" in ja or "%" in ja or re.search(r"[A-Za-z]", memo):
                    print("%s %d行目: 長すぎる、~ % がある、またはメモに英字 %s %s" % (os.path.basename(p), no, ja, memo))
                    continue
                d[k] = (ja, memo)
                n += 1
    write_surnames(d)
    print("surnames: merged %d, total %d" % (n, sum(1 for v in d.values() if v[0])))


SURNAME_SHEET = os.path.join(WORK, "surnames.tsv")


def surname_export():
    """編集用の姓の表 work/names/surnames.tsv (key, surname, ja, memo, count, examples) を作る"""
    done = read_surnames()
    info = {}
    for kind in PERSON_KINDS:
        head, rows = read_work(kind)
        ie = head.index("english")
        for r in rows:
            if not r[ie]:
                continue
            s, _ = split_person(r[ie])
            if not s:
                continue
            c, ex = info.get(s, (0, []))
            if len(ex) < 3:
                ex = ex + [r[ie]]
            info[s] = (c + 1, ex)
    # 補充の人物の姓 (exe の一覧)。データにない姓は件数 0、例は「(補充)」
    for b in pool_surnames():
        s = b.decode("latin-1")
        if s not in info:
            info[s] = (0, ["(補充)"])
    os.makedirs(WORK, exist_ok=True)
    with open(SURNAME_SHEET, "w", encoding="utf-8", newline="\n") as f:
        f.write("key\tsurname\tja\tmemo\tcount\texamples\n")
        for s in sorted(info, key=lambda x: x.lower()):
            k = sheet.key_of(s.encode("latin-1"))
            ja, memo = done.get(k, ("", ""))
            c, ex = info[s]
            f.write("%s\t%s\t%s\t%s\t%d\t%s\n" % (k, s, ja, memo, c, " / ".join(ex)))
    print("wrote %s: %d surnames" % (SURNAME_SHEET, len(info)))


def surname_import():
    """work/names/surnames.tsv の ja と memo を translation/surnames.tsv に書き戻し、人名を組み立て直す"""
    d = {}
    with open(SURNAME_SHEET, encoding="utf-8-sig") as f:
        head = next(f).rstrip("\r\n").split("\t")
        ik, ij, im = head.index("key"), head.index("ja"), head.index("memo")
        for no, line in enumerate(f, 2):
            col = line.rstrip("\r\n").split("\t")
            col += [""] * (len(head) - len(col))
            ja, memo = col[ij].strip(), col[im].strip()
            if not ja:
                continue
            try:
                ok = len(ja.encode("cp932")) <= 19
            except UnicodeEncodeError:
                ok = False
            if not ok or re.search(r"[~～%]", ja):
                print("%d行目: CP932 にない文字、19 バイト超、または ~ % がある: %s" % (no, ja))
                continue
            d[col[ik]] = (ja, memo)
    write_surnames(d)
    print("surnames: %d" % len(d))
    compose_persons()


def compose_persons():
    """姓の訳から leaders / pilots の訳を組み立てる (手で入れた訳は上書きしない。前回の組み立ては作り直す)"""
    sur = read_surnames()
    for kind in PERSON_KINDS:
        head, rows = read_work(kind)
        ie, ij, im = head.index("english"), head.index("ja"), head.index("memo")
        n = 0
        for r in rows:
            if not r[ie] or (r[ij] and r[im] != "姓から"):
                continue
            s, rest = split_person(r[ie])
            ja = sur.get(sheet.key_of(s.encode("latin-1")), ("", ""))[0]
            if not ja:
                continue
            full = ja + (" " + rest if rest else "")
            # 名が綴りで書かれている (Abe, Heisuke など) なら、ローマ字と混ぜずに姓だけにする
            if re.search(r"[a-z]{2,}", rest) or len(full.encode("cp932")) > 19:
                full = ja
            r[ij], r[im] = full, "姓から"
            n += 1
        write_work(kind, head, rows)
        print("%s: %d names from surnames" % (kind, n))
    do_import()
    compose_pool()


# ---------------------------------------------------------------- 補充の人物
# ゲームは途中で補充する指揮官などの名前を、exe の中の姓の一覧 (国ごと) から「姓 + 空白 + 頭文字 + .」
# (例 "Abe C.") の形で作る。シナリオのデータにはないので、姓の訳から全部の頭文字の形を作って
# translation/names/generated.tsv に入れる (DLL もサポートツールも names\*.tsv を全部読むので、そのまま引ける)。
EXE = os.path.join(sheet.GAME, "War in the Pacific Admiral Edition.exe")
GENERATED = os.path.join(PUB, "generated.tsv")


def pool_surnames():
    """exe の中の姓の一覧 (重なりを除き、出てくる順)。"Walker%2464@" のような後ろの番号は落とす"""
    d = open(EXE, "rb").read()
    a = d.find(b"Repairing\0", 0x43a000)
    b = d.find(b"External\0", a)
    if a < 0 or b < 0:
        raise SystemExit("exe の中に姓の一覧が見つからない (版の違う exe?)")
    out = []
    for s in d[a + len(b"Repairing\0"):b].split(b"\0"):
        s = re.sub(rb"%\d+@$", b"", s)
        if s and s not in out:
            out.append(s)
    return out


def compose_pool():
    """姓の訳から補充の人物の名前 (姓 + 頭文字 A〜Z) の訳を作り、generated.tsv に書く。
    leaders / pilots の表にすでにある名前は入れない (そちらの訳を使う)"""
    sur = read_surnames()
    have = set(read_pub("leaders")) | set(read_pub("pilots"))
    rows, miss = {}, []
    for s in pool_surnames():
        ja = sur.get(sheet.key_of(s), ("", ""))[0]
        if not ja:
            miss.append(s.decode("latin-1"))
            continue
        for c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            k = sheet.key_of(s + b" " + c.encode() + b".")
            if k in have:
                continue
            full = "%s %s." % (ja, c)
            rows[k] = full if len(full.encode("cp932")) <= 19 else ja
    with open(GENERATED, "w", encoding="utf-8", newline="\n") as f:
        f.write("# 補充の人物 (ゲームが途中で作る「姓 頭文字.」の名前) の対訳。key\\t日本語\\tメモ。"
                "tools/names.py pool で姓の訳から作る (手で直さない)\n")
        for k in sorted(rows):
            f.write("%s\t%s\t補充\n" % (k, rows[k]))
    print("generated: %d names (surnames without translation: %d %s)" % (len(rows), len(miss), " ".join(miss[:20])))


ALIAS_MEMO = "別名: 末尾の空白なし"


def add_trim_aliases():
    """末尾に空白のある名前 ("Aoba-1 ") の訳を、空白を落とした形 ("Aoba-1") のキーにも入れる。
    ゲームはデータの名前を空白つきのまま描くが、空白を落として引く道具 (サポートツールなど) でも引けるように。
    すでに訳のあるキーは変えない (この関数が作った別名は、元の訳に合わせて作り直す)。メモは ALIAS_MEMO"""
    for kind, (prefix, desc) in KINDS.items():
        pub = read_pub(kind)
        seen = set()
        n = 0
        for path in sorted(glob.glob(os.path.join(SCEN, prefix + "*.dat"))):
            for b in names_in(path):
                if b in seen:
                    continue
                seen.add(b)
                t = b.rstrip(b" ")
                ja = pub.get(sheet.key_of(b), ("", ""))[0]
                if t == b or not t or not ja:
                    continue
                kt = sheet.key_of(t)
                old = pub.get(kt, ("", ""))
                if old[0] and old[1] != ALIAS_MEMO or old == (ja, ALIAS_MEMO):
                    continue
                pub[kt] = (ja, ALIAS_MEMO)
                n += 1
        if n:
            write_pub(kind, pub)
        print("%-13s %d aliases" % (kind, n))


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # 日本語を含む結果の表示で止まらないように
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "export":
        export()
    elif cmd == "import":
        do_import()
    elif cmd == "batch":
        make_batches(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 400)
    elif cmd == "verify":
        kind = os.path.basename(sys.argv[2]).rsplit("_", 1)[0]
        head, rows = read_work(kind)
        english = {r[head.index("key")]: r[head.index("english")] for r in rows}
        out, probs = check_out(sys.argv[2], english)
        for msg in probs:
            print(msg)
        print("%d translations, %s" % (len(out), "OK" if not probs else "%d problems" % len(probs)))
        sys.exit(1 if probs else 0)
    elif cmd == "merge":
        merge_batches()
    elif cmd == "rules":
        apply_rules()
    elif cmd == "surnames":
        surname_batches(int(sys.argv[2]) if len(sys.argv) > 2 else 600)
    elif cmd == "surname-merge":
        surname_merge()
    elif cmd == "persons":
        compose_persons()
    elif cmd == "surname-export":
        surname_export()
    elif cmd == "surname-import":
        surname_import()
    elif cmd == "aliases":
        add_trim_aliases()
    elif cmd == "pool":
        compose_pool()
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
