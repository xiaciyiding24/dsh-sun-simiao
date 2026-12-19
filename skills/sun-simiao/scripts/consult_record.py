#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""孙思邈接诊档案 CLI（零第三方依赖）。

用法：
  python scripts/consult_record.py new   --who 母亲 --sex F --birth 1958 --note "高血压服药"
  python scripts/consult_record.py list
  python scripts/consult_record.py log    --who 母亲 --symptoms "胃脘隐痛3月" --pattern "脾胃虚寒（参考）" --plan "香砂六君子思路" --review 5d
  python scripts/consult_record.py review --who 母亲 [--last 3]
  python scripts/consult_record.py show   --who 母亲
  python scripts/consult_record.py export --who 母亲 --out outputs/母亲_就诊摘要.md
  python scripts/consult_record.py outcome --who 母亲 --outcome "3天后胃痛NRS由7降至4，纳增"
  python scripts/consult_record.py remind
"""
import argparse
import json
import re
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_DIR = ROOT / "workspace" / "records"

SEXES = {"F", "M", "其他", "O"}


def _safe_name(who: str) -> str:
    name = who.strip()
    if not name:
        raise ValueError("姓名/称呼不能为空")
    cleaned = re.sub(r'[\\/:*?"<>|\s]+', "_", name)
    if not cleaned or cleaned in (".", ".."):
        raise ValueError("姓名含非法字符")
    return cleaned[:40]


def _path(who: str) -> Path:
    DB_DIR.mkdir(parents=True, exist_ok=True)
    return DB_DIR / (_safe_name(who) + ".json")


def _load(who: str) -> dict:
    p = _path(who)
    if not p.exists():
        raise FileNotFoundError(f"未找到档案：{who}（先用 new 建档）")
    return json.loads(p.read_text(encoding="utf-8"))


def _save(data: dict) -> None:
    p = _path(data["who"])
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _parse_review(spec: str):
    if not spec:
        return None
    m = re.fullmatch(r"(\d+)([dhwm])", spec.strip().lower())
    if not m:
        raise ValueError("--review 格式如 3d/12h/2w/1m")
    n, unit = int(m.group(1)), m.group(2)
    delta = {"d": timedelta(days=n), "h": timedelta(hours=n),
             "w": timedelta(weeks=n), "m": timedelta(days=30 * n)}[unit]
    return (datetime.now() + delta).strftime("%Y-%m-%d %H:%M")


def cmd_new(a):
    p = _path(a.who)
    if p.exists():
        print(f"档案已存在：{a.who}（如需追加信息用 log）")
        return 0
    data = {"who": _safe_name(a.who), "sex": a.sex or "未填", "birth": a.birth or "未填",
            "note": a.note or "", "created": _now(), "visits": []}
    _save(data)
    print(f"已建档：{data['who']}")
    return 0


def cmd_log(a):
    data = _load(a.who)
    visit = {"time": _now(), "symptoms": a.symptoms, "tongue": a.tongue or "",
             "report": a.report or "", "pattern": a.pattern or "", "plan": a.plan or "",
             "safety": a.safety or "", "review_due": _parse_review(a.review) if a.review else None,
             "outcome": ""}
    data["visits"].append(visit)
    _save(data)
    tail = f"，复评时间 {visit['review_due']}" if visit["review_due"] else ""
    print(f"已记录第 {len(data['visits'])} 次接诊：{data['who']}{tail}")
    return 0


def cmd_show(a):
    data = _load(a.who)
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


def cmd_review(a):
    data = _load(a.who)
    visits = data["visits"][-a.last:]
    if not visits:
        print(f"{data['who']} 暂无接诊记录")
        return 0
    print(f"◆ {data['who']} 最近 {len(visits)} 次接诊（ sex={data['sex']} birth={data['birth']}）")
    for i, v in enumerate(reversed(visits), 1):
        print(f"  [{i}] {v['time']} 症状：{v['symptoms']}")
        if v.get("tongue"):
            print(f"      舌象：{v['tongue']}")
        if v.get("report"):
            print(f"      报告：{v['report']}")
        if v.get("pattern"):
            print(f"      辨证参考：{v['pattern']}")
        if v.get("plan"):
            print(f"      建议：{v['plan']}")
        if v.get("review_due"):
            overdue = v["review_due"] <= datetime.now().strftime("%Y-%m-%d %H:%M")
            print(f"      复评：{v['review_due']}" + ("（已到期，请回访症状变化）" if overdue else ""))
    return 0


def cmd_list(a):
    DB_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(DB_DIR.glob("*.json"))
    if not files:
        print("（暂无档案）")
        return 0
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        print(f"  {d['who']}  sex={d['sex']}  接诊 {len(d['visits'])} 次  最近 "
              f"{d['visits'][-1]['time'] if d['visits'] else '—'}")
    return 0


def cmd_remind(a):
    DB_DIR.mkdir(parents=True, exist_ok=True)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    hits = []
    for f in DB_DIR.glob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        for v in d["visits"]:
            if v.get("review_due") and not v.get("outcome") and v["review_due"] <= now:
                hits.append((d["who"], v["review_due"], v["symptoms"]))
    if not hits:
        print("（无到期待复评记录）")
        return 0
    print("⏰ 到期待复评：")
    for who, due, sym in hits:
        print(f"  {who}  应于 {due} 复评 —— {sym}")
    return 0


def cmd_export(a):
    data = _load(a.who)
    visits = data["visits"][-a.last:] if a.last else data["visits"]
    lines = [f"# 就诊准备摘要 · {data['who']}",
             f"- 性别：{data['sex']}　出生：{data['birth']}　备注：{data['note'] or '—'}",
             f"- 导出时间：{_now()}　（共 {len(data['visits'])} 次接诊记录，导出最近 {len(visits)} 次）", ""]
    for v in reversed(visits):
        lines.append(f"## {v['time']}")
        lines.append(f"- 症状：{v['symptoms']}")
        for k, label in (("tongue", "舌象"), ("report", "报告/检查"), ("pattern", "辨证参考"),
                         ("plan", "调理方案"), ("safety", "安全提示"), ("review_due", "复评时间"),
                         ("outcome", "复评结果")):
            if v.get(k):
                lines.append(f"- {label}：{v[k]}")
        lines.append("")
    lines.append("> 本摘要由患者自记档案生成，供线下医师参考，不构成诊断。")
    out = "\n".join(lines)
    if a.out:
        dest = Path(a.out)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(out, encoding="utf-8")
        print(f"已导出：{dest}")
    else:
        print(out)
    return 0


def cmd_set_outcome(a):
    data = _load(a.who)
    if not data["visits"]:
        print("无接诊记录")
        return 0
    target = data["visits"][-a.index]
    target["outcome"] = a.outcome
    _save(data)
    print(f"已记录复评结果：{data['who']} {target['time']} → {a.outcome}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="consult_record", description="孙思邈接诊档案")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("new"); p.add_argument("--who", required=True)
    p.add_argument("--sex", choices=sorted(SEXES)); p.add_argument("--birth"); p.add_argument("--note")
    p.set_defaults(func=cmd_new)
    p = sub.add_parser("log"); p.add_argument("--who", required=True)
    p.add_argument("--symptoms", required=True); p.add_argument("--tongue"); p.add_argument("--report")
    p.add_argument("--pattern"); p.add_argument("--plan"); p.add_argument("--safety")
    p.add_argument("--review", help="复评间隔如 3d/12h/2w")
    p.set_defaults(func=cmd_log)
    p = sub.add_parser("show"); p.add_argument("--who", required=True); p.set_defaults(func=cmd_show)
    p = sub.add_parser("review"); p.add_argument("--who", required=True)
    p.add_argument("--last", type=int, default=5); p.set_defaults(func=cmd_review)
    p = sub.add_parser("export"); p.add_argument("--who", required=True)
    p.add_argument("--last", type=int, default=0); p.add_argument("--out")
    p.set_defaults(func=cmd_export)
    p = sub.add_parser("outcome"); p.add_argument("--who", required=True)
    p.add_argument("--outcome", required=True); p.add_argument("--index", type=int, default=1)
    p.set_defaults(func=cmd_set_outcome)
    p = sub.add_parser("list"); p.set_defaults(func=cmd_list)
    p = sub.add_parser("remind"); p.set_defaults(func=cmd_remind)
    a = ap.parse_args(argv)
    try:
        return a.func(a)
    except (ValueError, FileNotFoundError) as e:
        print(f"错误：{e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
