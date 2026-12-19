#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""孙思邈知识库维护 CLI（零第三方依赖）：Obsidian / Dify / ima 三平台。

用法：
  python scripts/kb_sync.py obsidian --vault "D:/我的vault" [--force]
  python scripts/kb_sync.py dify [--dataset 孙思邈中医知识库] [--dry-run]   # 需环境变量
  python scripts/kb_sync.py ima --out outputs/ima导入包
  python scripts/kb_sync.py status

Dify 凭证（只从环境变量读取，不落盘不打印）：
  DIFY_BASE_URL  如 https://api.dify.ai/v1 或自建 http://host/v1
  DIFY_API_KEY   Dataset API key（dataset- 开头）

ima 说明：ima.copilot 目前没有公开的文档上传 API（客户端知识库为手动导入），
本命令生成整理好的导入文件夹+说明，由用户在 ima 桌面端"知识库→添加内容→本地文件"导入。
"""
import argparse
import json
import os
import re
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REF_DIR = ROOT / "references"
KB_NAME = "孙思邈中医知识库"

CATEGORY = {
    "01": "问诊方法", "02": "安全分诊", "03": "中医基础", "04": "辨证体系",
    "05": "中药学", "06": "方剂学", "07": "中医内科/外感热病", "08": "中医内科/肺系",
    "09": "中医内科/脾胃系", "10": "中医内科/心系", "11": "中医内科/肝胆系",
    "12": "中医内科/肾系", "13": "中医内科/气血津液", "14": "中医内科/肢体经络",
    "15": "中医妇科", "16": "中医儿科", "17": "中医外科皮肤", "18": "中医五官科",
    "19": "针灸外治", "20": "西医诊疗", "21": "报告解读", "22": "中西医结合",
    "23": "食疗养生", "24": "中医体质", "25": "接诊案例", "26": "看诊核对工具",
}


def kb_files():
    out = []
    for p in sorted(REF_DIR.glob("*.md")):
        m = re.match(r"(\d{2})-", p.name)
        if m:
            out.append((p, m.group(1)))
    return out


def title_of(text, fallback):
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def make_frontmatter(num, name, text):
    cat = CATEGORY.get(num, "中医知识库")
    title = title_of(text, name)
    aliases = name.rsplit(".", 1)[0]
    return (
        "---\n"
        f"title: {title}\n"
        f"tags:\n  - 孙思邈\n  - {cat}\n  - 中医知识库\n"
        f"aliases: [{aliases}]\n"
        f"source: sun-simiao/references/{name}\n"
        "type: knowledge-base\n"
        "license: 教材知识整理，不构成诊断处方\n"
        "---\n\n"
    )


# ---------- Obsidian ----------

def cmd_obsidian(a):
    vault = Path(a.vault)
    if not vault.is_dir():
        print(f"错误：vault 目录不存在：{vault}", file=sys.stderr)
        return 2
    target = vault / KB_NAME
    target.mkdir(parents=True, exist_ok=True)
    new = kept = skipped = 0
    for p, num in kb_files():
        text = p.read_text(encoding="utf-8")
        dest = target / p.name
        content = make_frontmatter(num, p.name, text) + text
        if dest.exists():
            if dest.read_text(encoding="utf-8") == content:
                kept += 1
                continue
            if not a.force:
                skipped += 1   # 可能被用户手改过，不覆盖
                continue
        dest.write_text(content, encoding="utf-8")
        new += 1
    index = ["# 孙思邈中医知识库 · 索引", "", "> Obsidian MOC。[[文件名]] 为双链入口。", ""]
    groups = {}
    for p, num in kb_files():
        groups.setdefault(CATEGORY.get(num, "其他"), []).append((num, p.stem))
    for cat, items in sorted(groups.items()):
        index.append(f"## {cat}")
        for num, stem in items:
            index.append(f"- [[{stem}]]")
        index.append("")
    index.append("---")
    index.append("> 免责声明：本库为中医药/医学教材知识整理，仅供学习参考，不构成诊断或处方。急重症请立即就医或拨打120。")
    (target / "00_索引.md").write_text("\n".join(index), encoding="utf-8")
    print(f"Obsidian：{target}  新增/更新 {new}，未变 {kept}，跳过(有本地修改，--force 覆盖) {skipped}")
    return 0


# ---------- Dify ----------

def _dify_env():
    base = os.environ.get("DIFY_BASE_URL", "").rstrip("/")
    key = os.environ.get("DIFY_API_KEY", "")
    if not base or not key:
        return None, None
    return base, key


def _dify_req(base, key, method, path, body=None, timeout=30):
    url = f"{base}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
    return json.loads(raw) if raw else {}


def _dify_find_dataset(base, key, name):
    page = 1
    while page <= 10:
        r = _dify_req(base, key, "GET", f"/datasets?page={page}&limit=100")
        for d in r.get("data", []):
            if d.get("name") == name:
                return d["id"]
        if not r.get("has_more"):
            return None
        page += 1
    return None


def _dify_list_docs(base, key, ds):
    docs, page = {}, 1
    while page <= 20:
        r = _dify_req(base, key, "GET", f"/datasets/{ds}/documents?page={page}&limit=100")
        for d in r.get("data", []):
            docs[d.get("name")] = d["id"]
        if not r.get("has_more"):
            break
        page += 1
    return docs


def cmd_dify(a):
    base, key = _dify_env()
    if not base:
        print("未配置 DIFY_BASE_URL / DIFY_API_KEY 环境变量。技能不代持密钥，"
              "请在 Dify【知识库→API】创建 Dataset API key 后设置环境变量再运行。", file=sys.stderr)
        return 2
    files = kb_files()
    if a.dry_run:
        print(f"Dify dry-run：将同步 {len(files)} 个文件到知识库「{a.dataset}」")
        for p, num in files:
            print(f"  - {p.name}（{CATEGORY.get(num, '')}，{len(p.read_text(encoding='utf-8'))} 字符）")
        return 0
    try:
        ds = _dify_find_dataset(base, key, a.dataset)
        if ds is None:
            r = _dify_req(base, key, "POST", "/datasets", {
                "name": a.dataset,
                "indexing_technique": "high_quality",
                "process_rule": {"mode": "automatic"},
            })
            ds = r.get("id")
            existing = {}
            print(f"已创建 Dify 知识库：{a.dataset}")
        else:
            existing = _dify_list_docs(base, key, ds)
            print(f"命中已有知识库：{a.dataset}（现有文档 {len(existing)}）")
        created = updated = failed = 0
        for p, num in files:
            text = p.read_text(encoding="utf-8")
            name = p.name
            if name in existing:
                try:
                    _dify_req(base, key, "POST",
                              f"/datasets/{ds}/documents/{existing[name]}/index",
                              {"name": name, "data": text})
                    updated += 1
                except urllib.error.HTTPError as e:
                    print(f"  更新失败 {name}: HTTP {e.code}（可在 Dify 界面手动替换该文档）")
                    failed += 1
            else:
                try:
                    _dify_req(base, key, "POST", f"/datasets/{ds}/document/create-by-text", {
                        "name": name, "text": text,
                        "indexing_technique": "high_quality",
                        "process_rule": {"mode": "automatic"},
                    })
                    created += 1
                except urllib.error.HTTPError as e:
                    print(f"  创建失败 {name}: HTTP {e.code}")
                    failed += 1
        print(f"Dify 同步完成：新建 {created}，更新 {updated}，失败 {failed}")
        return 0 if failed == 0 else 1
    except (urllib.error.URLError, urllib.error.HTTPError) as e:
        print(f"Dify API 不可达或鉴权失败：{e}（未做任何修改）", file=sys.stderr)
        return 2


# ---------- ima ----------

IMA_GUIDE = """# ima 知识库导入说明

