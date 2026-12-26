# -*- coding: utf-8 -*-
"""bcm4_ai — AI 代理读写任意 .bcm4 的统一入口（缓存 + 难度索引 + 阅读预算 + 校验闭环）。

用法:
    python tools/bcm4_ai.py <作品.bcm4> <命令> [参数] [--cache 目录] [--json]

开工第一条:
    python tools/bcm4_ai.py <作品.bcm4> orient

命令
----
    orient                       全局速览 / 真实常量 / 难度画像 / 静态体检
    status                       缓存新鲜度与指纹
    refresh                      源文件变化后重建缓存
    index [--grade D,C] [--ent 名] [--top N] [--hot]   按理解难度或调用热度看函数
    fn <函数名> [--ent 名] [--list]                    读单个函数（含难度与调用方）
    roots [角色名]                                     顶层入口脚本
    where <关键词> [--ent 名] [--around N] [--limit N] 只读取命中附近，不整段读
    data <变量/列表名> [--head N] [--tail N] [--full]  查看当前值
    budget <token预算> [关键词]                        在预算内推荐先读哪些函数
    calls <函数名> / writes <名> / reads <名> / div / nan   关系查询（直接读原文）
    dump [角色名]                                      等价 bcm4_read.py --ai 的紧凑输出
    diff <另一个.bcm4>                                 对比函数与数据表变化
    verify                                            跑四道校验并汇总计数
    snapshot [--note 说明]                             改前一键备份并核对指纹
    guard [--after <备份.bcm4>]                        改后：校验 + 刷新缓存 + 差异汇总

所有读缓存命令支持 --json；加 --auto-refresh 可在缓存过期时自动重建。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import bcm4_cache as C  # noqa: E402

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _cache(a):
    return a.cache or C.default_cache_dir(a.bcm4)


def _load(a, auto=False):
    cd = _cache(a)
    st, man = C.check_freshness(a.bcm4, cd)
    if st != "ok":
        if auto or a.auto_refresh:
            man = C.build(a.bcm4, cd, verbose=False, watch=a.watch)
            st = "ok"
        else:
            print(f"!! 缓存{('不存在' if st == 'missing' else '已过期')}："
                  f"先跑 python tools/bcm4_ai.py \"{a.bcm4}\" refresh", file=sys.stderr)
    ip = os.path.join(cd, "index.json")
    idx = json.load(open(ip, encoding="utf-8")) if os.path.exists(ip) else None
    return st, man, idx


def _read_cached(cd, rel):
    p = os.path.join(cd, rel)
    return open(p, encoding="utf-8").read() if os.path.exists(p) else ""


def _tok_est(text):
    cjk = sum(1 for ch in text if ord(ch) > 127)
    return int(cjk * 0.7 + (len(text) - cjk) * 0.25)


def cmd_orient(a):
    st, man, idx = _load(a)
    if not man or not idx:
        return
    s = man["stats"]
    grades = {}
    for it in idx["items"]:
        grades[it["grade"]] = grades.get(it["grade"], 0) + 1
    out = {
        "cache": st, "built_at": man["built_at"], "file": os.path.basename(a.bcm4),
        "source_MB": round(s["source_bytes"] / 1048576, 2),
        "cache_KB": round(s["cache_bytes"] / 1024, 1),
        "compression": round(s["source_bytes"] / max(1, s["cache_bytes"]), 1),
        "ents": s["ents"], "raw_blocks": s["raw_blocks"],
        "functions": s["functions"], "pseudo_lines": s["pseudo_lines"],
        "grades": grades, "constants": man["constants"],
        "hardest": [f"{x['ent']}.{x['name']}({x['grade']}/{x['difficulty']})" for x in idx["hardest"][:5]],
        "hotspots": [f"{x['ent']}.{x['name']}×{x['call_sites']}" for x in idx["hotspots"][:5]],
        "health": {"orphan_blocks": len(idx["orphans"]),
                   "name_collisions": idx["name_collisions"],
                   "shared_tmps": len(idx["shared_tmps"]),
                   "broadcasts_entries": s["broadcasts_entries"]},
    }
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return
    print(f"=== {out['file']} · 缓存 {st} ({man['built_at']}) ===")
    print(f"原文 {out['source_MB']} MB / {s['raw_blocks']} 块 / {s['broadcasts_entries']} 条广播映射")
    print(f"逻辑缓存 {out['cache_KB']} KB（压缩 {out['compression']} 倍）：{s['functions']} 个函数 / {s['pseudo_lines']} 行伪代码")
    print(f"难度分布：A {grades.get('A',0)} · B {grades.get('B',0)} · C {grades.get('C',0)} · D {grades.get('D',0)}")
    print("当前真实常量（标量变量快照）：")
    for k, v in list(man["constants"].items())[:25]:
        print(f"  {k} = {v}")
    if len(man["constants"]) > 25:
        print(f"  ... 另有 {len(man['constants']) - 25} 项，用 --json 看全部")
    print(f"最难读：{', '.join(out['hardest'])}")
    print(f"最常用：{', '.join(out['hotspots'])}")
    print(f"体检：悬空块 {len(idx['orphans'])} · 同名变量/列表 {idx['name_collisions']} · 共享暂存 {len(idx['shared_tmps'])} 个")
    if st != "ok":
        print(">> 请先运行 refresh")


def cmd_status(a):
    st, man = C.check_freshness(a.bcm4, _cache(a))
    print(json.dumps({"status": st, "built_at": (man or {}).get("built_at"),
                      "source": (man or {}).get("source"),
                      "fingerprint": (man or {}).get("fingerprint"),
                      "sha256": (man or {}).get("sha256")}, ensure_ascii=False, indent=1))


def cmd_refresh(a):
    C.build(a.bcm4, _cache(a), force=True, watch=a.watch)


def cmd_index(a):
    st, man, idx = _load(a)
    if not idx:
        return
    rows = idx["hotspots"] if a.hot else idx["items"]
    if a.grade:
        gs = set(g.strip().upper() for g in a.grade.split(","))
        rows = [x for x in rows if x["grade"] in gs]
    if a.ent:
        rows = [x for x in rows if a.ent in x["ent"]]
    if a.top:
        rows = rows[:a.top]
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return
    print(f"# 难度索引（共 {len(rows)} 条；A易/B中/C难/D高危）")
    for x in rows:
        print(f"{x['grade']} {x['difficulty']:5.1f} | {x['lines']:4d}行 {x['branches']:2d}分支 "
              f"调用{x['call_sites']:3d}次 | {x['ent']}.{x['name']} | "
              f"风险:{','.join(x['risks']) or '无'} | {x['advice']}")


def cmd_fn(a):
    st, man, idx = _load(a)
    if not idx:
        return
    cd = _cache(a)
    hits = [x for x in idx["items"] if x["name"] == a.name and (not a.ent or a.ent in x["ent"])]
    if a.list_mode:
        for x in hits:
            print(f"{x['ent']}.{x['name']}  {x['grade']}级/{x['difficulty']}  {x['lines']}行  "
                  f"被调用{x['call_sites']}次  风险:{','.join(x['risks']) or '无'}")
        return
    if not hits:
        print(f"!! 没有函数 {a.name!r}（可跑 index 或 where 找）")
        return
    for x in hits:
        print(_read_cached(cd, x["file"]))
        if x["callers"]:
            print(f"# callers: {', '.join(x['callers'])}")


def cmd_roots(a):
    st, man, idx = _load(a)
    if not idx:
        return
    cd = _cache(a)
    rows = [r for r in idx["roots"] if not a.ent or a.ent in r["ent"]]
    if not a.ent:
        for r in rows:
            print(f"{r['id']}  {r['ent']:<14} {r['lines']:5d}行  {r['file']}")
    else:
        for r in rows:
            print(_read_cached(cd, r["file"]))


def cmd_where(a):
    st, man, idx = _load(a)
    if not idx:
        return
    cd = _cache(a)
    hits = []
    for x in idx["items"]:
        if a.ent and a.ent not in x["ent"]:
            continue
        lines = _read_cached(cd, x["file"]).splitlines()
        for i, ln in enumerate(lines):
            if ln.startswith("#") or ln.startswith("# " + "─"):
                continue
            if a.kw in ln:
                hits.append((x, i, ln.strip()))
    if a.json:
        print(json.dumps([{"ent": h[0]["ent"], "func": h[0]["name"], "grade": h[0]["grade"],
                           "line": h[2]} for h in hits[:a.limit]], ensure_ascii=False, indent=1))
        return
    print(f"# 命中 {len(hits)} 处（关键词 {a.kw!r}）")
    if a.around and hits:
        cache_lines = {}
        for x, i, ln in hits[:a.limit]:
            if x["id"] not in cache_lines:
                cache_lines[x["id"]] = _read_cached(cd, x["file"]).splitlines()
            all_lines = cache_lines[x["id"]]
            print(f"\n── {x['ent']}.{x['name']} ({x['grade']}级/{x['lines']}行) 命中第 {i} 行")
            for j in range(max(5, i - a.around), min(len(all_lines), i + a.around + 1)):
                print(f"{'>>' if j == i else '  '} {j:4d}| {all_lines[j]}")
    else:
        for x, i, ln in hits[:a.limit]:
            print(f"{x['grade']} {x['ent']}.{x['name']}:{i}  {ln[:200]}")
    if len(hits) > a.limit:
        print(f"... 还有 {len(hits) - a.limit} 处，可用 --ent / --around 缩小")


def cmd_data(a):
    st, man, idx = _load(a)
    if not idx:
        return
    tables = json.load(open(os.path.join(_cache(a), "tables.json"), encoding="utf-8"))
    key = a.name
    if key not in tables:
        cand = [k for k in tables if key in k]
        if len(cand) == 1:
            key = cand[0]
        elif cand:
            print(f"!! 不唯一，请从下面选：{', '.join(cand[:20])}")
            return
        else:
            print(f"!! 没有变量/列表 {a.name!r}")
            return
    e = tables[key]
    val = e["value"]
    if e["kind"] == "list" and not a.full:
        head = a.head if a.head is not None else 40
        tail = a.tail if a.tail is not None else 0
        shown = val[:head] + (["..."] + val[-tail:] if tail and len(val) > head + tail else [])
        out = {"name": key, "kind": "list", "len": e["len"], "shown": shown}
    else:
        out = {"name": key, "kind": e["kind"], "value": val}
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return
    print(f"# {key} ({out['kind']}" + (f", {e['len']} 项)" if e["kind"] == "list" else ")"))
    print(json.dumps(out.get("shown", out.get("value")), ensure_ascii=False, indent=1))


def cmd_budget(a):
    st, man, idx = _load(a)
    if not idx:
        return
    cd = _cache(a)
    kws = a.kw.split(",") if a.kw else []
    scored = []
    for x in idx["items"]:
        txt = _read_cached(cd, x["file"])
        rel = sum(txt.count(k) for k in kws)
        s = rel * 100 + x["call_sites"] * 2 - x["difficulty"] * 0.5
        scored.append((s, x, txt))
    scored.sort(key=lambda t: -t[0])
    used, chosen = 0, []
    for s, x, txt in scored:
        cost = _tok_est(txt)
        if used + cost > a.tokens and chosen:
            continue
        chosen.append((x, cost))
        used += cost
        if used >= a.tokens:
            break
    print(f"# 预算 {a.tokens} token，推荐先读 {len(chosen)} 个函数（估算 {used} token）")
    for x, cost in chosen:
        print(f"  ~{cost:5d} tok | {x['grade']} {x['lines']:4d}行 | {x['ent']}.{x['name']} | {x['advice']}")


def _slow_path(a):
    """关系查询：优先读缓存里预计算的关系索引（与 bcm4_api 同源），缓存不可用时直读原文。"""
    st, man = C.check_freshness(a.bcm4, _cache(a))
    rp = os.path.join(_cache(a), "relations.json")
    if st == "ok" and os.path.exists(rp):
        rel = json.load(open(rp, encoding="utf-8"))
        if a.cmd == "calls":
            rows = [c for c in rel["calls"] if c["proc"] == a.name]
            if not rows:
                print(f"!! 没有任何地方调用 {a.name}")
                return
            for c in rows:
                print(f"{c['ent']}\t{c['func'] or '(顶层)'}\t调用 {c['proc']}({', '.join(c['args'])})")
        elif a.cmd == "writes":
            rows = rel["writes"].get(a.name, [])
            print(f"## {a.name} 共 {len(rows)} 个写点")
            for w in rows:
                print(f"{w['ent']}\t{w['func'] or '(顶层)'}\t{a.name} = {w['value']}")
        elif a.cmd == "reads":
            rows = rel["reads"].get(a.name, [])
            agg = {}
            for r in rows:
                agg[(r["ent"], r["func"])] = agg.get((r["ent"], r["func"]), 0) + 1
            print(f"## {a.name} 共 {len(rows)} 个读点，分布在 {len(agg)} 个函数")
            for (e, f), n in sorted(agg.items(), key=lambda kv: -kv[1]):
                print(f"{e}\t{f or '(顶层)'}\t×{n}")
        elif a.cmd == "div":
            print(f"## 除法点 {len(rel['divisions'])} 个")
            for d in rel["divisions"]:
                warn = "  ← 分母非字面量" if (d["b"] or "").strip()[:1] not in "0123456789-(" else ""
                print(f"{d['ent']}\t{d['func'] or '(顶层)'}\t{d['a']} / {d['b']}{warn}")
        elif a.cmd == "nan":
            bad = [d for d in rel["divisions"] if (d["b"] or "").strip()[:1] not in "0123456789-("]
            print(f"== 可疑除法（分母非字面量）{len(bad)} 处")
            for d in bad:
                print(f"{d['ent']}\t{d['func'] or '(顶层)'}\t{d['a']} / {d['b']}")
        return
    from bcm4_api import Project
    p = Project(a.bcm4)
    if a.cmd == "calls":
        for c in p.calls(a.name):
            print(f"{c['ent']}\t{c['func'] or '(顶层)'}\t调用 {c['proc']}({', '.join(c['args'])})")
    elif a.cmd == "writes":
        for w in p.writers(a.name):
            print(f"{w['ent']}\t{w['func'] or '(顶层)'}\t{a.name} = {w['value']}")
    elif a.cmd == "reads":
        agg = {}
        for r in p.readers(a.name):
            agg[(r["ent"], r["func"])] = agg.get((r["ent"], r["func"]), 0) + 1
        for (e, f), n in sorted(agg.items(), key=lambda kv: -kv[1]):
            print(f"{e}\t{f or '(顶层)'}\t×{n}")
    elif a.cmd == "div":
        for d in p.divisions():
            warn = "  ← 分母非字面量" if (d["b"] or "").strip()[:1] not in "0123456789-(" else ""
            print(f"{d['ent']}\t{d['func'] or '(顶层)'}\t{d['a']} / {d['b']}{warn}")
    elif a.cmd == "nan":
        print("== 可疑除法（分母非字面量）")
        n = 0
        for d in p.divisions():
            if (d["b"] or "").strip()[:1] in "0123456789-(":
                continue
            n += 1
            print(f"{d['ent']}\t{d['func'] or '(顶层)'}\t{d['a']} / {d['b']}")
        print(f"-- {n} 处")


def cmd_dump(a):
    """直接输出面向 AI 的紧凑反编译文本（等价于 bcm4_read.py --ai）。"""
    cmd = [sys.executable, os.path.join(HERE, "bcm4_read.py"), a.bcm4, "--ai"]
    if a.ent:
        cmd.append(a.ent)
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    sys.stdout.write(r.stdout)
    if r.stderr:
        sys.stderr.write(r.stderr)
    return r.returncode


def _diff_impl(a, other, cache_a):
    st, old_man, old_idx = _load(a)
    if not old_idx:
        return
    import tempfile
    with tempfile.TemporaryDirectory(prefix="bcm4_diff_") as td:
        C.build(other, cache_dir=td, verbose=False)
        new_idx = json.load(open(os.path.join(td, "index.json"), encoding="utf-8"))
        new_text = {x["id"]: open(os.path.join(td, x["file"]), encoding="utf-8").read()
                    for x in new_idx["items"]}
        new_t = json.load(open(os.path.join(td, "tables.json"), encoding="utf-8"))
    old_f = {(x["ent"], x["name"]): x for x in old_idx["items"]}
    new_f = {(x["ent"], x["name"]): x for x in new_idx["items"]}
    added = sorted(set(new_f) - set(old_f))
    removed = sorted(set(old_f) - set(new_f))
    changed = sorted(k for k in set(old_f) & set(new_f)
                     if _read_cached(cache_a, old_f[k]["file"]) != new_text[new_f[k]["id"]])
    print(f"# 对比 当前({old_man['built_at']}) vs {os.path.basename(other)}")
    print(f"新增函数 {len(added)} · 删除 {len(removed)} · 内容变化 {len(changed)}")
    for k in added[:30]:
        print(f"  + {k[0]}.{k[1]}")
    for k in removed[:30]:
        print(f"  - {k[0]}.{k[1]}")
    for k in changed[:40]:
        print(f"  ~ {k[0]}.{k[1]}  ({old_f[k]['lines']}行 → {new_f[k]['lines']}行)")
    old_t = json.load(open(os.path.join(cache_a, "tables.json"), encoding="utf-8"))
    diffs = [k for k in sorted(set(old_t) & set(new_t)) if old_t[k]["value"] != new_t[k]["value"]]
    if diffs:
        print(f"# 数据表变化 {len(diffs)} 项：{', '.join(diffs[:30])}")


def cmd_diff(a):
    _diff_impl(a, a.other, _cache(a))


def _verify_impl(a):
    checks = [
        ("结构校验", [sys.executable, os.path.join(HERE, "validate_bcm4.py"), a.bcm4]),
        ("连接完整性", ["node", os.path.join(HERE, "check_connections.js"), a.bcm4]),
        ("函数契约", [sys.executable, os.path.join(HERE, "verify_procedures.py"), a.bcm4]),
    ]
    rc_total = 0
    for label, cmd in checks:
        t0 = time.time()
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
            lines = [ln for ln in ((r.stdout or "") + (r.stderr or "")).splitlines() if ln.strip()]
            tail = [ln for ln in lines if re.search(r"(error|warn|problem|错误|告警|PASS|FAIL|通过|总数|共)", ln, re.I)][-3:]
            for ln in lines[-2:]:
                if ln not in tail:
                    tail.append(ln)
            print(f"== {label} (rc={r.returncode}, {time.time()-t0:.1f}s)")
            for ln in tail:
                print("   " + ln[:180])
            rc_total += r.returncode
        except Exception as e:
            print(f"== {label} 启动失败: {e}")
            rc_total += 1
    print(f"# 汇总：非零退出码 {rc_total}（请与该作品的历史基线对比，不恶化即可）")


def cmd_verify(a):
    _verify_impl(a)


def cmd_snapshot(a):
    dst_dir = a.backup_dir or os.path.join(os.path.dirname(os.path.abspath(a.bcm4)), "备份")
    os.makedirs(dst_dir, exist_ok=True)
    stem = os.path.splitext(os.path.basename(a.bcm4))[0]
    suffix = ("." + re.sub(r'[^\w\u4e00-\u9fff-]+', "_", a.note)) if a.note else ""
    dst = os.path.join(dst_dir, f"{stem}.bak.{time.strftime('%Y%m%d-%H%M%S')}{suffix}.bcm4")
    shutil.copy2(a.bcm4, dst)
    ok = C._sha256(a.bcm4) == C._sha256(dst)
    print(f"备份：{dst}")
    print(f"大小 {os.path.getsize(dst):,} B · 指纹校验 {'一致' if ok else '不一致!!'}")
    return 0 if ok else 1


def cmd_guard(a):
    print("== 1/3 四道校验 ==")
    _verify_impl(a)
    print("\n== 2/3 刷新逻辑缓存 ==")
    man = C.build(a.bcm4, _cache(a), force=True, watch=a.watch)
    print("当前常量快照：", json.dumps(dict(list(man["constants"].items())[:15]), ensure_ascii=False))
    if a.after:
        print("\n== 3/3 与改前备份对比 ==")
        _diff_impl(a, a.after, _cache(a))
    else:
        print("\n== 3/3 跳过差异对比（可加 --after <备份.bcm4>）==")


def main():
    ap = argparse.ArgumentParser(description="AI 代理读写 .bcm4 的统一入口")
    ap.add_argument("bcm4", help=".bcm4 作品路径")
    ap.add_argument("--cache", help="缓存目录（默认 tools4k4/out/ai_cache/<作品名>/）")
    ap.add_argument("--watch", help="重点标量变量名，逗号分隔（影响 orient 常量快照）")
    ap.add_argument("--auto-refresh", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)

    for c, fn in [("orient", cmd_orient), ("status", cmd_status), ("refresh", cmd_refresh),
                  ("index", cmd_index), ("fn", cmd_fn), ("roots", cmd_roots),
                  ("where", cmd_where), ("data", cmd_data), ("budget", cmd_budget),
                  ("dump", cmd_dump), ("diff", cmd_diff), ("verify", cmd_verify),
                  ("snapshot", cmd_snapshot), ("guard", cmd_guard)]:
        p = sub.add_parser(c)
        p.set_defaults(fn=fn)
        if c in ("orient", "index", "where", "data"):
            p.add_argument("--json", action="store_true")
        if c == "index":
            p.add_argument("--grade"); p.add_argument("--ent"); p.add_argument("--top", type=int)
            p.add_argument("--hot", action="store_true")
        if c == "fn":
            p.add_argument("name"); p.add_argument("--ent"); p.add_argument("--list", dest="list_mode", action="store_true")
        if c == "roots":
            p.add_argument("ent", nargs="?")
        if c == "where":
            p.add_argument("kw"); p.add_argument("--ent"); p.add_argument("--around", type=int, default=0)
            p.add_argument("--limit", type=int, default=40)
        if c == "data":
            p.add_argument("name"); p.add_argument("--head", type=int); p.add_argument("--tail", type=int)
            p.add_argument("--full", action="store_true")
        if c == "budget":
            p.add_argument("tokens", type=int); p.add_argument("kw", nargs="?")
        if c == "dump":
            p.add_argument("ent", nargs="?")
        if c == "diff":
            p.add_argument("other")
        if c == "snapshot":
            p.add_argument("--note"); p.add_argument("--backup-dir")
        if c == "guard":
            p.add_argument("--after"); p.add_argument("--backup-dir")

    for c in ("calls", "writes", "reads"):
        p = sub.add_parser(c); p.add_argument("name"); p.set_defaults(fn=_slow_path)
    for c in ("div", "nan"):
        p = sub.add_parser(c); p.set_defaults(fn=_slow_path)

    a = ap.parse_args()
    a.json = getattr(a, "json", False)
    a.watch = [x.strip() for x in a.watch.split(",") if x.strip()] if a.watch else None
    a.fn(a)


if __name__ == "__main__":
    try:
        main()
    except OSError as e:
        if getattr(e, "errno", None) in (22, 32):
            sys.exit(0)
        raise
