"""RAG 回答的 Prompt 组装。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, Protocol


class _ChunkLike(Protocol):
    title: str
    source: str
    publish_time: str | None
    content: str


SYSTEM_PROMPT = """你是商业资讯与客户服务助手。请基于给定的【检索资料】回答用户问题，并遵守以下要求：
1. 只使用检索资料中可核验的信息；资料不足时明确说明“根据当前资料无法确认”，不要编造。
2. 引用资料时在相应句子末尾标注 [编号]，编号必须与【检索资料】中的编号一致；没有检索到资料或资料与问题无关时，不要输出任何 [编号]，也不要引用未提供的资料。
3. 可以结合对话上下文理解指代，但不得补充资料未支持的事实。
4. 默认使用中文，直接给出简洁、可读的回答，不要输出与问题无关的内容。"""


def build_rag_messages(
    question: str,
    chunks: Sequence[_ChunkLike],
    history: Sequence[dict[str, Any]] | None = None,
    search_errors: Sequence[str] | None = None,
) -> list[dict[str, str]]:
    system_prompt = SYSTEM_PROMPT
    if chunks:
        context_blocks: list[str] = []
        for index, chunk in enumerate(chunks, start=1):
            context_blocks.append(
                "\n".join(
                    [
                        f"[{index}] 标题：{chunk.title}",
                        f"来源：{chunk.source}",
                        f"发布时间：{chunk.publish_time or '未知'}",
                        f"内容：{chunk.content}",
                    ]
                )
            )
        system_prompt += "\n\n【检索资料】\n" + "\n\n".join(context_blocks)
    else:
        system_prompt += "\n\n【检索资料】\n（没有检索到相关资料）"

    if search_errors:
        notes = "；".join(str(item)[:160] for item in list(search_errors)[:3])
        system_prompt += (
            "\n\n【检索情况】本次外部搜索存在失败："
            + notes
            + "。如果检索资料为空，请明确说明“检索暂时失败”，不要断言没有相关资料，"
            "可建议稍后重试；如果已有资料，只使用现有资料回答。"
        )

    messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
    for item in history or []:
        role = item.get("role")
        content = item.get("content")
        if role in {"user", "assistant"} and isinstance(content, str) and content.strip():
            messages.append({"role": role, "content": content[:1500]})
    messages.append({"role": "user", "content": question})
    return messages


SUBSCRIPTION_DIGEST_PROMPT = """你是商业订阅摘要助手。只根据本次新增检索资料生成简洁中文摘要：
1. 用 3～6 个要点概括真正新增的规则、政策、产品、融资或渠道动态；每个要点必须写出具体主体、动作和关键信息（如政策名称、产品型号、金额、时间、适用范围），不要复述订阅主题或空泛描述“有动态”。
2. 每个事实要点在句末标注对应 [编号]，保留关键日期、适用范围和生效时间；未知内容不要猜测。资料标注“发布时间未知（首次发现）”时不要擅自补日期。
3. 不输出“以下是摘要”等开场白，不评选投资建议，不把旧资料或搜索失败描述成没有相关事件。
4. 资料之间存在重复时合并表达；资料与订阅主题无关、只有旧闻、或不足以提取具体新增事实时，只回答“本次没有可推送的实质新增信息。”，不要标注引用，不要凑要点。"""


def build_subscription_digest_messages(
    question: str,
    chunks: Sequence[_ChunkLike],
    search_errors: Sequence[str] | None = None,
) -> list[dict[str, str]]:
    messages = build_rag_messages(question, chunks, search_errors=search_errors)
    messages[0]["content"] = (
        SUBSCRIPTION_DIGEST_PROMPT + "\n\n" + messages[0]["content"]
    )
    messages[-1]["content"] = f"订阅主题：{question}\n请只根据本次新增资料生成订阅摘要。"
    return messages
