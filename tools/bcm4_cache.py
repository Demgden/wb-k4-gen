# -*- coding: utf-8 -*-
"""bcm4_cache — 把任意 .bcm4 预编译成面向 AI 代理的逻辑缓存与理解难度索引。

定位
----
`bcm4_read.py` 的原模式产出「给人通读的散文」；本模块产出的是「给 AI 检索的事实」：
  * 剥掉 SVG 造型、坐标、shadow XML、广播历史等 99% 噪音，只留语义；
  * 每个函数/顶层脚本拆成独立小文件，避免一次把整部作品塞进上下文；
  * 给每个函数打可解释的 A/B/C/D 难度分与风险标签，让 agent 先选读法再读代码；
  * 记录源文件指纹（size/mtime/sha256），改动后立刻可发现缓存过期。

反编译器仍复用 bcm4_api.Project / bcm4_read.Reader，保证唯一真源，不另起一套实现。

缓存默认落在 tools4k4/out/ai_cache/<作品名>/（out/ 已被 .gitignore），不污染作品目录。
可用 --cache 指定别处；也可 import 本模块直接调用 build() / check_freshness()。
"""
import hashlib
import io
import json
import os
import re
import sys
import time
from collections import Counter, defaultdict
from contextlib import redirect_stdout

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
from bcm4_api import (CALL_TYPES, LIST_READ, LIST_WRITE, VAR_WRITE,  # noqa: E402
                      Project)
from bcm4_read import dump_free_comments  # noqa: E402

HATS = {"start_on_click", "start_as_a_mirror", "on_key", "on_keydown",
        "on_swipe", "start_on_msg", "start_on_tag", "start_on_cloud_msg", "self_listen"}
TMP_RE = re.compile(r"(?<![\w])暂存[0-9_]*")
CALL_RE = re.compile(r"调用\s+([^\s(（]+)")
DIV_RE = re.compile(r"\s/\s")
SEP = "# " + "─" * 42


def default_cache_dir(bcm4_path):
    stem = os.path.splitext(os.path.basename(bcm4_path))[0]
    return os.path.join(ROOT, "out", "ai_cache", stem)


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _fingerprint(path):
    st = os.stat(path)
    return {"size": st.st_size, "mtime": int(st.st_mtime)}


def check_freshness(bcm4_path, cache_dir=None):
    """返回 (状态, manifest)。状态: ok / stale / missing。只 stat，不读大文件。"""
    cache_dir = cache_dir or default_cache_dir(bcm4_path)
    mp = os.path.join(cache_dir, "manifest.json")
    if not os.path.exists(mp):
        return "missing", None
    try:
        man = json.load(open(mp, encoding="utf-8"))
    except Exception:
        return "missing", None
    if not os.path.exists(bcm4_path):
        return "stale", man
    cur = _fingerprint(bcm4_path)
    src = man.get("fingerprint") or {}
    if cur["size"] != src.get("size") or cur["mtime"] != src.get("mtime"):
        return "stale", man
    return "ok", man


def _render_roots(reader, ent):
    """与 bcm4_read.dump_entity 一致的顶层脚本渲染，返回文本行。"""
    bdj = ent.raw.get("block_data_json") or {}
    blocks = bdj.get("blocks") or {}
    conns = bdj.get("connections") or {}
    comments = bdj.get("comments") or {}
    reader.set_comments(comments, blocks)
    tops = [b for b in blocks.values() if not b.get("parent_id")]
    tops.sort(key=lambda x: (x.get("location") or [0, 9e9])[1])
    lines = []
    for hat in tops:
        t0 = hat.get("type")
        if t0 in ("procedures_2_defnoreturn", "procedures_2_return_value"):
            continue
        if t0 not in HATS:
            reader._pending = []
            txt = reader.expr(hat["id"], blocks, conns)
            buf = []
            reader.emit(buf, "", txt, hat)
            lines.append(f"── 孤立积木 @ loc{hat.get('location')}: {buf[0] if buf else txt}")
            continue
        ct = reader.comment_text(hat)
        suffix = f"  # {ct}" if ct else ""
        lines.append(f"── 脚本 @ loc{hat.get('location')}: {reader.hat_label(hat)}{suffix}")
        out = []
        if t0 in ("start_as_a_mirror", "self_listen"):
            bodies = reader.bodies_of(hat["id"], blocks, conns)
            if bodies.get("DO"):
                reader.render_chain(bodies["DO"], blocks, conns, 1, out, 10 ** 6)
            else:
                out.append("  (空)")
        else:
            nxt = None
            for tgt, meta in (conns.get(hat["id"]) or {}).items():
                if meta.get("type") == "next":
                    nxt = tgt
            if nxt:
                reader.render_chain(nxt, blocks, conns, 1, out, 10 ** 6)
            else:
                out.append("  (空)")
        lines.extend(out)
    buf = io.StringIO()
    with redirect_stdout(buf):
        dump_free_comments(comments, blocks)
    if buf.getvalue().strip():
        lines.append("── 自由注释 ──")
        lines.extend(buf.getvalue().rstrip("\n").splitlines())
    return lines


