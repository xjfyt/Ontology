# 企业知识库最小实现（非结构化文档 → 知识图谱）

源头是**非结构化 Markdown 文档**，用 **LLM 按本体抽取**出实体和关系，再灌进
**DozerDB（图谱）+ Milvus（向量）**，最后做**混合检索**。配置集中在 `config.yaml`。

样例是一家虚构工业物联网公司"云核科技"，文档横跨 **公司 / 产品 / 研发 / 销售 / 客户 / 财务 / 供应链**，
并埋了跨域线索，用来演示"图谱多跳"和"图+向量混合检索"。

## 完整链路

```
data/docs/*.md            # 非结构化源文档（你可替换成自己的）
   │  extract.py          # ① LLM 按 ontology.yaml 做 schema 引导抽取（必须配 LLM）
   ▼
data/extracted/*.json     # 抽取产物：entities / relationships / documents（可人工审核/修改）
   │  validate.py         # ② 离线校验抽取结果是否合本体（人在环质量门，不连库）
   ▼
DozerDB + Milvus          # ③ setup_neo4j.py 灌图谱；setup_milvus.py 灌向量
   │  run_demo.py         # ④ 混合检索演示
```

## 设计要点的落点

| 概念 | 落点 |
|---|---|
| 本体 = TBox，也是抽取 schema | `ontology.yaml`（喂给 LLM 限定抽取范围） |
| 非结构化 → 结构化 | `extract.py`（LLM 抽取 + 跨文档去重 + 关系解析） |
| 人在环审核 | `data/extracted/*.json` 可看可改；`validate.py` 卡合规 |
| 约束落在哪 | DozerDB 企业约束（唯一性+属性存在性）+ 本体元图 + 校验 |
| 文件节点挂载（正文不拆） | `Document` 节点 + `ABOUT` 边，正文切片进 Milvus |
| 两库 uid 挂钩 | Milvus 每个切片带 `doc_uid`，跳回图谱 Document→ABOUT→实体 |
| 混合检索 | `retrieve.py`：向量召回 + 图谱锚定扩展 |

## 前置：你提供两个数据库 + 一个 LLM

1. **DozerDB**（你已有 5.26.3.0）。
2. **Milvus**（standalone docker 最简单）：
   ```bash
   curl -sfL https://raw.githubusercontent.com/milvus-io/milvus/master/scripts/standalone_embed.sh -o se.sh
   bash se.sh start
   ```
3. **一个 LLM**（抽取步骤必须）。OpenAI 兼容即可：Ollama / vLLM / DeepSeek / OpenAI。

## 配置

把 `config.example.yaml` 复制为 `config.yaml`（macOS/Linux：`cp config.example.yaml config.yaml`；PowerShell：`Copy-Item config.example.yaml config.yaml`），再按本地环境填写。

- `neo4j`：填写 DozerDB 的连接地址、用户名、密码和数据库。
- `milvus`：核对服务地址，按需填写用户名和密码。
- `embedding`：填写 OpenAI 兼容的完整 `/embeddings` 地址、模型和服务要求的 API Key。
- `llm`：填写 OpenAI 兼容的 API 基础地址、模型和服务要求的 API Key。使用仓库附带的抽取结果时，可以先运行 `validate.py`，按需再配置 LLM。

## 运行

```bash
pip install -r requirements.txt

python extract.py        # ① LLM 抽取（首次需联网调 LLM）。可先 python extract.py --selftest 验证逻辑
python validate.py       # ② 审核抽取结果是否合本体
python setup_neo4j.py    # ③ 灌 DozerDB
python setup_milvus.py   # ④ 灌 Milvus（调用已配置的向量服务，会重建目标集合）
python run_demo.py       # ⑤ 看效果
```

## 演示输出

**A. 纯图谱多跳**（靠抽取出的跨域关系，向量库做不到）
- 采购了搭载 ARM Cortex-A53 芯片产品的客户有哪些？（供应商→元件→产品→采购→客户）
- G200 有哪些功能？谁开发、哪个版本发布？

**B. 混合检索问答**（语义向量 + 图谱事实）
- 有没有省电、续航长的产品？
- 华东制造集团买了什么？合同有什么特别条款？
- 支持工业通信协议的网关是哪款？

## 换成你自己的数据

1. 把你的 Markdown 丢进 `data/docs/`（删掉样例）。
2. 按需改 `ontology.yaml`（这一步也可让 LLM 帮你起草：把领域描述+高频问答喂给它，按该 yaml 结构产出，你再审）。
3. `extract.py` → `validate.py` → 灌库。

## 两个现实提醒

- **实体对齐是抽取里最难的一环**。本实现按"类+完全一致的名称"去重；真实数据里同一实体常有别名/写法差异（如"芯锐"vs"芯锐半导体"），会产生重复节点。上生产要加别名表或模糊匹配做实体消解。
- **Milvus 是否必要**：向量层已抽象，规模不大时可换成 Neo4j 5.x 原生向量索引，省掉双库同步。两库靠 uid 挂钩，最大风险是不同步，上线前补一致性维护。
