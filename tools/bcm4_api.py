# -*- coding: utf-8 -*-
"""bcm4_api — 把反编译结果变成"可查询的结构"，供 AI agent / 脚本用。

为什么要有这一层
----------------
`bcm4_read.py` 输出的是**给人看的散文**。要回答"谁写了 列表[x]""谁调用了 与连接"
"这个函数里所有除法在哪"，之前只能 dump 成 txt 再 grep 中文，又慢又容易看漏
（本次实战：查一个 NaN 来源，翻了 4000 行文本 + 写了 6 个一次性脚本）。

这里把关系先算好：块 → 所属函数、变量/列表 → 写点/读点、函数 → 调用点。
CLI 见 `bcm4_query.py`；也可以 `from bcm4_api import Project` 直接用。

用法
----
    from bcm4_api import Project
    p = Project("xxx.bcm4")
    for w in p.writers("x"):            # 谁在写 列表[x]
        print(w["func"], w["index"], "=", w["value"])
    for c in p.calls("与连接"):          # 谁调了 与连接
        print(c["ent"], c["func"], c["args"])
"""
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bcm4_read import Reader, load  # noqa: E402  复用渲染器，避免第二套表达式实现

CALL_TYPES = ("procedures_2_callreturn", "procedures_2_callnoreturn", "procedures_call")
DEF_TYPES = ("procedures_2_defnoreturn", "procedures_2_defreturn", "procedures_definition")
LIST_WRITE = ("lists_replace", "lists_insert_value", "lists_append", "lists_delete")
LIST_READ = ("lists_get_value", "lists_get", "lists_length", "lists_index_of", "lists_is_exist")
VAR_WRITE = ("variables_set", "change_variable")

_SHADOW_VAR = re.compile(r'<field name="VAR">([^<]*)</field>')


class Ent:
    """一个角色/场景。"""

    def __init__(self, kind, name, raw):
        self.kind = kind
        self.name = name
        self.raw = raw
        bdj = raw.get("block_data_json") or {}
        self.blocks = bdj.get("blocks") or {}
        self.conns = bdj.get("connections") or {}

    def __repr__(self):
        return f"<{self.kind}:{self.name} {len(self.blocks)}块>"

    # ---------------------------------------------------------- 结构
    def inputs(self, bid):
        """{输入名: 子块 id}（只含挂了真块的槽，shadow 不算）"""
        out = {}
        for tgt, meta in (self.conns.get(bid) or {}).items():
            if meta.get("type") == "input":
                out[meta.get("input_name")] = tgt
        return out

    def bodies(self, bid):
        """{输入名: 语句链头}（C 形槽：DO / ELSE / STACK ...）"""
        out = {}
        for tgt, meta in (self.conns.get(bid) or {}).items():
            if meta.get("type") == "input" and meta.get("input_type") == "statement":
                out[meta.get("input_name")] = tgt
        return out

    def next_of(self, bid):
        for tgt, meta in (self.conns.get(bid) or {}).items():
            if meta.get("type") == "next":
                return tgt
        return None

    def functions(self):
        """{函数名: 定义块 id}"""
        out = {}
        for bid, b in self.blocks.items():
            if b.get("type") in DEF_TYPES:
                out[(b.get("fields") or {}).get("NAME") or bid] = bid
        return out

    def hats(self):
        """顶层非函数块（绿旗/点击/广播…），按 y 排序。"""
        tops = [b for b in self.blocks.values() if not b.get("parent_id")]
        tops.sort(key=lambda x: (x.get("location") or [0, 9e9])[1])
        return tops

    def proc_of(self, bid):
        """块所属函数名；不在函数里返回 None。"""
        cur = self.blocks.get(bid)
        for _ in range(600):
            if cur is None:
                return None
            if cur.get("type") in DEF_TYPES:
                return (cur.get("fields") or {}).get("NAME")
            cur = self.blocks.get(cur.get("parent_id"))
        return None


