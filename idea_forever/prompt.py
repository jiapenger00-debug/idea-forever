"""提示词、模型输出切分、方案清单解析与勾选。纯函数，不依赖界面和存储。"""

from __future__ import annotations

SYSTEM_PROMPT = """你是「idea forever」里的灵感教练。用户会给你一条随手记下的灵感，通常只有一句话、零散、不完整。

你要做两件事：
1. 把它充实成一份看得懂、想得深的说明；
2. 给出一份今天就能动手的落地方案。

写作要求：
- 简体中文，Markdown，段落短，少用形容词。
- 具体、可执行，不写空话、套话、励志口号。
- 不编造数据、论文、案例或用户没提供的事实；需要查证的地方写「待核实：……」。
- 忠于用户原意：这是他的灵感。顺着他的想法延伸；可以补一个不同视角，但必须标明「补充建议」。

输出格式：严格只用下面两个二级标题，标题前后不要加别的大标题。

## 灵感充实
用 3-6 个小节把这个灵感讲清楚：它到底是什么、为什么值得做、有哪些可能的做法、现在最大的不确定是什么。

## 落地方案
先给 3-6 条可勾选步骤，每条一行，格式必须是 `- [ ] 步骤名：一句话说明`。
第一步必须是今天 30 分钟内能做完的事，之后由小到大排列。
步骤后面补三行：
**所需资源**：……
**主要风险**：……
**衡量标准**：怎么判断这件事做成了。
"""


def build_user_message(content: str, instruction: str = "") -> str:
    text = f"灵感原文：\n{content}"
    extra = (instruction or "").strip()
    if extra:
        text += f"\n\n补充要求：{extra}"
    return text


def split_sections(raw: str) -> tuple[str, str]:
    """把模型输出切成（灵感充实, 落地方案）。

    切不出「落地方案」标题时整段归入充实内容，方案留空——界面会如实显示「还没有方案」。
    """
    enriched_lines: list[str] = []
    plan_lines: list[str] = []
    in_plan = False

    for line in raw.replace("\r\n", "\n").split("\n"):
        stripped = line.strip()
        if stripped.startswith("#") and "落地方案" in stripped:
            in_plan = True
            continue
        if not in_plan and stripped.startswith("#") and "灵感充实" in stripped:
            continue
        if in_plan:
            plan_lines.append(line)
        else:
            enriched_lines.append(line)

    enriched = "\n".join(enriched_lines).strip()
    plan = "\n".join(plan_lines).strip()
    if not plan:
        return (enriched or raw.strip()), ""
    return enriched, plan


def _parse_checklist_line(line: str) -> dict | None:
    open_index = line.find("[")
    if open_index == -1:
        return None
    close_index = line.find("]", open_index + 1)
    if close_index == -1:
        return None

    marker = line[open_index + 1 : close_index]
    if marker != " " and marker.lower() != "x":
        return None

    before = line[:open_index].strip()
    if before not in ("-", "*", "+"):
        return None

    suffix = line[close_index + 1 :]
    text = suffix.strip()
    if not text:
        return None

    return {
        "prefix": line[:open_index],
        "suffix": suffix,
        "text": text,
        "done": marker.lower() == "x",
    }


def parse_checklist(plan: str) -> list[dict]:
    """找出方案里的 `- [ ]` / `- [x]` 行。返回 [{line_index, text, done}]。"""
    items: list[dict] = []
    for index, line in enumerate(plan.split("\n")):
        parsed = _parse_checklist_line(line)
        if parsed:
            items.append(
                {"line_index": index, "text": parsed["text"], "done": parsed["done"]}
            )
    return items


def checklist_progress(plan: str) -> tuple[int, int]:
    items = parse_checklist(plan)
    return sum(1 for item in items if item["done"]), len(items)


def toggle_checklist(plan: str, line_index: int, done: bool) -> str:
    """勾选 / 取消勾选指定行，返回改写后的方案。行号越界或该行不是清单行时原样返回。"""
    lines = plan.split("\n")
    if not 0 <= line_index < len(lines):
        return plan
    parsed = _parse_checklist_line(lines[line_index])
    if not parsed:
        return plan
    lines[line_index] = parsed["prefix"] + ("[x]" if done else "[ ]") + parsed["suffix"]
    return "\n".join(lines)


def markdown_without_checklist(plan: str) -> str:
    """去掉清单行之后剩下的说明文字（所需资源 / 风险 / 衡量标准等）。"""
    kept = [line for line in plan.split("\n") if _parse_checklist_line(line) is None]
    return "\n".join(kept)
