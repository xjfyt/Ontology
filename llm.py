"""LLM 封装（OpenAI 兼容：Ollama / vLLM / DeepSeek / OpenAI）。
extract.py 必须用它；问答的'生成答案'步骤可选用它。"""
import config


def available():
    return bool(config.LLM_BASE_URL and config.LLM_MODEL)


def _client():
    from openai import OpenAI
    return OpenAI(base_url=config.LLM_BASE_URL, api_key=config.LLM_API_KEY or "not-needed")


def chat(prompt, temperature=0.1):
    resp = _client().chat.completions.create(
        model=config.LLM_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=temperature,
    )
    return resp.choices[0].message.content


def generate_answer(question, context):
    prompt = (
        "你是企业知识库助手。请【只依据】下面提供的上下文回答问题，不要编造；"
        "如果上下文信息不足，请明确说明无法确定。\n\n"
        f"【问题】\n{question}\n\n【上下文】\n{context}\n\n"
        "请用简洁中文回答，并在结尾用一句话说明依据来自哪些数据（图谱事实 / 文档）。"
    )
    return chat(prompt, temperature=0.2)
