from idea_forever import prompt


def test_split_sections():
    raw = """## 灵感充实
这是说明。

### 为什么值得做
因为……

## 落地方案
- [ ] 第一步：今天就做
- [ ] 第二步：明天做

**所需资源**：一台电脑
"""

    enriched, plan = prompt.split_sections(raw)

    assert "这是说明。" in enriched
    assert "为什么值得做" in enriched
    assert "## 灵感充实" not in enriched
    assert "- [ ] 第一步：今天就做" in plan
    assert "所需资源" in plan
    assert "## 落地方案" not in plan


def test_split_fallback_without_plan_heading():
    enriched, plan = prompt.split_sections("## 灵感充实\n只有说明，没有方案。")

    assert plan == ""
    assert "只有说明" in enriched


def test_split_handles_windows_line_endings():
    enriched, plan = prompt.split_sections("## 灵感充实\r\n说明\r\n## 落地方案\r\n- [ ] 步骤")

    assert "说明" in enriched
    assert "\r" not in enriched
    assert "步骤" in plan


def test_user_message_includes_instruction_only_when_present():
    with_instruction = prompt.build_user_message("做个 App", "预算 500")
    assert "做个 App" in with_instruction
    assert "预算 500" in with_instruction

    without = prompt.build_user_message("做个 App", "   ")
    assert "做个 App" in without
    assert "补充要求" not in without


PLAN = """- [ ] 第一步：写下来
- [x] 第二步：查资料
* [ ] 第三步：动手
**所需资源**：电脑
"""


def test_parse_checklist():
    items = prompt.parse_checklist(PLAN)

    assert [item["line_index"] for item in items] == [0, 1, 2]
    assert [item["done"] for item in items] == [False, True, False]
    assert items[0]["text"] == "第一步：写下来"


def test_checklist_progress():
    assert prompt.checklist_progress(PLAN) == (1, 3)


def test_toggle_checklist_writes_back():
    checked = prompt.toggle_checklist(PLAN, 0, True)
    assert "- [x] 第一步：写下来" in checked

    unchecked = prompt.toggle_checklist(checked, 1, False)
    assert "- [ ] 第二步：查资料" in unchecked


def test_toggle_checklist_leaves_other_lines_alone():
    assert prompt.toggle_checklist(PLAN, 3, True) == PLAN
    assert prompt.toggle_checklist(PLAN, 99, True) == PLAN


def test_markdown_without_checklist():
    rest = prompt.markdown_without_checklist(PLAN)

    assert "[ ]" not in rest
    assert "[x]" not in rest
    assert "所需资源" in rest


def test_ignores_non_checklist_lines():
    assert prompt.parse_checklist("见 [附录] 说明") == []
    assert prompt.parse_checklist("- 没有勾选框的列表项") == []
