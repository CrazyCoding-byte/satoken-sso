"""
硬约束：校验模型回答是否锚定在检索原文上（grounding check）。
软约束（提示词）是"建议"，模型可能不听；这个模块是"执法"——
模型答完后，拿回答去 query_knowledge 返回的原文里比对，
原文没有的句子直接剔除。
"""
import re

# 虚词/功能字：不参与判定（原文可能没有但不算幻觉）
_STOP_CHARS = set("的了是在和与或及等为对由将被把让向从到于上中下内前后里外"
                  "可以能够能会要需应也都就而但如果因为所以这那你我他它们个条项种"
                  "年月日时分秒第号有加是由")

# 句子中至少 40% 的实词二元组要在原文出现，否则判为幻觉
THRESHOLD = 0.4


def _content_bigrams(text: str) -> set[str]:
    """提取中文实词二元组（去掉停用字和非汉字）。"""
    # [结果表达式 for 变量 in 可迭代对象 if 条件]
    chars = [c for c in text if "\u4e00" <= c <= "\u9fff" and c not in _STOP_CHARS]
    return {chars[i] + chars[i + 1] for i in range(len(chars) - 1)}


def _split_sentence(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"[。！？!?；;\n]+", text) if s.strip()]


def verify(answer: str, source: str) -> tuple[str, list[str]]:
    """逐句校验。返回 (清洗后的回答, 被剔除的幻觉句子)。"""
    if not source:
        return answer, []  # 没有原文对比不拦截
    src_bigrams = _content_bigrams(source) # 把课本原文挑成一堆两字词，存起来
    kept, dropped = [], []
    for sent in _split_sentence(answer): # 学生答案按句号切成一句一句
        bg = _content_bigrams(sent)  # 把这一句也挑成两字词
        if not bg:
            kept.append(sent)
            continue
        hit = len(bg & src_bigrams) # 这句的词，有几个在课本里出现过
        if hit / len(bg) >= THRESHOLD:  # 超过40%的词课本里有 → 算有据可依
            kept.append(sent) # 留着
        else:
            dropped.append(sent) # 不到40% → 瞎编的，删掉
    if not kept:
        return "知识库未说明。", dropped
    return "。".join(kept) + "。", dropped


def apply_grounding(messages: list, answer: str) -> str:
    """找到最后一次 query_knowledge 的返回作为原文，校验 answer。
   没有调过 query_knowledge 就原样返回（不影响查订单等其他回答）。"""
    source = ""
    for m in messages:
        if type(m).__name__ == "ToolMessage" and getattr(m, "name", "") == "query_knowledge":
            source = str(m.content)  # 取最后一次检索结果
    if not source:
        return answer
    cleaned, dropped = verify(answer, source)
    if dropped:
        print(f"[grounding]剔除幻觉句:{dropped}")  # 服务端日志可见
    return cleaned
