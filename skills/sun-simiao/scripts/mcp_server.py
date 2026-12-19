#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""孙思邈中西医结合问诊 skill 的 MCP Server（stdio，零第三方依赖）。

协议：MCP stdio = 换行分隔的 JSON-RPC 2.0（一行一个 JSON 对象）。
除协议响应外，stdout 不得输出任何内容；诊断信息一律走 stderr。

暴露工具（供 Agent 通过 MCP 调用，把知识库与档案能力结构化）：
  kb_list / kb_search / kb_read_file       知识库浏览与检索
  lookup_herb / lookup_formula             中药·方剂速查（教材口径）
  get_triage / route_symptoms              安全分诊闸门 + 症状→文件路由
  scan_red_flags                           v1.4.0 主诉文本急诊红线扫描（02 文件关键词→L3/L2/L1）
  check_interactions                       中西药相互作用核查
  check_herb_compatibility                 v1.4.0 十八反十九畏配伍禁忌核查（05 文件）
  check_pregnancy_safety                   v1.4.0 妊娠禁忌核查（05 文件 🚫/⚠️ 标记）
  scale_score                              自评量表初筛（PHQ-2/GAD-2/NRS/STOP-BANG）
  record_new / record_log / record_review / record_list / record_remind
                                            接诊档案（复用 consult_record.py）

