from app.rag.prompt import build_rag_messages


class FakeChunk:
    title = "测试资料"
    source = "示例来源"
    publish_time = "2026-12-08T09:00:00+08:00"
    content = "这是一段测试内容。"


def test_build_rag_messages_contains_context_and_history() -> None:
    messages = build_rag_messages(
        "测试问题",
        [FakeChunk()],
        [{"role": "user", "content": "上一轮问题"}, {"role": "assistant", "content": "上一轮回答"}],
    )

    assert messages[0]["role"] == "system"
    assert "[1] 标题：测试资料" in messages[0]["content"]
    assert "这是一段测试内容。" in messages[0]["content"]
    assert messages[1] == {"role": "user", "content": "上一轮问题"}
    assert messages[2] == {"role": "assistant", "content": "上一轮回答"}
    assert messages[-1] == {"role": "user", "content": "测试问题"}


def test_build_rag_messages_handles_empty_context() -> None:
    messages = build_rag_messages("没有资料的问题", [])
    assert "没有检索到相关资料" in messages[0]["content"]
    assert "不要输出任何 [编号]" in messages[0]["content"]


def test_build_rag_messages_surfaces_search_failure() -> None:
    messages = build_rag_messages(
        "淘宝目前卖什么比较好？",
        [],
        search_errors=["360 搜索访问异常，请稍后再试或降低频率"],
    )

    system = messages[0]["content"]
    assert "本次外部搜索存在失败" in system
    assert "360 搜索访问异常" in system
    assert "检索暂时失败" in system
