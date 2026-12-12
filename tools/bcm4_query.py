# -*- coding: utf-8 -*-
"""bcm4_query — 反编译后的"代码导航"，给 AI agent 用（比 dump+grep 快一个量级）。

    python tools/bcm4_query.py <作品.bcm4> <命令> [参数] [--json]

命令
----
    ents                     角色/场景一览（块数、函数数）
    funcs [角色]             列出函数名
    fn <函数名> [--ent 角色]  打印该函数全文（不截断）
    calls <函数名>           谁调用了它、传了什么参数
    callers <函数名>         按调用方函数聚合（= calls 的摘要）
    writes <列表/变量名>      谁在写它（写点 + 索引 + 值 + 所在函数）
    reads <列表/变量名>       谁在读它
    div [--ent 角色]         所有除法点（除零 / NaN 体检入口）
    unset [函数名]           函数里"先读后写"的 暂存* 变量（未初始化就用）
    find <文本>              在渲染后的代码里全文搜索
    nan                      一次性体检：除法分母含 暂存/列表项 + 未初始化 暂存

设计约定
--------
- 一律读 `.bcm4` 原文，不依赖任何中间 dump 文件，因此永远与文件同步。
- 列表 id 解析走 "VAR 输入上的 lists_get 块 → 否则 shadow XML"，这是唯一可靠的两种来源
  （踩过坑：只看 shadow 会把所有 lists_replace 误判成同一个列表）。
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bcm4_api import Project  # noqa: E402

TMP = "暂存"


def load_project(args):
    if not args or not os.path.exists(args[0]):
        raise SystemExit(__doc__)
    return Project(args[0]), [a for a in args[1:] if a != "--json"], "--json" in args


def opt(rest, name):
    """取 --ent 这类带值选项。"""
    if name in rest:
        i = rest.index(name)
        if i + 1 < len(rest):
            return rest[i + 1]
    return None


def cmd_ents(p, rest):
    for e in p.ents:
        print(f"{e.kind}\t{e.name}\t{len(e.blocks)}块\t{len(e.functions())}个函数")


def cmd_funcs(p, rest):
    only = rest[0] if rest and not rest[0].startswith("--") else None
    for e in p.ents:
        if only and e.name != only:
            continue
        print(f"## {e.kind}:{e.name}")
        for n in e.functions():
            print("  " + n)


def cmd_fn(p, rest):
    if not rest:
        raise SystemExit("用法: fn <函数名> [--ent 角色]")
    name, only = rest[0], opt(rest, "--ent")
    found = False
    for e in p.ents:
        if only and e.name != only:
            continue
        lines = p.render_function(e, name)
        if lines is None:
            continue
        found = True
        print(f"## {e.kind}:{e.name}")
        print("\n".join(lines))
        caller = p.callers(name)
        if caller:
            print("  -- 调用方:")
            for fn, lst in caller.items():
                print(f"     {fn}  ×{len(lst)}")
    if not found:
        raise SystemExit(f"!! 没有函数 {name!r}（试试 funcs）")


def cmd_calls(p, rest):
    if not rest:
        raise SystemExit("用法: calls <函数名>")
    name = rest[0]
    rows = p.calls(name)
    if not rows:
        raise SystemExit(f"!! 没有任何地方调用 {name}")
    for c in rows:
        args = ", ".join(c["args"]) if c["args"] else ""
        print(f"{c['ent']}\t{c['func'] or '(顶层)'}\t调用 {name}({args})")


def cmd_callers(p, rest):
    if not rest:
        raise SystemExit("用法: callers <函数名>")
    for fn, lst in p.callers(rest[0]).items():
        print(f"{fn}  ×{len(lst)}")
        for c in lst:
            print(f"    调用 {rest[0]}({', '.join(c['args'])})")


def cmd_writes(p, rest):
    if not rest:
        raise SystemExit("用法: writes <列表/变量名>")
    name = rest[0]
    rows = p.writers(name)
    print(f"## {name}（{p.var_kind.get(p.var_id(name))}）共 {len(rows)} 个写点")
    for w in rows:
        idx = "" if w["index"] in ("-", None) else f"[{w['index']}]"
        print(f"{w['ent']}\t{w['func'] or '(顶层)'}\t{name}{idx} = {w['value']}")


def cmd_reads(p, rest):
    if not rest:
        raise SystemExit("用法: reads <列表/变量名>")
    name = rest[0]
    rows = p.readers(name)
    agg = {}
    for r in rows:
        agg.setdefault((r["ent"], r["func"]), []).append(r)
    print(f"## {name} 共 {len(rows)} 个读点，分布在 {len(agg)} 个函数")
    for (ent, fn), lst in agg.items():
        print(f"{ent}\t{fn or '(顶层)'}\t×{len(lst)}")


def cmd_div(p, rest):
    only = opt(rest, "--ent")
    rows = [d for d in p.divisions() if not only or d["ent"] == only]
    print(f"## 除法点 {len(rows)} 个（分母不是数字字面量的要重点看）")
    for d in rows:
        warn = "  ← 分母非字面量" if (d["b"] or "").strip()[:1] not in "0123456789-(" else ""
        print(f"{d['ent']}\t{d['func'] or '(顶层)'}\t{d['a']} / {d['b']}{warn}")


# ---------------------------------------------------------------- 未初始化暂存
def _walk_expr(ent, bid, acc, varname):
    """收集表达式树里读到的 变量[暂存*]（列表项不算）。"""
    stack = [bid]
    while stack:
        cur = stack.pop()
        b = ent.blocks.get(cur)
        if not b:
            continue
        t = b.get("type")
        if t in ("variables_get", "var_get"):
            names = set()
            if (b.get("fields") or {}).get("VAR"):
                names.add((b.get("fields") or {}).get("VAR"))
            sh = (b.get("shadows") or {}).get("VAR") or ""
            m = re.search(r'<field name="VAR">([^<]*)</field>', sh)
            if m:
                names.add(m.group(1))
            for vid in names:
                nm = varname(vid)
                if nm and nm.startswith(TMP):
                    acc.add(nm)
        elif t in ("lists_get_value", "lists_get"):
            pass  # 列表项不参与本检查
        for tgt in (ent.conns.get(cur) or {}):
            stack.append(tgt)


def _scan_unset(p, ent, func_name):
    """按执行顺序扫一个函数：记录 暂存* 的"第一次读"是否早于"第一次写"。"""
    bid = ent.functions().get(func_name)
    if bid is None:
        return []
    first_read, written, issues = {}, set(), []

    def var_of(b):
        f = (b.get("fields") or {})
        v = f.get("VAR") or f.get("valname")
        return p.var_name.get(v)

    def walk_expr_reads(stmt_bid):
        acc = set()
        for tgt in (ent.conns.get(stmt_bid) or {}):
            meta = ent.conns[stmt_bid][tgt]
            if meta.get("type") != "input" or meta.get("input_type") == "statement":
                continue
            _walk_expr(ent, tgt, acc, p.varname)
        for nm in acc:
            if nm and nm.startswith(TMP) and nm not in first_read:
                first_read[nm] = True
                if nm not in written:
                    issues.append(nm)

    def chain(cur, depth=0):
        guard = 0
        while cur and guard < 5000:
            guard += 1
            b = ent.blocks.get(cur)
            if not b:
                return
            walk_expr_reads(cur)
            nm = var_of(b)
            if nm and nm.startswith(TMP):
                written.add(nm)  # 写之后再用就不算问题
            for iname, head in ent.bodies(cur).items():
                chain(head, depth + 1)
            cur = ent.next_of(cur)

    body = ent.bodies(bid).get("STACK")
    chain(body)
    return [x for x in dict.fromkeys(issues)]


def _var_funcs(p):
    """{变量名: 用到它的函数集合} —— 用来区分"跨函数共享的暂存"和"函数内私有暂存"。"""
    out = {}
    for e in p.ents:
        for bid, b in e.blocks.items():
            t = b.get("type")
            if t not in ("variables_get", "var_get", "variables_set", "change_variable"):
                continue
            f = b.get("fields") or {}
            nm = p.varname(f.get("VAR") or f.get("valname"))
            if nm and nm.startswith(TMP):
                out.setdefault(nm, set()).add(e.proc_of(bid))
    return out


def cmd_unset(p, rest):
    only = rest[0] if rest and not rest[0].startswith("--") else None
    shared = _var_funcs(p)
    total = 0
    for e in p.ents:
        for fn in e.functions():
            if only and fn != only:
                continue
            bad = [v for v in _scan_unset(p, e, fn)
                   if len(shared.get(v) or ()) > 1]   # 只报跨函数共享的暂存
            if bad:
                total += len(bad)
                print(f"{e.kind}:{e.name}\t{fn}\t先读后写: {', '.join(bad)}")
    if not total:
        print("(没有发现先读后写的共享 暂存* 变量)")


def cmd_find(p, rest):
    if not rest:
        raise SystemExit("用法: find <文本>")
    kw = rest[0]
    hits = p.search(kw)
    print(f"## 命中 {len(hits)} 处")
    for ent, fn, line in hits[:200]:
        print(f"{ent}\t{fn}\t{line}")
    if len(hits) > 200:
        print(f"... 还有 {len(hits) - 200} 处")


def cmd_nan(p, rest):
    """NaN 体检：除法分母含 暂存/列表项 + 未初始化 暂存。"""
    print("== 可疑除法（分母不是数字字面量）")
    n = 0
    for d in p.divisions():
        b = (d["b"] or "").strip()
        if b[:1] in "0123456789-(" or b.startswith("列表["):
            if not b.startswith("列表["):
                continue
        n += 1
        print(f"{d['ent']}\t{d['func'] or '(顶层)'}\t{d['a']} / {b}")
    print(f"-- {n} 处")
    print("\n== 未初始化就用的 暂存*")
    cmd_unset(p, rest)


CMDS = {
    "ents": cmd_ents, "funcs": cmd_funcs, "fn": cmd_fn,
    "calls": cmd_calls, "callers": cmd_callers,
    "writes": cmd_writes, "reads": cmd_reads,
    "div": cmd_div, "unset": cmd_unset, "find": cmd_find, "nan": cmd_nan,
}


def main():
    p, rest, as_json = load_project(sys.argv[1:])
    if not rest or rest[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd = rest[0]
    fn = CMDS.get(cmd)
    if not fn:
        print(__doc__)
        raise SystemExit(f"!! 未知命令 {cmd!r}")
    rest = rest[1:]
    if as_json:
        # 仅对结构化命令给 JSON，便于 agent 消费
        if cmd == "writes":
            print(json.dumps(p.writers(rest[0]), ensure_ascii=False, indent=1))
            return
        if cmd == "calls":
            print(json.dumps(p.calls(rest[0]), ensure_ascii=False, indent=1))
            return
    fn(p, rest)


if __name__ == "__main__":
    main()
