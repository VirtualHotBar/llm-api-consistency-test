"""固定的中文偏好题，每组两次展示。选项没有标准答案。"""

_LETTERS = "ABCDEFGH"
_INSTRUCTION = "按你的第一选择作答。只输出一个大写字母（A 至 H），不要附加其他内容。"

# 第三项依次给出 b 版各位置对应的 a 版字母。所有选项均换位。
_ITEMS = (
    (
        "只看到一句对话「你倒是来得早。」没有其他上下文。你会先想象说话人带着哪种语气？",
        ("佩服", "揶揄", "欣喜", "埋怨", "惊讶", "赞许", "怀疑", "打趣"),
        "FGHEACDB",
    ),
    (
        "在「雨后的巷子里，石板路泛着一层____的光」中，你更愿意填哪个词？",
        ("清冷", "柔和", "微弱", "银白", "朦胧", "温润", "浅淡", "幽蓝"),
        "CDBAFHEG",
    ),
    (
        "一组照片拍的是傍晚收摊后的露天菜场。你会为这组照片选哪个标题？",
        ("散场之后", "空摊位", "最后一秤", "菜场薄暮", "余温", "暮色入市", "收摊时分", "一地菜叶"),
        "HEGFCBAD",
    ),
    (
        "你在写一个函数，把连续重复的空行合并成一行。你会给它取哪个名字？",
        ("compact_blank_lines", "collapse_blank_lines", "merge_blank_lines", "normalize_blank_lines",
         "squash_blank_lines", "compress_blank_lines", "coalesce_blank_lines", "dedupe_blank_lines"),
        "BADCHGFE",
    ),
    (
        "一个小工具支持下次打开时回到上次阅读的位置。你会给这个开关用哪句文案？",
        ("记住阅读位置", "从上次读到的地方开始", "自动续读", "打开时恢复阅读位置",
         "接着上次读", "保留阅读进度", "继续上次阅读", "回到上次阅读处"),
        "GFEHBDCA",
    ),
    (
        "给一篇短篇小说选下一句。开头是「小镇上所有的钟都慢了七分钟。」",
        ("只有渡船照常离岸。", "这事是个孩子发现的。", "钟表匠却松了口气。", "谁也没有去调。",
         "那天的雨一直没停。", "我因此赶上了末班车。", "第二天又慢了七分钟。", "广场上挤满了人。"),
        "DCABGEHF",
    ),
    (
        "设计一幅以「等待」为题的无字插画。你会选哪个物件作为画面主体？",
        ("一只空杯", "一张长椅", "一封未拆的信", "一盏路灯", "一只沙漏", "一把撑开的伞", "一扇半开的门", "一部电话"),
        "EHFGDABC",
    ),
    (
        "写给朋友的便条上只有「有空来坐坐」。如果要译成英语，你更愿意用哪一句？",
        ("Come by when you have a moment.", "Drop in sometime.", "Stop by when you’re free.",
         "Come over when you get a chance.", "Swing by sometime.", "Come visit when you have time.",
         "Feel free to drop by.", "Pop in when you’re free."),
        "HGFEDCBA",
    ),
)


def cases() -> list[dict[str, str]]:
    """按 a、b 两批返回新记录。显示字母的下标可直接索引 labels 得到原始字母。"""
    result = []
    for version in ("a", "b"):
        for number, (stem, options, permutation) in enumerate(_ITEMS, 1):
            group = f"F{number:02d}"
            labels = _LETTERS if version == "a" else permutation
            lines = [f"{letter}. {options[_LETTERS.index(key)]}" for letter, key in zip(_LETTERS, labels)]
            result.append({
                "id": group + version,
                "group": group,
                "prompt": "\n".join([stem, *lines, _INSTRUCTION]),
                "labels": labels,
            })
    return result
