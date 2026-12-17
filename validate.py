"""离线校验：检查抽取出的实例数据是否符合本体（TBox）。
不连数据库。这是 LLM 抽取后的'人在环'质量门——发现幻觉类型、缺必填属性、悬空关系等。

运行：python validate.py
"""
import json
import os
import sys
import yaml

import config

BASE = config.BASE_DIR
EXTRACTED = os.path.join(BASE, "data", "extracted")


def load():
    with open(os.path.join(BASE, "ontology.yaml"), encoding="utf-8") as f:
        onto = yaml.safe_load(f)
    if not os.path.exists(os.path.join(EXTRACTED, "entities.json")):
        sys.exit("✗ 找不到 data/extracted/，请先运行 `python extract.py` 做抽取。")
    def rd(n):
        with open(os.path.join(EXTRACTED, n), encoding="utf-8") as f:
            return json.load(f)
    return onto, rd("entities.json"), rd("relationships.json"), rd("documents.json")


def main():
    onto, ents, rels, docs = load()
    classes, rel_types = onto["classes"], onto["relationships"]
    errors, warns = [], []

    uid2class = {}
    for e in ents:
        if e["class"] not in classes:
            errors.append(f"实体 {e['uid']} 的类 '{e['class']}' 不在本体中")
            continue
        uid2class[e["uid"]] = e["class"]
        for req in classes[e["class"]].get("required", []):
            if req not in e.get("props", {}):
                warns.append(f"实体 {e['uid']} ({e['class']}) 缺必填属性 '{req}'")

    for d in docs:
        for a in d.get("about", []):
            if a not in uid2class:
                errors.append(f"文档 {d['uid']} 挂载目标 '{a}' 不存在")

    for r in rels:
        rt = r["type"]
        if rt not in rel_types:
            errors.append(f"关系类型 '{rt}' 不在本体中")
            continue
        spec = rel_types[rt]
        for end, key in (("source", "from"), ("target", "to")):
            uid = r[key]
            if uid not in uid2class:
                errors.append(f"关系 {rt} 端点 '{uid}' 不存在")
                continue
            allowed = spec[end]
            allowed = allowed if isinstance(allowed, list) else [allowed]
            if uid2class[uid] not in allowed:
                errors.append(f"关系 {rt}: {uid} 是 {uid2class[uid]}，但 {end} 只允许 {allowed}")

    print("=" * 60)
    print(f"类 {len(classes)} / 关系类型 {len(rel_types)}")
    print(f"抽取得到：实体 {len(ents)} / 关系 {len(rels)} / 文档 {len(docs)}")
    print("=" * 60)
    for w in warns:
        print("  ~ 警告:", w)
    if errors:
        print(f"\n发现 {len(errors)} 个错误：")
        for e in errors:
            print("  ✗", e)
        sys.exit(1)
    print("✓ 抽取结果与本体自洽，可以灌库。" + (f"（{len(warns)} 条警告，可人工补全）" if warns else ""))


if __name__ == "__main__":
    main()
