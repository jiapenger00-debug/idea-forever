import pytest

from idea_forever import config, store


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    """每个用例用独立的临时库，不碰真实数据。"""
    monkeypatch.setattr(config, "db_path", lambda: tmp_path / "ideas.db")
    store.init_db()


def test_add_and_get():
    idea = store.add_idea("  做一个语音记录灵感的小工具  ", ["工具"])

    assert idea["id"] > 0
    assert idea["title"] == "做一个语音记录灵感的小工具"
    assert idea["content"] == "做一个语音记录灵感的小工具"
    assert idea["tags"] == ["工具"]
    assert idea["status"] == "inbox"
    assert idea["status_label"] == "待充实"
    assert idea["pinned"] is False
    assert store.get_idea(idea["id"])["content"] == idea["content"]


def test_add_rejects_empty():
    with pytest.raises(ValueError):
        store.add_idea("   ")


def test_make_title_truncates():
    idea = store.add_idea("一" * 40)

    assert idea["title"].endswith("…")
    assert len(idea["title"]) == 25


def test_list_puts_pinned_first():
    first = store.add_idea("第一条")
    second = store.add_idea("第二条")
    store.set_pinned(first["id"], True)

    assert [idea["id"] for idea in store.list_ideas()] == [first["id"], second["id"]]


def test_search_matches_content_and_plan():
    idea = store.add_idea("想法")
    store.save_ai_result(idea["id"], "充实内容里有独特词", "- [ ] 步骤里有另一个词")

    assert [item["id"] for item in store.list_ideas("独特词")] == [idea["id"]]
    assert [item["id"] for item in store.list_ideas("另一个词")] == [idea["id"]]
    assert store.list_ideas("不存在的词") == []


def test_status_filter_and_validation():
    idea = store.add_idea("想法")
    store.set_status(idea["id"], "doing")

    assert [item["id"] for item in store.list_ideas(status="doing")] == [idea["id"]]
    assert store.list_ideas(status="done") == []
    with pytest.raises(ValueError):
        store.set_status(idea["id"], "unknown")


def test_update_idea():
    idea = store.add_idea("旧内容", ["a"])
    updated = store.update_idea(idea["id"], "新内容", ["b", "c"])

    assert updated["content"] == "新内容"
    assert updated["title"] == "新内容"
    assert updated["tags"] == ["b", "c"]


def test_update_missing_idea_returns_none():
    assert store.update_idea(999, "内容") is None


def test_save_ai_result_sets_planned():
    idea = store.add_idea("想法")
    saved = store.save_ai_result(idea["id"], "说明", "- [ ] 第一步")

    assert saved["enriched"] == "说明"
    assert saved["status"] == "planned"
    assert saved["ai_updated_at"]


def test_save_ai_result_keeps_status_without_plan():
    idea = store.add_idea("想法")
    saved = store.save_ai_result(idea["id"], "说明", "")

    assert saved["status"] == "inbox"


def test_set_plan_and_delete_and_export():
    idea = store.add_idea("想法")
    updated = store.set_plan(idea["id"], "- [x] 第一步")

    assert updated["plan"] == "- [x] 第一步"
    assert store.export_markdown(updated).startswith("# 想法")
    assert store.delete_idea(idea["id"]) is True
    assert store.get_idea(idea["id"]) is None
    assert store.delete_idea(idea["id"]) is False