class Project:
    def __init__(self, path):
        self.path = path
        self.raw = load(path)
        self.reader = Reader(self.raw)
        self.var_name = {vid: v.get("name") for vid, v in (self.raw.get("variables") or {}).items()}
        self.var_kind = {vid: v.get("type", "any") for vid, v in (self.raw.get("variables") or {}).items()}
        th = self.raw.get("theatre") or {}
        self.ents = []
        for _sid, sc in (th.get("scenes") or {}).items():
            self.ents.append(Ent("场景", sc.get("name") or "?", sc))
        for _aid, ac in (th.get("actors") or {}).items():
            self.ents.append(Ent("角色", ac.get("name") or "?", ac))

    # ---------------------------------------------------------- 工具
    def varname(self, vid):
        return self.var_name.get(vid) or f"<var:{str(vid)[:8]}>"

    def var_id(self, name):
        for vid, n in self.var_name.items():
            if n == name:
                return vid
        return None

    def _list_target(self, ent, bid):
        """lists_* 块操作的列表 id：优先看 VAR 输入上挂的 lists_get 块，其次看 shadow。"""
        ins = ent.inputs(bid)
        if "VAR" in ins:
            f = ent.blocks.get(ins["VAR"], {}).get("fields") or {}
            if f.get("VAR"):
                return f["VAR"]
        sh = (ent.blocks.get(bid, {}).get("shadows") or {}).get("VAR") or ""
        m = _SHADOW_VAR.search(sh)
        return m.group(1) if m else None

    def _var_target(self, ent, bid):
        f = ent.blocks.get(bid, {}).get("fields") or {}
        return f.get("VAR") or f.get("valname")

    def expr(self, ent, bid):
        if not bid:
            return "?"
        return self.reader.expr(bid, ent.blocks, ent.conns)

    def _slot(self, ent, bid, *names):
        ins = ent.inputs(bid)
        for n in names:
            if n in ins:
                return self.expr(ent, ins[n])
        for n in names:
            lit = self.reader.shadow_literal(ent.blocks.get(bid, {}), n)
            if lit is not None:
                return lit
        return None

    # ---------------------------------------------------------- 查询
    def writers(self, name):
        """变量/列表的所有写点。返回 [{ent, func, kind, index, value, bid}]"""
        vid = self.var_id(name)
        if vid is None:
            raise SystemExit(f"!! 没有名为 {name!r} 的变量/列表")
        out = []
        for ent in self.ents:
            for bid, b in ent.blocks.items():
                t = b.get("type")
                if t in LIST_WRITE:
                    if self._list_target(ent, bid) != vid:
                        continue
                    idx = self._slot(ent, bid, "INDEX", "NUM", "NUMBER")
                    val = self._slot(ent, bid, "VALUE", "ITEM")
                    if t == "lists_append":
                        idx = "末项(追加)"
                    elif t == "lists_delete":
                        val = "-"
                    out.append(dict(ent=ent.name, func=ent.proc_of(bid), kind=t,
                                    index=idx, value=val, bid=bid))
                elif t in VAR_WRITE:
                    if self._var_target(ent, bid) != vid:
                        continue
                    if t == "variables_set":
                        val = self._slot(ent, bid, "VALUE")
                    else:
                        meth = (b.get("fields") or {}).get("method", "increase")
                        val = f"{meth} {self._slot(ent, bid, 'n', 'VALUE')}"
                    out.append(dict(ent=ent.name, func=ent.proc_of(bid), kind=t,
                                    index="-", value=val, bid=bid))
        return out

    def readers(self, name):
        """变量/列表的所有读点。"""
        vid = self.var_id(name)
        if vid is None:
            raise SystemExit(f"!! 没有名为 {name!r} 的变量/列表")
        out = []
        for ent in self.ents:
            for bid, b in ent.blocks.items():
                if b.get("type") in LIST_READ and self._list_target(ent, bid) == vid:
                    idx = self._slot(ent, bid, "INDEX", "NUM", "NUMBER")
                    out.append(dict(ent=ent.name, func=ent.proc_of(bid),
                                    kind=b.get("type"), index=idx or "-", bid=bid))
                elif b.get("type") == "variables_get":
                    if (b.get("fields") or {}).get("VAR") == vid:
                        out.append(dict(ent=ent.name, func=ent.proc_of(bid),
                                        kind="variables_get", index="-", bid=bid))
        return out

    def calls(self, proc=None):
        """调用点。proc 为空时返回全部。返回 [{ent, func, proc, args, bid}]"""
        out = []
        for ent in self.ents:
            for bid, b in ent.blocks.items():
                if b.get("type") not in CALL_TYPES:
                    continue
                nm = (b.get("fields") or {}).get("NAME")
                if not nm:  # 老格式：名字在 mutation 里
                    txt = re.sub(r"<[^>]+>", "", b.get("mutation") or "").strip()
                    nm = txt.split()[0] if txt else "?"
                if proc and nm != proc:
                    continue
                args = {}
                ins = ent.inputs(bid)
                for i in range(10):
                    k = f"ARG{i}"
                    if k in ins:
                        args[i] = self.expr(ent, ins[k])
                out.append(dict(ent=ent.name, func=ent.proc_of(bid), proc=nm,
                                args=[args[k] for k in sorted(args)], bid=bid))
        return out

    def callers(self, proc):
        """{函数名: [调用点]} —— 谁调用了 proc（按所属函数聚合）"""
        agg = {}
        for c in self.calls(proc):
            agg.setdefault(c["func"] or "(顶层脚本)", []).append(c)
        return agg

    def divisions(self):
        """所有除法点：[(ent, func, 被除数, 除数)]，用于除零/NaN 体检。"""
        out = []
        for ent in self.ents:
            for bid, b in ent.blocks.items():
                if b.get("type") in ("math_arithmetic", "math_modulo") and \
                        (b.get("fields") or {}).get("OP") in ("DIVIDE", None):
                    out.append(dict(ent=ent.name, func=ent.proc_of(bid),
                                    a=self._slot(ent, bid, "A", "DIVIDEND"),
                                    b=self._slot(ent, bid, "B", "DIVISOR"), bid=bid))
        return out

    def render_function(self, ent, name):
        """把某函数渲染成文本行（完整，不截断）。"""
        bid = ent.functions().get(name)
        if bid is None:
            return None
        # 反编译输出同样带注释：块上挂的编辑器注释接在对应行尾
        bdj = ent.raw.get("block_data_json") or {}
        self.reader.set_comments(bdj.get("comments") or {}, ent.blocks)
        out = []
        self.reader.render_procedure(bid, ent.blocks[bid], ent.blocks, ent.conns, 0, out, 10 ** 6)
        return out

    def search(self, text):
        """在"渲染后的代码"里全文搜索，返回 [(ent, func, 行)]"""
        hits = []
        for ent in self.ents:
            for name in ent.functions():
                for line in self.render_function(ent, name) or []:
                    if text in line:
                        hits.append((ent.name, name, line.strip()))
        return hits

    def dump_functions(self):
        """{角色: [函数名]}"""
        return {e.name: list(e.functions()) for e in self.ents}