def _analyze(lines, ent_name, func_name, call_sites, shared_tmps):
    """计算可解释的理解难度（0..100）、风险标签与阅读建议。"""
    text = "\n".join(lines)
    branches = sum(1 for ln in lines if "否则如果" in ln) + (1 if any("如果 " in ln for ln in lines) else 0)
    loops = sum(1 for ln in lines if re.search(r"(重复\[|重复执行|重复直到)", ln))
    depths = [len(ln) - len(ln.lstrip(" ")) for ln in lines if ln.strip()]
    max_depth = (max(depths) // 2) if depths else 0
    tmps = sorted(set(TMP_RE.findall(text)))
    divisions = len(DIV_RE.findall(text))
    calls_out = sorted(set(CALL_RE.findall(text)))
    callers = sorted({c["func"] or "(顶层)" for c in call_sites})
    shared = sorted(set(tmps) & shared_tmps)

    score = (
        min(35, len(lines) / 6.0)
        + min(20, max_depth * 4)
        + min(15, branches * 1.5)
        + min(10, loops * 2)
        + min(12, len(shared) * 3)
        + min(8, divisions * 1.5)
    )
    score = round(min(100, score), 1)
    grade = "A" if score < 25 else "B" if score < 50 else "C" if score < 75 else "D"
    risks = []
    if len(lines) >= 200:
        risks.append("超长函数")
    if branches >= 10:
        risks.append(f"{branches}支条件链")
    if shared:
        risks.append("共享暂存")
    if divisions >= 5:
        risks.append("多处除法")
    if max_depth >= 8:
        risks.append("深层嵌套")
    if loops >= 8:
        risks.append("多循环")
    advice = {
        "A": "可直接通读", "B": "通读前先看风险标签，注意分支顺序",
        "C": "先读 where/writes 定位，再按分支分段读",
        "D": "不要整段读；先用 where 定位具体编号/分支，再读命中段",
    }[grade]
    return {
        "ent": ent_name, "name": func_name, "lines": len(lines),
        "branches": branches, "loops": loops, "max_depth": max_depth,
        "tmps": tmps, "shared_tmps": shared, "divisions": divisions,
        "calls_out": calls_out, "callers": callers, "call_sites": len(call_sites),
        "difficulty": score, "grade": grade, "risks": risks, "advice": advice,
        "first_line": lines[0].strip()[:120] if lines else "",
    }


def _index_relations(p):
    """一次遍历建立调用/写点/读点/除法索引，口径与 bcm4_api 完全一致。"""
    calls, divisions = [], []
    writes, reads = defaultdict(list), defaultdict(list)
    for ent in p.ents:
        for bid, b in ent.blocks.items():
            t = b.get("type")
            func = ent.proc_of(bid)
            if t in CALL_TYPES:
                nm = (b.get("fields") or {}).get("NAME")
                if not nm:
                    txt = re.sub(r"<[^>]+>", "", b.get("mutation") or "").strip()
                    nm = txt.split()[0] if txt else "?"
                args = {}
                ins = ent.inputs(bid)
                for i in range(10):
                    if f"ARG{i}" in ins:
                        args[i] = p.expr(ent, ins[f"ARG{i}"])
                calls.append({"ent": ent.name, "func": func, "proc": nm,
                              "args": [args[k] for k in sorted(args)], "bid": bid})
            if t in ("math_arithmetic", "math_modulo") and \
                    (b.get("fields") or {}).get("OP") in ("DIVIDE", None):
                divisions.append({"ent": ent.name, "func": func,
                                  "a": p._slot(ent, bid, "A", "DIVIDEND"),
                                  "b": p._slot(ent, bid, "B", "DIVISOR"), "bid": bid})
            if t in LIST_WRITE:
                vid = p._list_target(ent, bid)
                name = p.varname(vid) if vid else None
                idx = p._slot(ent, bid, "INDEX", "NUM", "NUMBER")
                val = p._slot(ent, bid, "VALUE", "ITEM")
                if t == "lists_append":
                    idx = "末项(追加)"
                elif t == "lists_delete":
                    val = "-"
                if name:
                    writes[name].append({"ent": ent.name, "func": func, "kind": t,
                                         "index": idx, "value": val, "bid": bid})
            elif t in VAR_WRITE:
                vid = p._var_target(ent, bid)
                name = p.varname(vid) if vid else None
                if t == "variables_set":
                    val = p._slot(ent, bid, "VALUE")
                else:
                    meth = (b.get("fields") or {}).get("method", "increase")
                    val = f"{meth} {p._slot(ent, bid, 'n', 'VALUE')}"
                if name:
                    writes[name].append({"ent": ent.name, "func": func, "kind": t,
                                         "index": "-", "value": val, "bid": bid})
            if t in LIST_READ and p._list_target(ent, bid):
                name = p.varname(p._list_target(ent, bid))
                reads[name].append({"ent": ent.name, "func": func, "kind": t,
                                    "index": p._slot(ent, bid, "INDEX", "NUM", "NUMBER") or "-", "bid": bid})
            elif t == "variables_get" and (b.get("fields") or {}).get("VAR"):
                name = p.varname((b.get("fields") or {}).get("VAR"))
                reads[name].append({"ent": ent.name, "func": func, "kind": t, "index": "-", "bid": bid})
    return {"calls": calls, "divisions": divisions, "writes": dict(writes), "reads": dict(reads)}


def build(bcm4_path, cache_dir=None, force=False, verbose=True, watch=None):
    """重建缓存；返回 manifest。watch 为可选重点标量变量名列表。"""
    t0 = time.time()
    if not os.path.exists(bcm4_path):
        raise SystemExit(f"!! 找不到作品: {bcm4_path}")
    cache_dir = cache_dir or default_cache_dir(bcm4_path)
    status, old_man = check_freshness(bcm4_path, cache_dir)
    if status == "ok" and not force:
        if verbose:
            print(f"缓存已是最新（{old_man['built_at']}），无需重建。")
        return old_man

    fdir, rdir = os.path.join(cache_dir, "functions"), os.path.join(cache_dir, "roots")
    for d in (cache_dir, fdir, rdir):
        os.makedirs(d, exist_ok=True)
    for d in (fdir, rdir):
        for fn in os.listdir(d):
            if fn.endswith(".txt"):
                os.remove(os.path.join(d, fn))

    p = Project(bcm4_path)
    reader = p.reader
    raw = p.raw

    call_index = defaultdict(list)
    for c in p.calls():
        call_index[c["proc"]].append(c)
    tmp_funcs = defaultdict(set)
    for ent in p.ents:
        for fn in ent.functions():
            lines = p.render_function(ent, fn) or []
            for t in set(TMP_RE.findall("\n".join(lines))):
                tmp_funcs[t].add((ent.name, fn))
    shared_tmps = {t for t, owners in tmp_funcs.items() if len(owners) >= 2}

    items = []
    fid = 0
    total_lines = 0
    for ent in p.ents:
        for fn in ent.functions():
            lines = p.render_function(ent, fn) or []
            fid += 1
            fname = f"f{fid:04d}.txt"
            info = _analyze(lines, ent.name, fn, call_index.get(fn, []), shared_tmps)
            info.update(id=fname[:-4], file="functions/" + fname, kind=ent.kind,
                        raw_blocks=len((ent.raw.get("block_data_json") or {}).get("blocks") or {}))
            # 头部是给 agent 的决策元数据，不是给人读的封面
            header = (
                f"# {ent.kind}:{ent.name}::{fn} grade={info['grade']} diff={info['difficulty']} "
                f"lines={info['lines']} branches={info['branches']} calls={info['call_sites']}\n"
                f"# risk={','.join(info['risks']) or 'none'} advice={info['advice']}\n"
                f"# callers={','.join(info['callers']) or '(top)'}\n{SEP}\n"
            )
            with open(os.path.join(fdir, fname), "w", encoding="utf-8", newline="\n") as f:
                f.write(header + "\n".join(lines) + "\n")
            items.append(info)
            total_lines += len(lines)

    roots = []
    for ridx, ent in enumerate(p.ents, 1):
        rname = f"r{ridx:04d}.txt"
        lines = _render_roots(reader, ent)
        header = f"# {ent.kind}:{ent.name}::(顶层脚本) lines={len(lines)}\n{SEP}\n"
        with open(os.path.join(rdir, rname), "w", encoding="utf-8", newline="\n") as f:
            f.write(header + "\n".join(lines) + "\n")
        roots.append({"id": f"r{ridx:04d}", "ent": ent.name, "kind": ent.kind,
                      "lines": len(lines), "file": "roots/" + rname})
        total_lines += len(lines)

    tables = {}
    for vid, v in (raw.get("variables") or {}).items():
        nm = v.get("name") or vid
        val = v.get("value")
        is_list = v.get("type") == "list"
        e = {"kind": "list" if is_list else "var",
             "scope": "global" if v.get("is_global", True) else "local"}
        if is_list:
            e["len"] = len(val) if isinstance(val, list) else 0
            e["value"] = val if isinstance(val, list) else []
        else:
            e["value"] = val
        tables[nm] = e

    orphans = []
    for ent in p.ents:
        blocks = (ent.raw.get("block_data_json") or {}).get("blocks") or {}
        for bid, b in blocks.items():
            pid = b.get("parent_id")
            if pid and pid not in blocks:
                orphans.append({"ent": ent.name, "bid": bid, "type": b.get("type"), "parent_id": pid})
    names_count = Counter(v.get("name") for v in (raw.get("variables") or {}).values())
    collisions = [n for n, c in names_count.items() if c > 1]

    # 通用常量快照：重点变量优先，其余标量全收（过滤超长文本）
    watch = list(watch or [])
    scalars = {k: e["value"] for k, e in tables.items() if e["kind"] == "var"}
    constants = {}
    for k in watch:
        if k in tables:
            e = tables[k]
            constants[k] = e["value"] if e["kind"] == "var" else f"<列表 {e['len']} 项>"
    for k, v in sorted(scalars.items(),
                       key=lambda kv: (kv[0].startswith("暂存") or len(kv[0]) <= 1, kv[0])):
        if k not in constants:
            constants[k] = (v if isinstance(v, (int, float, bool)) or v is None
                            else str(v)[:80])

    items.sort(key=lambda x: (-x["difficulty"], -x["call_sites"]))
    index = {
        "items": items, "roots": roots,
        "hotspots": sorted(items, key=lambda x: -x["call_sites"])[:20],
        "hardest": items[:20], "shared_tmps": sorted(shared_tmps),
        "orphans": orphans, "name_collisions": collisions,
    }
    man = {
        "source": os.path.abspath(bcm4_path),
        "fingerprint": _fingerprint(bcm4_path),
        "sha256": _sha256(bcm4_path),
        "built_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "build_sec": round(time.time() - t0, 2),
        "stats": {
            "source_bytes": os.path.getsize(bcm4_path),
            "ents": len(p.ents),
            "raw_blocks": sum(len((e.raw.get("block_data_json") or {}).get("blocks") or {}) for e in p.ents),
            "functions": len(items), "roots": len(roots), "pseudo_lines": total_lines,
            "cache_bytes": sum(os.path.getsize(os.path.join(dp, fn))
                               for dp, _, fns in os.walk(cache_dir) for fn in fns),
            "broadcasts_entries": len(raw.get("broadcasts") or {}),
            "styles": len((raw.get("theatre") or {}).get("styles") or {}),
            "variables": len(tables),
        },
        "constants": constants,
    }
    with open(os.path.join(cache_dir, "index.json"), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)
    with open(os.path.join(cache_dir, "tables.json"), "w", encoding="utf-8") as f:
        json.dump(tables, f, ensure_ascii=False, indent=1)
    with open(os.path.join(cache_dir, "relations.json"), "w", encoding="utf-8") as f:
        json.dump(_index_relations(p), f, ensure_ascii=False, indent=1)
    with open(os.path.join(cache_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    if verbose:
        print(f"缓存重建完成：{len(items)} 个函数 / {total_lines} 行伪代码 / {man['build_sec']}s")
        print(f"源文件 {man['stats']['source_bytes']:,} B → 逻辑缓存 {man['stats']['cache_bytes']:,} B")
    return man


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="预编译 .bcm4 为 AI 逻辑缓存与难度索引")
    ap.add_argument("bcm4")
    ap.add_argument("--cache", help="缓存目录（默认 tools4k4/out/ai_cache/<作品名>/）")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--watch", help="重点标量变量名，逗号分隔")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    cd = a.cache or default_cache_dir(a.bcm4)
    watch = [x.strip() for x in a.watch.split(",") if x.strip()] if a.watch else None
    m = build(a.bcm4, cd, force=a.force, watch=watch)
    if a.json:
        print(json.dumps(m, ensure_ascii=False, indent=1))