启动：python scripts/mcp_server.py
自检：python scripts/mcp_server.py --selftest
"""
import contextlib
import io
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF = ROOT / "references"
SKILL = ROOT / "SKILL.md"
SERVER_NAME = "sun-simiao"
PROTOCOL_VERSION = "2024-11-05"
VERSION = "1.4.0"

# 只读脚本函数时禁止其污染 stdout：consult_record 的 cmd_* 用 print，捕获后转文本返回
sys.path.insert(0, str(ROOT / "scripts"))


def _log(msg):
    print(f"[mcp:{SERVER_NAME}] {msg}", file=sys.stderr, flush=True)


# ---------------------------------------------------------------- 知识数据层
def _ref_files():
    return sorted(p for p in REF.glob("*.md"))


def _read(path):
    return path.read_text(encoding="utf-8")


def kb_list():
    lines = [f"知识库文件（共 {len(_ref_files())} 篇）："]
    for p in _ref_files():
        head = _read(p).splitlines()
        title = next((ln.lstrip("# ").strip() for ln in head[:6] if ln.startswith("#")), p.stem)
        lines.append(f"  {p.name:34s} {len(head):4d} 行  {title[:40]}")
    return "\n".join(lines)


def kb_search(query, limit=12):
    query = (query or "").strip()
    if not query:
        return "检索词不能为空。"
    hits = []
    for p in _ref_files():
        for i, ln in enumerate(_read(p).splitlines(), 1):
            if query.lower() in ln.lower():
                hits.append((p.name, i, ln.strip()))
                break  # 每文件只取首个命中，避免刷屏
    if not hits:
        return f"知识库中未直接命中「{query}」。建议换用同义词或先 kb_list 浏览分类。"
    out = [f"「{query}」命中 {len(hits)} 个文件（节选，每文件首行命中）："]
    for name, ln, txt in hits[:limit]:
        out.append(f"  [{name}:{ln}] {txt[:90]}")
    return "\n".join(out)


def kb_read_file(name, keyword=None, window=6):
    p = REF / name
    if not p.is_file():
        avail = ", ".join(f.name for f in _ref_files())
        return f"文件不存在：{name}。可用：{avail}"
    lines = _read(p).splitlines()
    if keyword:
        idxs = [i for i, ln in enumerate(lines) if keyword.lower() in ln.lower()]
        if not idxs:
            return f"{name} 内未出现「{keyword}」（共 {len(lines)} 行）。"
        picked, seen = [], set()
        for c in idxs[:8]:
            for i in range(max(0, c - window), min(len(lines), c + window + 1)):
                if i not in seen:
                    seen.add(i)
                    picked.append((i, lines[i]))
        picked.sort()
        return f"{name} ·「{keyword}」上下文：\n" + "\n".join(f"{i+1:4d}| {t}" for i, t in picked)
    return f"{name}（{len(lines)} 行）：\n" + "\n".join(f"{i+1:4d}| {t}" for i, t in enumerate(lines))


def lookup_herb(name):
    name = (name or "").strip()
    if not name:
        return "请提供中药名。"
    for p in _ref_files():
        if not p.name.startswith("05"):
            continue
        for i, ln in enumerate(_read(p).splitlines(), 1):
            if ln.startswith(f"| {name} ") or ln.startswith(f"| {name}｜") or ln.startswith(f"| {name} |"):
                return f"[{p.name}:{i}] {ln.strip()}"
    # 退化为包含匹配
    f05 = next((p for p in _ref_files() if p.name.startswith("05")), None)
    for i, ln in enumerate(_read(f05).splitlines(), 1):
        if name in ln and ln.startswith("|"):
            return f"[{f05.name}:{i}]（模糊命中）{ln.strip()}"
    return f"中药速查中未收录「{name}」，请勿据此用药；建议面诊医师。"


def lookup_formula(name):
    name = (name or "").strip()
    if not name:
        return "请提供方剂名。"
    f06 = next((p for p in _ref_files() if p.name.startswith("06")), None)
    lines = _read(f06).splitlines()
    for i, ln in enumerate(lines, 1):
        if ln.startswith(f"**{name}**") or ln.startswith(f"**{name}（"):
            return f"[{f06.name}:{i}] {ln.strip()}"
    for i, ln in enumerate(lines, 1):
        if name in ln and ln.lstrip().startswith("**"):
            return f"[{f06.name}:{i}]（模糊命中）{ln.strip()}"
    return f"方剂速查中未确证收录「{name}」——按不编造原则，此处不提供组成；建议面诊执业中医师。"


def get_safety_triage():
    p = next((f for f in _ref_files() if f.name.startswith("02")), None)
    return f"（{p.name}·急诊红线，任何接诊第一步）\n" + _read(p)


ROUTE_ROWS = [
    ("发热/流感/温病", ["07", "04", "02"]),
    ("咳嗽/哮喘/感冒/鼻炎", ["08", "18", "19"]),
    ("胃痛/腹胀/腹泻/便秘/呕吐", ["09", "21"]),
    ("心慌/胸闷/胸痛/失眠/健忘", ["10", "21"]),
    ("头痛/眩晕/胁痛/中风/情绪", ["11", "20", "13"]),
    ("水肿/尿频/尿痛/腰痛/耳鸣", ["12", "21"]),
    ("出血/虚劳/消渴/多汗", ["13", "21"]),
    ("关节痛/麻木/痿软/颈肩腰腿", ["14", "19", "20"]),
    ("月经/带下/孕产/更年期/不孕", ["15", "05"]),
    ("小儿发热/食积/腹泻/咳嗽", ["16", "02"]),
    ("疮疡/皮疹/脱发/乳腺/痔/烫伤", ["17", "22"]),
    ("耳眼鼻咽喉口齿", ["18", "02"]),
    ("穴位/艾灸/刮痧/拔罐", ["19", "02"]),
    ("体检报告/化验单/CT/超声", ["21", "20"]),
    ("食疗/药膳/四季养生", ["23", "24"]),
    ("体质/九种体质", ["24", "23"]),
]


def route_symptoms(text):
    text = (text or "").strip()
    if not text:
        return "请先描述症状域（如'胃痛 反酸'）。任何接诊都必读 01 问诊协议 + 02 安全分诊。"
    matched = []
    for domain, files in ROUTE_ROWS:
        keys = [k for k in domain.split("/")]
        if any(k in text for k in keys):
            matched.append((domain, files))
    base = "必读：01-inquiry-protocol.md、02-safety-triage.md"
    if not matched:
        return f"{base}\n未匹配到专病域，请先结构化问诊（十问歌）再定位。"
    out = [f"症状「{text[:30]}」→ 建议读取："]
    for domain, files in matched:
        names = []
        for num in files:
            hit = next((f.name for f in _ref_files() if f.name.startswith(num)), num)
            names.append(hit)
        out.append(f"  · {domain}：{'、'.join(names)}")
    return "\n".join(out)


def check_interactions(text):
    text = (text or "").strip()
    if not text:
        return "请提供在用药物/中药（逗号分隔），如'华法林, 丹参'。"
    f22 = next((p for p in _ref_files() if p.name.startswith("22")), None)
    lines = _read(f22).splitlines()
    terms = [t.strip() for t in re.split(r"[,，、\s]+", text) if t.strip()]
    hits = []
    for i, ln in enumerate(lines, 1):
        if ln.startswith("|") and any(t in ln for t in terms):
            hits.append((i, ln.strip()))
    if not hits:
        return f"相互作用清单（22）中未命中 {terms}——仍不代表安全；多药并用务必告知主诊医师与药师。"
    out = [f"中西药相互作用核查（命中 {len(hits)} 条，来自 22-integrated-treatment.md）："]
    for i, t in hits[:12]:
        out.append(f"  [{i}] {t[:120]}")
    out.append("⚠️ 以上为教材/清单记载的风险提示，是否合用由执业医师决定。")
    return "\n".join(out)


# ---------------------------------------------------------------- v1.4.0 安全核查层
# 下列词条逐条摘自 references/02-safety-triage.md 一、二节；仅作关键词级初筛，
# 阴性绝不表示安全，最终须由 Agent 按原文逐条人工核对。
RED_FLAGS_L3 = {
    "胸痛": "持续>15–20分钟/压榨感/放射左肩背下颌→急性冠脉综合征，立即120",
    "压榨感": "胸痛压榨感伴大汗→立即120，勿自行驾车",
    "大汗": "伴胸痛/呼吸困难时提示ACS或休克，立即120",
    "呼吸困难": "突发严重呼吸困难/不能平卧/端坐呼吸→立即120",
    "紫绀": "口唇紫绀提示缺氧，立即120",
    "咯血": "一次或24h>100ml、或任何量伴呼吸困难→立即120",
    "晕厥": "伴心悸/胸痛/运动中突发→立即120",
    "180/120": "血压≥180/120伴头痛胸痛气促视物模糊→高血压急症，120",
    "口角歪斜": "卒中 FAST：面瘫→120并记录发病时间，禁喂食喂水",
    "肢体无力": "卒中 FAST：一侧无力/麻木→120并记录发病时间",
    "言语含糊": "卒中 FAST：言语不清→120，禁喂食喂水",
    "剧烈头痛": "突发'一生中最痛'头痛→120，排蛛网膜下腔出血",
    "视力丧失": "突发视力丧失/视野缺损→120或眼科急诊",
    "抽搐": "持续>5分钟或连续发作间期不清醒→癫痫持续状态，120",
    "意识障碍": "呼之不应/谵妄急性加重→120",
    "呕血": "呕血或咖啡渣样呕吐→120，禁自行服药",
    "黑便": "柏油样便→120，排上消化道大出血",
    "板状腹": "板状腹/反跳痛→疑似穿孔腹膜炎，禁热敷按揉止痛，120",
    "反跳痛": "腹膜刺激征→急腹症，禁止自行吃止痛药，120",
    "停止排气排便": "肠梗阻线索→120，禁进食进水",
    "放射至背": "剧烈上腹痛放射背部伴呕吐→胰腺炎，120",
    "宫外孕": "停经/不规则出血+下腹剧痛+头晕心慌→120",
    "无尿": "24h尿<200ml或完全无尿→急诊",
    "酮症酸中毒": "口渴+呕吐+深大呼吸+意识模糊→120",
    "低血糖": "血糖<3.9伴意识改变→120，勿强行喂水喂食",
    "颈强直": "高热+颈强直/瘀斑迅速增多→流脑脓毒症，120",
    "瘀斑": "皮肤出血点/瘀斑迅速增多→120",
    "喉紧": "喉头水肿/过敏性休克征象→120",
    "过敏性休克": "立即120，平卧保暖",
    "服毒": "服毒/误服大量药物→120并带药瓶容器，禁自行催吐",
    "一氧化碳": "疑似CO中毒→120，先转移通风处",
    "烧烫伤": "面积>掌面9%或面手足会阴关节/深度不明→急诊",
    "动物咬伤": "蛇/流浪猫狗咬伤→24h内疫苗+免疫球蛋白，不可线上处理",
    "骨折": "疑似骨折/脱位/脊柱外伤→固定制动后急诊，禁自行复位",
    "化学溅入": "眼化学伤→先持续清水冲15–30分钟再送医",
    "胎动明显减少": "孕妇胎动明显减少→产科急诊",
    "阴道出血": "孕妇任何阴道出血→产科急诊；非孕期大量出血亦需急诊",
    "拒奶": "婴儿<3月拒奶/精神差/呼吸急促→儿科急诊",
    "精神萎靡": "儿童高热+精神萎靡/皮疹压不褪色→儿科急诊",
}
RED_FLAGS_L2 = {
    "听力下降": "突发<72h听力下降→耳鼻喉急诊（激素时间窗）",
    "咽痛": "咽痛+流涎+说话含糊→急诊排急性会厌炎",
    "发热不退": "发热>3天不退或退后复升→面诊+血常规CRP",
    "包块": "质硬固定/增长快的体表颈部包块→超声+专科排肿瘤",
    "吞咽困难": "进行性吞咽困难/声音嘶哑>2周→喉镜胃镜",
    "无痛性出血": "接触性出血/绝经后出血/无痛血尿/痰中带血>2周→专科排肿瘤",
    "心率>150": "新发房颤/持续心率>150/心悸伴黑朦→心内科急门诊",
    "黄疸": "新发或加深的黄疸→急诊/消化科肝功+腹部超声",
    "泡沫尿": "水肿+泡沫尿/少尿/高血压加重→肾内科",
    "体重下降": "6个月内不明原因下降>5%→系统体检",
    "黑斑": "黑斑迅速增大/痣破溃不愈→皮肤科排黑色素瘤",
    "自杀": "任何自伤自杀意念→立即精神科危机干预；热线12326，危机时120",
    "偏头痛": "剧烈或复发性偏头痛模式改变→神经科排继发因素",
    "关节红肿热痛": "伴发热→排化脓性关节炎/痛风急发",
    "高热惊厥": "小儿首次高热惊厥→儿科面诊定性",
    "带状疱疹": "尤其眼周→72h抗病毒窗，眼支眼科急诊",
    "停药": "停用长期药物（激素/抗癫痫/抗凝/精神科药）后不适→原科室，勿自行调整",
}

# 十八反十九畏，逐条摘自 references/05-materia-medica.md 第二十节（教材口径）
EIGHTEEN_INCOMPAT = [
    ("甘草", ["甘遂", "大戟", "芫花", "海藻"], "甘草反甘遂、大戟、芫花、海藻"),
    ("乌头类", ["贝母", "瓜蒌", "半夏", "白蔹", "白及"], "乌头（川乌草乌附子）反贝母、瓜蒌、半夏、白蔹、白及"),
    ("藜芦", ["人参", "沙参", "丹参", "玄参", "细辛", "芍药"], "藜芦反人参、沙参、丹参、玄参、细辛、芍药"),
]
NINETEEN_ANTAGON = [
    ("硫黄", "朴硝"), ("水银", "砒霜"), ("狼毒", "密陀僧"), ("巴豆", "牵牛"),
    ("丁香", "郁金"), ("川乌", "犀角"), ("草乌", "犀角"), ("牙硝", "三棱"),
    ("官桂", "石脂"), ("人参", "五灵脂"),
]
# 别名归一：炮制/品种前缀不应掩盖配伍禁忌
_HERB_ALIASES = {
    "乌头类": ["乌头", "川乌", "草乌", "附子"],
    "贝母": ["贝母", "川贝", "浙贝"], "瓜蒌": ["瓜蒌"],
    "芍药": ["芍药", "白芍", "赤芍"], "沙参": ["沙参", "北沙参", "南沙参"],
    "大戟": ["大戟", "京大戟", "红大戟"], "半夏": ["半夏", "法半夏", "姜半夏", "清半夏"],
    "人参": ["人参", "红参", "生晒参", "西洋参"],
}


def _norm_herbs(value):
    if isinstance(value, (list, tuple)):
        raw = value
    else:
        raw = re.split(r"[,，、\s;；]+", str(value or ""))
    return [s.strip() for s in raw if s and s.strip()]


def _has_herb(herb, target):
    """按别名/炮制前缀做包含匹配：'法半夏' 命中 '半夏'，'川贝母' 命中 '贝母'。"""
    variants = _HERB_ALIASES.get(target, [target])
    return any(v in herb or herb in v for v in variants)


# 只收录明确否定词；刻意不含"不/没/非"，避免"不发热但胸痛"把真红旗抹掉（宁可多确认）
_NEGATIONS = ("没有", "无", "未曾", "未出现", "否认", "排除")


def _match_flags(text, table):
    """区分肯定/否定语境：'无胸痛' 不抬分级，但仍回显请用户确认，避免漏判。"""
    positive, negated = [], []
    for keyword, advice in table.items():
        hits = list(re.finditer(re.escape(keyword), text))
        if not hits:
            continue
        yes = False
        for m in hits:
            pre = text[max(0, m.start() - 6):m.start()]
            if any(n in pre for n in _NEGATIONS):
                negated.append(keyword)
            else:
                yes = True
        if yes:
            positive.append((keyword, advice))
        elif keyword not in negated:
            negated.append(keyword)
    return positive, negated


def scan_red_flags(text):
    """主诉自由文本 → 急诊红线分级初筛（依据 02-safety-triage.md）。"""
    text = (text or "").strip()
    if not text:
        return "请提供主诉原文。任何接诊第一步仍须先读 02-safety-triage.md 全文。"
    l3, neg3 = _match_flags(text, RED_FLAGS_L3)
    l2, neg2 = _match_flags(text, RED_FLAGS_L2)
    # 数值型红线：原文写的是阈值，主诉里则多为自然语言，需按数值补匹配
    if re.search(r"(?:血压|BP)\s*(?:1[89]\d|2\d\d)\s*/\s*(?:1[2-9]\d|2\d\d)", text):
        l3.append(("血压≥180/120", RED_FLAGS_L3["180/120"]))
    if re.search(r"心率\s*(?:1[5-9]\d|[2-9]\d\d)", text):
        l2.append(("心率>150", RED_FLAGS_L2["心率>150"]))
    if re.search(r"(?:发热|发烧)[^。；，]{0,10}(?:[3-9]|[四五六七八九十])\s*天", text) or "退后复升" in text:
        l2.append(("发热>3天", RED_FLAGS_L2["发热不退"]))
    if re.search(r"体重下降\s*(?:[5-9]|\d{2})\s*%", text):
        l2.append(("体重下降>5%", RED_FLAGS_L2["体重下降"]))
    # 特殊人群加严（02 第六节）
    if ("孕妇" in text or "怀孕" in text or "产妇" in text) and any(
            k in text for k in ("出血", "剧烈腹痛", "头痛", "视物模糊", "水肿")):
        l3.insert(0, ("孕产妇加严", "任何阴道出血/剧烈腹痛/头痛视物模糊水肿→产科急诊"))
    if any(k in text for k in ("婴儿", "新生儿", "<3月", "3个月")) and any(
            k in text for k in ("发热", "38℃", "拒奶", "呼吸急促")):
        l3.insert(0, ("小婴儿加严", "<3月发热≥38℃、拒奶、精神差→儿科急诊"))
    if any(k in text for k in ("老人", "化疗", "器官移植", "免疫抑制")) and "发热" in text and "精神差" in text:
        l3.insert(0, ("免疫低下加严", "发热≥38℃+精神差按急症处理，症状常不典型"))
    if l3:
        level, action = "L3 · 立即急诊 / 拨打120", (
            "停止辨证与线上调理，按模板 A 引导120；等待就医期间只给安全注意事项"
            "（卒中禁食水、急腹症禁热敷止痛、服毒禁自行催吐）。")
    elif l2:
        level, action = "L2 · 24–48h 内面诊", (
            "暂缓线上处方，按模板 B 给出科室与必查项目后再评估。")
    else:
        level, action = "L1 · 未命中关键词红线", (
            "可继续线上问诊；仍按模板 C 列出本案预警变化，并提醒出现新情况立即就医。")
    out = [f"【急诊红线初筛】依据 references/02-safety-triage.md", f"① 分级：{level}"]
    if l3:
        out.append(f"② 立即急诊命中 {len(l3)} 条：")
        out += [f"   · {k} → {v}" for k, v in l3[:12]]
    if l2:
        out.append(f"③ 24–48h 面诊命中 {len(l2)} 条：")
        out += [f"   · {k} → {v}" for k, v in l2[:12]]
    if not l3 and not l2:
        out.append("② 关键词未命中——不等于排除急症，须按 02 原文逐条核对。")
    negated = sorted(set(neg3 + neg2))
    if negated:
        out.append(f"④ 否定语境提及（{'、'.join(negated[:8])}）：请向用户确认是否确实存在；"
                   "若实际存在，按上述红线重新分级。")
    out += [f"⑤ 下一步：{action}",
            "⚠️ 关键词级初筛仅供接闸参考，阴性不代表安全；最终分诊由 Agent 按 02 文件原文判定。"]
    return "\n".join(out)


def check_herb_compatibility(herbs):
    """十八反十九畏核查（依据 05-materia-medica.md 第二十节，教材口径）。"""
    names = _norm_herbs(herbs)
    if not names:
        return "请提供方药名单，逗号分隔，如'甘草, 甘遂, 茯苓'。"
    hits = []
    for source, targets, rule in EIGHTEEN_INCOMPAT:
        for ai, a in enumerate(names):
            if not _has_herb(a, source):
                continue
            for bi, b in enumerate(names):
                if ai == bi:
                    continue
                for t in targets:
                    if _has_herb(b, t):
                        hits.append(("十八反", a, b, rule))
                        break
    for a, b in NINETEEN_ANTAGON:
        for xi, x in enumerate(names):
            for yi, y in enumerate(names):
                if xi == yi:
                    continue
                if (_has_herb(x, a) and _has_herb(y, b)) or (_has_herb(x, b) and _has_herb(y, a)):
                    hits.append(("十九畏", x, y, f"{a}畏{b}"))
    seen, uniq = set(), []
    for h in hits:
        key = tuple(h)
        if key not in seen:
            seen.add(key)
            uniq.append(h)
    if not uniq:
        return (f"十八反/十九畏未命中所提交 {len(names)} 味药——这不代表配伍安全："
                "剂量、炮制、煎服法、辨证契合度及西药相互作用仍须执业中医师审核。")
    out = [f"【配伍禁忌核查】命中 {len(uniq)} 组（来源：05-materia-medica.md 第二十节）："]
    for kind, a, b, rule in uniq[:12]:
        out.append(f"   ⚠️ {kind}：{a} × {b} —— {rule}")
    out.append("⚠️ 教材配伍红线，仅供识别风险；是否使用由执业中医师面诊决定，不得据此自行组方或调整。")
    return "\n".join(out)


def check_pregnancy_safety(herbs):
    """妊娠禁忌核查：从 05 药表读取 🚫禁用 / ⚠️慎用 标记，不另造数据。"""
    names = _norm_herbs(herbs)
    if not names:
        return "请提供中药名单，逗号分隔，如'麻黄, 大黄, 当归'。"
    f05 = next((p for p in _ref_files() if p.name.startswith("05")), None)
    rows = []
    for i, ln in enumerate(_read(f05).splitlines(), 1):
        if not ln.startswith("|"):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) >= 5 and cells[0] not in ("药", "注意") and not set(cells[0]) <= set("-: "):
            rows.append((cells[0], i, cells[-1]))
    out, counts = [], {"禁用": 0, "慎用": 0, "未标注": 0, "未收录": 0}
    for name in names:
        row = next((r for r in rows if r[0] == name), None)
        if row is None:
            row = next((r for r in rows if name in r[0] or r[0] in name), None)
        if row is None:
            status, detail, cite = "未收录", "药表未收录，无法据此判断妊娠安全性", "—"
        else:
            note = row[2]
            preg = ("孕妇" in note or "妊娠" in note or "孕期" in note or "乳母" in note
                    or "哺乳期" in note or "经期" in note)
            if "🚫" in note and preg:
                status = "禁用"
            elif "⚠️" in note and preg:
                status = "慎用"
            else:
                status = "未标注"
            detail, cite = note[:110], f"[{f05.name}:{row[1]}]"
        counts[status] += 1
        out.append(f"   · {name} → {status}（{cite}）{detail}")
    head = (f"【妊娠用药核查】禁用 {counts['禁用']}｜慎用 {counts['慎用']}｜"
            f"未标注 {counts['未标注']}｜未收录 {counts['未收录']}")
    return "\n".join([head, "（标记取自 05-materia-medica.md 教材/药典口径）"] + out + [
        "⚠️ 妊娠期任何用药（含中成药与食疗药膳）须妇产科与中医师共同决定；"
        "未标注≠安全，未收录不可据此用药。"])


SCALES = {
    "PHQ-2": {"max": 6, "cut": 3,
              "q": ["近2周做事提不起兴趣/没乐趣（0没 1数日 2一半以上 3几乎天天）",
                    "近2周情绪低落/沮丧/绝望（同上0-3）"],
              "note": "≥3 分 → 转做 PHQ-9；第9题(自伤)>0 立即转精神科+12326热线，本skill不继续辨证。"},
    "GAD-2": {"max": 6, "cut": 3,
              "q": ["近2周感到紧张、焦虑或急切（0-3）", "近2周不能停止或控制担忧（0-3）"],
              "note": "≥3 分 → 建议专科评估；可继续体质情志调理但需注明仅初筛。"},
    "STOP-BANG": {"max": 8, "cut": 3,
                  "q": ["打鼾响到隔房可闻","白天困倦/疲乏","目击呼吸暂停","高血压",
                        "BMI>35","年龄>50","颈围>40cm","白天嗜睡"],
                  "note": "每项记1分（是/否）。≥3 分为高危 → 建议睡眠监测，暂缓'安神'类方案。"},
    "NRS": {"max": 10, "cut": 4,
            "q": ["疼痛 0(无痛)-10(最剧) 打分"],
            "note": "≥4 影响睡眠/生活 → 需就诊评估；用药前后各测一次，降幅≥30% 视为有效。"},
}


def scale_score(name, answers):
    name = (name or "").upper().strip()
    if name not in SCALES:
        return f"暂不支持量表「{name}」。可用：{', '.join(SCALES)}。"
    sc = SCALES[name]
    if not isinstance(answers, list):
        return f"请用数组提交 {name} 各题得分，题目：\n  " + "\n  ".join(sc["q"])
    vals = []
    for a in answers[:len(sc["q"])]:
        try:
            vals.append(int(a))
        except (TypeError, ValueError):
            return "所有答案须为整数。"
    if len(answers) < len(sc["q"]):
        return f"{name} 需 {len(sc['q'])} 题答案，只收到 {len(answers)} 题：\n  " + "\n  ".join(sc["q"])
    total = sum(vals)
    pos = total >= sc["cut"]
    band = "阳性/需关注" if pos else "阴性/低关注"
    return (f"{name} 总分 {total}（界值 {sc['cut']}）→ {band}。\n"
            f"处置：{sc['note']}\n"
            f"（自评量表仅作初筛，不替代专业评估。）")


def record_new(who, sex=None, birth=None, note=None):
    return _call_consult("new", who=who, sex=sex, birth=birth, note=note)


def record_log(who, symptoms, tongue=None, report=None, pattern=None, plan=None,
               safety=None, review=None):
    return _call_consult("log", who=who, symptoms=symptoms, tongue=tongue, report=report,
                         pattern=pattern, plan=plan, safety=safety, review=review)


def record_review(who, last=5):
    return _call_consult("review", who=who, last=last)


def record_list():
    return _call_consult("list")


def record_remind():
    return _call_consult("remind")


def _call_consult(cmd, **kw):
    try:
        import consult_record as cr
    except Exception as e:  # pragma: no cover
        return f"无法加载档案模块：{e}"
    override = os.environ.get("SUNSIMIAO_RECORDS_DIR")
    if override:
        cr.DB_DIR = Path(override)
    argv = [cmd]
    for k, v in kw.items():
        if v is None:
            continue
        argv += [f"--{k}", str(v)]
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            code = cr.main(argv)
        return buf.getvalue().strip() + ("" if code == 0 else f"\n(退出码 {code})")
    except SystemExit:
        return buf.getvalue().strip()
    except Exception as e:
        return f"档案操作失败：{e}"


# ---------------------------------------------------------------- 工具表
TOOLS = [
    {"name": "kb_list", "description": "列出全部知识库文件（01-26）及每篇行数与标题。",
     "inputSchema": {"type": "object", "properties": {}, "required": []}},
    {"name": "kb_search", "description": "在知识库全文检索关键词，返回命中的文件与行。",
     "inputSchema": {"type": "object", "properties": {
         "query": {"type": "string", "description": "检索词"},
         "limit": {"type": "integer", "description": "最多返回条数，默认12"}},
         "required": ["query"]}},
    {"name": "kb_read_file", "description": "读取某知识库文件全文，或围绕关键词取上下文窗口。",
     "inputSchema": {"type": "object", "properties": {
         "name": {"type": "string", "description": "文件名，如 02-safety-triage.md"},
         "keyword": {"type": "string", "description": "可选：聚焦关键词"},
         "window": {"type": "integer", "description": "上下文行数，默认6"}},
         "required": ["name"]}},
    {"name": "lookup_herb", "description": "中药速查：性味归经/功效/剂量/禁忌（教材口径）。",
     "inputSchema": {"type": "object", "properties": {
         "name": {"type": "string", "description": "中药名"}}, "required": ["name"]}},
    {"name": "lookup_formula", "description": "方剂速查：组成/功用/主治/辨证眼目/加减/警示（教材口径）。",
     "inputSchema": {"type": "object", "properties": {
         "name": {"type": "string", "description": "方剂名"}}, "required": ["name"]}},
    {"name": "get_triage", "description": "取安全分诊与急诊红线全文（任何接诊第一步）。",
     "inputSchema": {"type": "object", "properties": {}, "required": []}},
    {"name": "scan_red_flags", "description": "v1.4.0 主诉文本急诊红线初筛：命中关键词→L3立即急诊/L2面诊/L1，附分诊动作（依据02文件）。阴性不代表安全。",
     "inputSchema": {"type": "object", "properties": {
         "text": {"type": "string", "description": "患者主诉原文"}}, "required": ["text"]}},
    {"name": "route_symptoms", "description": "按症状域推荐应读取的知识库文件（症状→references 路由）。",
     "inputSchema": {"type": "object", "properties": {
         "text": {"type": "string", "description": "症状描述"}}, "required": ["text"]}},
    {"name": "check_interactions", "description": "中西药相互作用核查（对照 22 清单）。",
     "inputSchema": {"type": "object", "properties": {
         "text": {"type": "string", "description": "在用药物/中药，逗号分隔"}}, "required": ["text"]}},
    {"name": "check_herb_compatibility", "description": "v1.4.0 十八反十九畏配伍禁忌核查（依据05文件第二十节），支持炮制/品种别名。",
     "inputSchema": {"type": "object", "properties": {
         "herbs": {"type": "string", "description": "方药名单，逗号分隔"}}, "required": ["herbs"]}},
    {"name": "check_pregnancy_safety", "description": "v1.4.0 妊娠禁忌核查：读取05药表 🚫禁用/⚠️慎用 标记；未标注≠安全。",
     "inputSchema": {"type": "object", "properties": {
         "herbs": {"type": "string", "description": "中药名单，逗号分隔"}}, "required": ["herbs"]}},
    {"name": "scale_score", "description": "自评量表初筛计分：PHQ-2/GAD-2/STOP-BANG/NRS。",
     "inputSchema": {"type": "object", "properties": {
         "name": {"type": "string", "description": "量表名"},
         "answers": {"type": "array", "items": {"type": "integer"}, "description": "各题得分数组"}},
         "required": ["name"]}},
    {"name": "record_new", "description": "建档（家庭成员/患者）。",
     "inputSchema": {"type": "object", "properties": {
         "who": {"type": "string"}, "sex": {"type": "string"},
         "birth": {"type": "string"}, "note": {"type": "string"}}, "required": ["who"]}},
    {"name": "record_log", "description": "记录一次接诊（症状/舌象/报告/辨证参考/方案/复评间隔）。",
     "inputSchema": {"type": "object", "properties": {
         "who": {"type": "string"}, "symptoms": {"type": "string"},
         "tongue": {"type": "string"}, "report": {"type": "string"},
         "pattern": {"type": "string"}, "plan": {"type": "string"},
         "safety": {"type": "string"}, "review": {"type": "string", "description": "复评间隔如 3d/2w"}},
         "required": ["who", "symptoms"]}},
    {"name": "record_review", "description": "调取某人最近 N 次接诊做复诊对比。",
     "inputSchema": {"type": "object", "properties": {
         "who": {"type": "string"}, "last": {"type": "integer"}}, "required": ["who"]}},
    {"name": "record_list", "description": "列出全部档案。",
     "inputSchema": {"type": "object", "properties": {}, "required": []}},
    {"name": "record_remind", "description": "列出到期待复评的记录。",
     "inputSchema": {"type": "object", "properties": {}, "required": []}},
]

_DISPATCH = {
    "kb_list": lambda a: kb_list(),
    "kb_search": lambda a: kb_search(a.get("query", ""), a.get("limit", 12)),
    "kb_read_file": lambda a: kb_read_file(a.get("name", ""), a.get("keyword"), a.get("window", 6)),
    "lookup_herb": lambda a: lookup_herb(a.get("name", "")),
    "lookup_formula": lambda a: lookup_formula(a.get("name", "")),
    "get_triage": lambda a: get_safety_triage(),
    "scan_red_flags": lambda a: scan_red_flags(a.get("text", "")),
    "route_symptoms": lambda a: route_symptoms(a.get("text", "")),
    "check_interactions": lambda a: check_interactions(a.get("text", "")),
    "check_herb_compatibility": lambda a: check_herb_compatibility(a.get("herbs", "")),
    "check_pregnancy_safety": lambda a: check_pregnancy_safety(a.get("herbs", "")),
    "scale_score": lambda a: scale_score(a.get("name", ""), a.get("answers")),
    "record_new": lambda a: record_new(a.get("who"), a.get("sex"), a.get("birth"), a.get("note")),
    "record_log": lambda a: record_log(a.get("who"), a.get("symptoms"), a.get("tongue"),
                                        a.get("report"), a.get("pattern"), a.get("plan"),
                                        a.get("safety"), a.get("review")),
    "record_review": lambda a: record_review(a.get("who"), a.get("last", 5)),
    "record_list": lambda a: record_list(),
    "record_remind": lambda a: record_remind(),
}


def call_tool(name, args):
    """返回 (text, is_error)。工具异常不外抛，转文本，避免打断协议循环。"""
    fn = _DISPATCH.get(name)
    if not fn:
        return f"未知工具：{name}", True
    try:
        return fn(args or {}), False
    except Exception as e:  # pragma: no cover
        _log(f"tool {name} error: {e}")
        return f"工具执行出错：{e}", True


def handle_request(req):
    """处理单个 JSON-RPC 请求，返回响应 dict；通知返回 None。"""
    method = req.get("method")
    rid = req.get("id")
    params = req.get("params") or {}

    if method == "initialize":
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": SERVER_NAME, "version": VERSION}}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        text, is_err = call_tool(params.get("name", ""), params.get("arguments"))
        return {"jsonrpc": "2.0", "id": rid, "result": {
            "content": [{"type": "text", "text": text}], "isError": is_err}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": rid, "result": {}}
    if method.startswith("notifications/"):
        return None
    if rid is not None:
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"Method not found: {method}"}}
    return None


def serve_stdio():
    """行分隔 JSON-RPC 循环。stdout 只做协议输出（运行时配置，不放导入期）。"""
    for stream in (sys.stdin, sys.stdout):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            req = json.loads(raw)
        except json.JSONDecodeError:
            _log(f"bad json: {raw[:80]}")
            resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue
        resp = handle_request(req)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            _log(f"served {req.get('method')} -> ok")


def _selftest():
    checks = [
        (kb_list(), "知识库文件"),
        (kb_search("华法林"), "丹参"),
        (lookup_formula("麻黄汤"), "麻黄汤"),
        (lookup_herb("麻黄"), "发汗解表"),
        (route_symptoms("胃痛 反酸"), "09"),
        (check_interactions("华法林"), "出血"),
        (scan_red_flags("突发胸痛伴大汗20分钟"), "L3"),
        (check_herb_compatibility("甘草, 甘遂"), "十八反"),
        (check_pregnancy_safety("大黄"), "禁用"),
        (scale_score("PHQ-2", [2, 2]), "阳性"),
        (get_safety_triage(), "120"),
    ]
    ok = True
    for out, expect in checks:
        hit = expect in (out or "")
        ok = ok and hit
        print(f"  {'OK' if hit else 'FAIL'}  expect contains {expect!r}", file=sys.stderr)
    print("SELFTEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(_selftest())
    _log(f"starting stdio server, tools={len(TOOLS)}")
    serve_stdio()