腾讯 ima.copilot 暂无公开的文档上传 API，知识库需在 ima 客户端手动导入。本文件夹已按 ima 兼容格式整理好全部 Markdown 文件，可直接整目录导入。

## 操作步骤（ima 桌面版）
1. 打开 ima → 左侧【知识库】→ 新建/选择知识库「孙思邈中医知识库」
2. 点【添加内容】→【本地文件】→ 选中本文件夹内全部 .md 文件（支持批量）
3. 等待解析完成；建议按分类分批导入，便于后续检索范围控制

## 文件命名
`NN-英文名.md` 前两位数字对应分类（见 00_目录索引.md）。

## 注意
- ima 对单文件大小有限制，若某文件导入失败，可在 Dify/Obsidian 端拆分后再导
- 导入内容为教材知识整理，不构成诊断处方
"""


def cmd_ima(a):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    toc = ["# 孙思邈中医知识库 · 目录", ""]
    for p, num in kb_files():
        shutil.copy2(p, out / p.name)
        toc.append(f"- {num} {p.name}｜{CATEGORY.get(num, '')}")
    toc += ["", "> 免责声明：仅供学习参考，不构成诊断或处方。急重症请立即就医或拨打120。"]
    (out / "00_目录索引.md").write_text("\n".join(toc), encoding="utf-8")
    (out / "导入说明.md").write_text(IMA_GUIDE, encoding="utf-8")
    print(f"ima 导入包已生成：{out}（{len(kb_files()) + 2} 个文件）")
    print("请在 ima 桌面端：知识库 → 添加内容 → 本地文件，批量选择本文件夹 .md 导入。")
    return 0


def cmd_status(a):
    n = len(kb_files())
    total = sum(len(p.read_text(encoding="utf-8")) for p, _ in kb_files())
    print(f"知识库源：{REF_DIR}")
    print(f"  文件 {n} 个，共 {total/1000:.1f}k 字符")
    base, _ = _dify_env()
    print(f"  Dify：{'已配置 ' + base if base else '未配置（需 DIFY_BASE_URL/DIFY_API_KEY 环境变量）'}")
    print(f"  Obsidian：用 obsidian --vault <你的vault路径> 生成带双链索引的知识库")
    print(f"  ima：无公开API，用 ima 命令生成导入包后在客户端手动导入")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(prog="kb_sync", description="孙思邈知识库三平台维护")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("obsidian"); p.add_argument("--vault", required=True)
    p.add_argument("--force", action="store_true"); p.set_defaults(func=cmd_obsidian)
    p = sub.add_parser("dify"); p.add_argument("--dataset", default=KB_NAME)
    p.add_argument("--dry-run", action="store_true"); p.set_defaults(func=cmd_dify)
    p = sub.add_parser("ima"); p.add_argument("--out", default="outputs/ima导入包")
    p.set_defaults(func=cmd_ima)
    p = sub.add_parser("status"); p.set_defaults(func=cmd_status)
    a = ap.parse_args(argv)
    return a.func(a) or 0


if __name__ == "__main__":
    sys.exit(main())
