"""非结构化文档 -> 知识图谱：用 LLM 按本体（schema）抽取实体和关系。

流程：
  1. 读 data/docs/*.md
  2. 对每篇文档，把【本体】当 schema 喂给 LLM，让它抽出实体和关系（只许用本体里的类型）
  3. 跨文档去重、给实体分配稳定 uid、把关系两端的名字解析成 uid
  4. 把每篇文档切片（供向量化）并记录它抽出了哪些实体（-> ABOUT 挂载）
  5. 写到 data/extracted/{entities,relationships,documents}.json，供后续灌库

输出是中间产物，建议先 `python validate.py` 审一遍（人在环），没问题再灌库。

运行：python extract.py            # 调真实 LLM
     python extract.py --selftest # 不调 LLM，用内置样例验证后处理逻辑
"""
import glob
import hashlib
import json
import os
import re
import sys
import yaml

import config
import llm

BASE = config.BASE_DIR
DOCS_DIR = os.path.join(BASE, "data", "docs")
OUT_DIR = os.path.join(BASE, "data", "extracted")


def load_ontology():
    with open(os.path.join(BASE, "ontology.yaml"), encoding="utf-8") as f:
        return yaml.safe_load(f)


# ---------- prompt ----------
def build_prompt(onto, doc_text):
    cls_lines = []
    for c, spec in onto["classes"].items():
        if c == "Document":
            continue  # 文档本身单独处理，不让 LLM 抽 Document 实体
        req = "、".join(spec.get("required", [])) or "（无）"
        cls_lines.append(f"- {c}（领域:{spec['domain']}，必填属性:{req}）")
    rel_lines = []
    for r, spec in onto["relationships"].items():
        if r == "ABOUT":
            continue
        tgt = spec["target"]
        tgt = "/".join(tgt) if isinstance(tgt, list) else tgt
        rel_lines.append(f"- {r}: {spec['source']} -> {tgt}")
    return f"""你是知识抽取引擎。根据下面的【本体】，从【文档】中抽取实体和关系。严格遵守：
1. 只能使用本体中定义的类和关系类型，绝不发明新类型。
2. 每个实体输出 name（规范中文名称）、class、props（尽量填上该类的必填属性）。
3. 每个关系输出 type、from、to，from/to 必须是你在 entities 里列出的某个实体的 name。
4. 只抽取文档明确陈述的事实，不要推测、不要编造。同一实体在多处出现请用完全一致的 name。
5. 金额请抽成纯数字（如 250000），日期用 YYYY-MM-DD。
6. 只输出 JSON，不要任何解释、不要 markdown 代码块。

【本体-类】
{chr(10).join(cls_lines)}

【本体-关系】
{chr(10).join(rel_lines)}

【文档】
{doc_text}

【输出格式】
{{"entities":[{{"name":"...","class":"...","props":{{}}}}],"relationships":[{{"type":"...","from":"...","to":"..."}}]}}"""


def parse_json(raw):
    raw = raw.strip()
    raw = re.sub(r"^```(json)?|```$", "", raw, flags=re.MULTILINE).strip()
    m = re.search(r"\{.*\}", raw, flags=re.DOTALL)  # 容错：抠出第一个 JSON 对象
    return json.loads(m.group(0) if m else raw)


# ---------- 切片（供向量化）----------
def chunk_text(text, max_len=300):
    blocks, chunks = [b.strip() for b in re.split(r"\n\s*\n", text) if b.strip()], []
    for b in blocks:
        b = re.sub(r"^#+\s*", "", b)  # 去掉 markdown 标题井号
        if len(b) <= max_len:
            chunks.append(b)
        else:
            cur = ""
            for sent in re.split(r"(?<=[。！？\n])", b):
                if len(cur) + len(sent) > max_len and cur:
                    chunks.append(cur.strip())
                    cur = ""
                cur += sent
            if cur.strip():
                chunks.append(cur.strip())
    return chunks


# ---------- 后处理（纯函数，可测）----------
def uid_for(cls, name):
    h = hashlib.md5(f"{cls}:{name}".encode("utf-8")).hexdigest()[:6]
    return f"{cls.lower()}-{h}"


def process(onto, per_doc):
    """per_doc: list of {file, title, text, extraction:{entities,relationships}}
    返回 (entities, relationships, documents)。"""
    classes, rels_spec = onto["classes"], onto["relationships"]
    entities = {}            # uid -> {uid, class, props}
    name_index = {}          # name -> list[(class, uid)]
    relationships = []
    seen_rel = set()
    documents = []

    def register(name, cls):
        if cls not in classes:
            print(f"    ! 跳过未知类实体：{cls} / {name}")
            return None
        name = (name or "").strip()
        if not name:
            return None
        uid = uid_for(cls, name)
        if uid not in entities:
            props = {"uid": uid}
            if "name" in classes[cls].get("required", []) or cls != "FinancialReport":
                props.setdefault("name", name)
            entities[uid] = {"uid": uid, "class": cls, "props": props}
            name_index.setdefault(name, []).append((cls, uid))
        return uid

    for d in per_doc:
        ex = d.get("extraction", {}) or {}
        doc_entity_uids = []
        # 实体
        for e in ex.get("entities", []):
            uid = register(e.get("name"), e.get("class"))
            if uid:
                # 合并属性（已有的不覆盖 name）
                for k, v in (e.get("props") or {}).items():
                    entities[uid]["props"].setdefault(k, v)
                doc_entity_uids.append(uid)
        # 关系（把 from/to 名字解析成 uid，优先匹配本体规定的端点类）
        for r in ex.get("relationships", []):
            rt = r.get("type")
            if rt not in rels_spec:
                print(f"    ! 跳过未知关系：{rt}")
                continue
            spec = rels_spec[rt]

            def resolve(nm, allowed):
                cands = name_index.get((nm or "").strip(), [])
                allowed = allowed if isinstance(allowed, list) else [allowed]
                for cls, uid in cands:
                    if cls in allowed:
                        return uid
                return cands[0][1] if cands else None

            fu = resolve(r.get("from"), spec["source"])
            tu = resolve(r.get("to"), spec["target"])
            if not fu or not tu:
                print(f"    ! 关系 {rt} 端点未解析：{r.get('from')} -> {r.get('to')}")
                continue
            key = (rt, fu, tu)
            if key not in seen_rel:
                seen_rel.add(key)
                relationships.append({"type": rt, "from": fu, "to": tu})

        # 文档本身：文件节点 + 切片 + 挂载到本文抽出的实体
        doc_uid = "doc-" + os.path.splitext(d["file"])[0].replace("_", "-")
        documents.append({
            "uid": doc_uid,
            "title": d["title"],
            "doc_type": "markdown",
            "source_file": d["file"],
            "about": sorted(set(doc_entity_uids)),
            "chunks": chunk_text(d["text"]),
        })

    return list(entities.values()), relationships, documents


def write_out(entities, relationships, documents):
    os.makedirs(OUT_DIR, exist_ok=True)
    for name, obj in [("entities", entities), ("relationships", relationships),
                      ("documents", documents)]:
        with open(os.path.join(OUT_DIR, f"{name}.json"), "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=2)
    print(f"\n✓ 已写出 data/extracted/  (实体 {len(entities)} / 关系 "
          f"{len(relationships)} / 文档 {len(documents)})")
    print("  建议先跑 `python validate.py` 审核，再灌库。")


def run_real():
    if not llm.available():
        sys.exit("✗ 未配置 LLM，无法抽取。请在 config.yaml 的 llm 段填好 base_url 和 model。")
    onto = load_ontology()
    per_doc = []
    files = sorted(glob.glob(os.path.join(DOCS_DIR, "*.md")))
    for path in files:
        fn = os.path.basename(path)
        text = open(path, encoding="utf-8").read()
        title = text.lstrip().split("\n", 1)[0].lstrip("# ").strip() or fn
        print(f"  抽取 {fn} ...")
        raw = llm.chat(build_prompt(onto, text))
        try:
            extraction = parse_json(raw)
        except Exception as e:
            print(f"    ! JSON 解析失败，跳过该文档：{e}")
            extraction = {"entities": [], "relationships": []}
        per_doc.append({"file": fn, "title": title, "text": text,
                        "extraction": extraction})
    write_out(*process(onto, per_doc))


def run_selftest():
    """不调用 LLM，用内置的'假抽取结果'验证后处理（去重/解析/切片）逻辑。"""
    onto = load_ontology()
    per_doc = [
        {"file": "a.md", "title": "公司", "text": "云核科技做工业物联网。\n\n张伟是研发工程师。",
         "extraction": {"entities": [
             {"name": "云核科技", "class": "Organization", "props": {"name": "云核科技"}},
             {"name": "张伟", "class": "Employee", "props": {"name": "张伟", "role": "研发工程师"}},
             {"name": "OTA 远程升级", "class": "Feature", "props": {"name": "OTA 远程升级"}},
         ], "relationships": [
             {"type": "DEVELOPED", "from": "张伟", "to": "OTA 远程升级"},
         ]}},
        {"file": "b.md", "title": "产品", "text": "G200 用了 OTA 远程升级。",
         "extraction": {"entities": [
             {"name": "智能网关 G200", "class": "Product", "props": {"name": "智能网关 G200", "category": "网关"}},
             {"name": "OTA 远程升级", "class": "Feature", "props": {"name": "OTA 远程升级"}},  # 跨文档重复
         ], "relationships": [
             {"type": "BELONGS_TO", "from": "OTA 远程升级", "to": "智能网关 G200"},
         ]}},
    ]
    ents, rels, docs = process(onto, per_doc)
    assert len(ents) == 4, ents               # OTA 去重后只剩一个
    assert len(rels) == 2, rels
    assert all(d["about"] for d in docs)
    assert docs[0]["uid"] == "doc-a"
    print("✓ selftest 通过：去重/关系解析/挂载/切片逻辑正常")
    print(json.dumps({"entities": ents, "relationships": rels}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        run_selftest()
    else:
        run_real()
