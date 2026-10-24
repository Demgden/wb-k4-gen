#!/usr/bin/env node
"use strict";
/**
 * bikeman_content.js — Tour de Bike → kitten4 (.bcm4) 的「纯内容构建」模块。
 * 设计文档见同目录 DESIGN.md（所有 VM 语义均有 kitten.js bundle 实证）。
 * 约定：调用方先 require bcm4gen + loadDefs，再把 K 传进来。
 */
module.exports.build = function (K) {
const A = require("./assets.js");

// ============================================================ 常量
const NB_COIN = 10;          // 金币槽位数
const NB_FOOD = 4;           // 食物槽位数
const NB_CLOUD = 6;          // 云朵数（3 层 x 2）
const NB_SAMPLE = 65;        // 地形渲染采样数（步长 20，逻辑 x -640..+640）
const WHEEL_SUB = 50;        // 轮碰撞细分（原版 50）
const HEAD_SUB = 11;         // 头碰撞盒每边采样（原版 krok+1=11）
// 原版弧度参数 -> VM 角度制（x57.29578）
const K004 = 0.2291831, K025 = 1.4323945, K002 = 0.1145916, K013 = 7.4484514,
      K003 = 1.7188734, K0025 = 0.1432395, K07 = 40.107046, K005 = 2.864789,
      K001 = 0.5729578, K025B = 14.323945, K015 = 0.8594367, K02 = 11.459156,
      K012 = 0.6875493, K007 = 4.0107046;
// 天空渐变带（顶部->底部，从原图采样）
const SKY_EARTH = ["#0F62C6", "#1667C8", "#1C6CC9", "#2372CA", "#2977CC", "#307CCD",
  "#3681CF", "#3C86D0", "#438BD1", "#4991D3", "#5096D4", "#5DA0D7"];
const SKY_MOON = ["#606060", "#5B5B5B", "#565656", "#515151", "#4D4D4D", "#474747",
  "#424242", "#3E3E3E", "#383838", "#343434", "#2F2F2F", "#252525"];
// 地形配色（草/土）
const TERRA = [
  ["#009A17", "#784800"],   // 图0 地球
  ["#A6A6A6", "#E8E8E8"],   // 图1 月球
  ["#3C3C3C", "#646464"],   // 图2 高速公路
  ["#F2DEA3", "#D2B464"],   // 图3 沙丘
];

// ============================================================ 基础助手
const N = K.N, V = K.V;
const S = (n, v) => K.setV(n, v);
const CH = (n, v) => K.chgV(n, v);
const LS = (l, i, v) => K.listSet(l, i, v);
const LG = (l, i) => K.listGet(l, i);
const rep = (t, body) => K.repeatN(t, body);
const add = K.add, sub = K.sub, mul = K.mul, div = K.div;
const eq = K.eq, gt = K.gt, lt = K.lt, gte = K.gte, lte = K.lte;
const and = K.and, or = K.or;
const neg = a => sub(N(0), a);
const absB = K.abs, sqrt = K.sqrt;
const roundB = a => K.round(a);
const floorB = a => K.B("math_round", { OP: "ROUNDDOWN" }, { NUM: a });
// kitten4 的取余积木类型名是 math_modulo（不是 Scratch 的 math_mod！未注册类型会让编辑器
// 建块抛异常 → ≥1000 块走异步加载、异常被 console.log 吞掉 → 工作区空白/积木不连接）
const modB = (a, b) => K.B("math_modulo", {}, { DIVIDEND: a, DIVISOR: b });
const sinD = num => ({ type: "math_trig", fields: { OP: "SIN" }, inputs: { NUM: num }, out: true });
const cosD = num => ({ type: "math_trig", fields: { OP: "COS" }, inputs: { NUM: num }, out: true });
const atanD = num => ({ type: "math_trig", fields: { OP: "ATAN" }, inputs: { NUM: num }, out: true });
const keyDown = key => ({ type: "check_key", fields: { key_event_type: "down", key: String(key) }, out: true });
const isNode = v => v && (v._lit || v.type);
const lit = v => isNode(v) ? v : N(v);
const T = s => ({ _lit: "text", type: "text", fields: { TEXT: s } });
const fillStyle = hex => K.B("set_fill_style", { color: hex });
const penColorHex = hex => K.B("self_set_pen_color", { color: hex });
const penSizeB = s => K.B("self_set_pen_size", {}, { size: N(s) });
const penPathStart = () => K.B("set_pen_path", { point: "start_point" });
const penPathEnd = () => K.B("set_pen_path", { point: "end_point" });
const setScale = s => K.B("set_scale", {}, { scale: lit(s) });
const pointT = deg => K.B("self_point_towards", {}, { degrees: lit(deg) });
const getTimer = () => ({ type: "get_timer", out: true });
const stampC = (x, y, text, size, align) =>
  K.B("stamp", { align: align || "center" }, { text: lit(text), size: N(size) });
const moveTo = K.moveTo;
const joinN = items => ({
  type: "text_join", fields: {},
  inputs: Object.fromEntries(items.map((it, i) => ["ADD" + i, it])),
  mutation: '<mutation xmlns="http://www.w3.org/1999/xhtml" items="' + items.length + '"></mutation>',
  out: true,
});
const round1 = x => div(roundB(mul(x, N(10))), N(10));
const round2 = x => div(roundB(mul(x, N(100))), N(100));
/** 填充多边形（自带首点 moveTo） */
const fillPoly = (hex, pts) => {
  const p0 = pts[0];
  return [fillStyle(hex), moveTo(p0[0], p0[1]), penPathStart(),
    ...pts.slice(1).map(p => moveTo(p[0], p[1])), penPathEnd()];
};
const fillRect = (hex, x1, y1, x2, y2) =>
  fillPoly(hex, [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]);
/** 描边折线 */
const strokePoly = (hex, pts, size) => [penColorHex(hex), penSizeB(size || 1), K.penUp(),
  moveTo(pts[0][0], pts[0][1]), K.penDown(),
  ...pts.slice(1).map(p => moveTo(p[0], p[1])), K.penUp()];
const strokeRect = (hex, x1, y1, x2, y2, size) =>
  strokePoly(hex, [[x1, y1], [x2, y1], [x2, y2], [x1, y2], [x1, y1]], size);

// ============================================================ 自定义函数机制（poorphy 范式）
const PROCS = {};
function param(name) { return { type: "procedures_2_parameter", fields: { param_name: name }, out: true }; }
function defParam(name) {
  return { type: "procedures_2_stable_parameter", fields: { param_name: name, param_default_value: "" }, out: true };
}
function retProc(valueExpr) {
  return { type: "procedures_2_return_value", fields: {}, inputs: { VALUE: valueExpr }, body: null, mutation: "" };
}
function defProc(name, params, body, startY) {
  const node = {
    type: "procedures_2_defnoreturn",
    fields: { NAME: name },
    inputs: {},
    body: { STACK: K.chain(...(body || [])) },
    mutation: "",
  };
  params.forEach((p, idx) => { node.inputs["PARAMS" + idx] = defParam(p); });
  const id = K.script(PEN, node, startY, false);
  PROCS[name] = { id, params };
  return id;
}
function call(name, args) {
  const node = { type: "procedures_2_callnoreturn", fields: { NAME: name }, inputs: {}, mutation: "" };
  (args || []).forEach((a, i) => { node.inputs["ARG" + i] = a; });
  return node;
}
function callV(name, args) {
  const node = { type: "procedures_2_callreturn", fields: { NAME: name }, inputs: {}, out: true, mutation: "" };
  (args || []).forEach((a, i) => { node.inputs["ARG" + i] = a; });
  return node;
}
const mathNumShadow = () => '<shadow xmlns="http://www.w3.org/1999/xhtml" type="math_number" id="'
  + K.nid() + '" visible="visible"><field constraints="-Infinity,Infinity,0," name="NUM">0</field></shadow>';
const defValShadow = () => '<shadow xmlns="http://www.w3.org/1999/xhtml" type="default_value" id="'
  + K.nid() + '" visible="visible"><field has_been_edited="false" name="TEXT">0</field></shadow>';
const esc = s => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const textShadow = txt => '<shadow xmlns="http://www.w3.org/1999/xhtml" type="text" id="'
  + K.nid() + '" visible="visible"><field name="TEXT">' + esc(txt) + '</field></shadow>';

/** 按键边缘触发：按下且上帧未按 → 执行 action；同时更新 上帧状态 */
function keyEdge(key, varName, action) {
  return K.ifChain([
    { cond: keyDown(key), body: [
        K.ifChain([{ cond: eq(V(varName), N(0)), body: action }]),
        S(varName, N(1)),
    ]},
    { cond: null, body: [ S(varName, N(0)) ] },
  ]);
}

// ============================================================ 场景 / 角色 / 造型
const BLANK = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==";
const bgStyle = K.defStyle("bg", BLANK);
K.defScene("背景", [bgStyle]);

// 画笔角色造型（顺序 = set_costume_by_index 的 1 基序号）
const ST_BLANK = K.defStyle("blank", BLANK);
const ST_TACHO = K.defStyle("tacho", A.TACHO);
const ST_CLOUD = K.defStyle("cloud", A.MRAK);
const ST_STAR = K.defStyle("star", A.STAR);
const ST_RIM = K.defStyle("rim", A.RIM);
const ST_COIN = K.defStyle("coin", A.COIN);
const ST_BIKE = [];
for (let b = 0; b < 3; b++)
  for (let f = 0; f < 14; f++)
    ST_BIKE.push(K.defStyle("bike" + b + "_" + f, A["BIKE" + b][f]));
const ST_FOOD = [K.defStyle("banana", A.BANANA), K.defStyle("bar", A.BAR), K.defStyle("chicken", A.CHICKEN)];
const ST_NEEDLE = K.defStyle("needle", A.NEEDLE);

// 角色（创建序 = z 从底到顶；VM 实证：update_actors_order 用 reverse 后的序号设 zIndex，
// 故 build() 的 group_order=reverse(创建序) 正好令「先创建=更底层」。
// 轮子必须在车架之下（原版 vykresli_kolo：先 blit 轮辋再 blit 车架）
const PEN = K.defActor("画笔", [ST_BLANK, ST_TACHO, ST_CLOUD, ST_STAR], { x: 0, y: 0, scale: 100, visible: true });
const WHEEL_R = K.defActor("后轮", [ST_RIM], { x: 0, y: 0, scale: 66.67, visible: true });
const WHEEL_F = K.defActor("前轮", [ST_RIM], { x: 0, y: 0, scale: 66.67, visible: true });
const FRAME = K.defActor("车架", ST_BIKE, { x: 0, y: 0, scale: 50.42, visible: true });
const COINS = [];
for (let i = 0; i < NB_COIN; i++) COINS.push(K.defActor("币" + i, [ST_COIN], { x: 0, y: 0, scale: 66.67, visible: true }));
const FOODS = [];
for (let i = 0; i < NB_FOOD; i++) FOODS.push(K.defActor("食" + i, ST_FOOD, { x: 0, y: 0, scale: 66.67, visible: true }));
const FOOD_IND = K.defActor("食指示", ST_FOOD, { x: 0, y: 0, scale: 66.67, visible: true });
const NEEDLE = K.defActor("指针", [ST_NEEDLE], { x: 0, y: 0, scale: 94.4, visible: true });

// 造型锚点（rotate_center）：生成后修补
function setAnchor(styleId, x, y) {
  const st = K.state.styles[styleId];
  st.rotate_center = { x, y };
  st.rotate_center_painter = { x, y };
  st.pivot = { x, y };
}
setAnchor(ST_CLOUD, 79, 44);      // 云 158x89 中心
setAnchor(ST_STAR, 29, 28);       // 星 59x56 中心
setAnchor(ST_RIM, 72, 72);        // 轮辋 144x144 中心
setAnchor(ST_COIN, 30, 30);       // 金币 60x60 中心
setAnchor(ST_NEEDLE, 0, 3);       // 指针 120x6 左中
setAnchor(ST_TACHO, 434, 418);    // 表盘 868x837 中心
ST_BIKE.forEach(sid => setAnchor(sid, 12, 240));   // 车架锚点=后轴
ST_FOOD.forEach((sid, i) => setAnchor(sid, [35, 60, 42][i], [43, 17, 27][i]));

// ============================================================ 音频
const SND_COIN = K.addAudio("coin", A.SND_COIN);
const SND_FLIP = K.addAudio("flip", A.SND_FLIP);
const SND_EAT = K.addAudio("jidlo_eat", A.SND_JIDLO_EAT);
const SND_DEAD = K.addAudio("smrt", A.SND_SMRT);
const SND_CLICK = K.addAudio("ui_click", A.SND_UI_CLICK);
const SND_START = K.addAudio("start", A.SND_START);

// ============================================================ 变量 / 列表
K.defVar("状态", 0);            // 0菜单 1游戏 2暂停 3结束
K.defVar("地图", 0);
K.defVar("选车", 0);
K.defVar("选食", 0);
K.defVar("金钱", 0);
K.defVar("本次金钱", 0);
K.defVar("SUS_F", 0); K.defVar("SUS_R", 0); K.defVar("DAMP_F", 0); K.defVar("DAMP_R", 0);
K.defVar("SLAP", 0); K.defVar("能耗", 0); K.defVar("重力", 0);
// 自行车（世界坐标 y 下；v=速度）
K.defVar("RAX", 0); K.defVar("RAY", 0); K.defVar("RAVX", 0); K.defVar("RAVY", 0);
K.defVar("FAX", 0); K.defVar("FAY", 0); K.defVar("FAVX", 0); K.defVar("FAVY", 0);
K.defVar("RWX", 0); K.defVar("RWY", 0); K.defVar("RWVX", 0); K.defVar("RWVY", 0);
K.defVar("FWX", 0); K.defVar("FWY", 0); K.defVar("FWVX", 0); K.defVar("FWVY", 0);
K.defVar("后触", 0); K.defVar("前触", 0);
K.defVar("动画", 0); K.defVar("能量", 0);
K.defVar("画角", 0); K.defVar("上帧角", 0); K.defVar("总旋转", 0);
K.defVar("前翻", 0); K.defVar("后翻", 0);
K.defVar("前连击", 0); K.defVar("后连击", 0);
K.defVar("前计时", 0); K.defVar("后计时", 0);
K.defVar("文本", ""); K.defVar("文本计时", 0);
K.defVar("速度", 0);
// 帧/时间/相机
K.defVar("dt", 0); K.defVar("新时间", 0); K.defVar("上帧时间", 0);
K.defVar("累加", 0); K.defVar("步数", 0); K.defVar("游戏时间", 0);
K.defVar("CAMX", 0); K.defVar("CAMY", 0); K.defVar("针角", 220);
// 生成器
K.defVar("最近币", 0); K.defVar("食物距离", 0); K.defVar("第几个食", 0);
K.defVar("指示距", 0); K.defVar("指示X", 0);
K.defVar("死亡因", "");
K.defVar("终距", 0); K.defVar("撞头", 0);
// 菜单文本暂存
K.defVar("车名", ""); K.defVar("车态", ""); K.defVar("食名", ""); K.defVar("食态", ""); K.defVar("图名", "");
// 按键边缘触发状态（keyEdge 的去抖变量，一项不多一项不少）
[37, 39, 38, 40, 188, 190, 49, 50, 13, 80, 82, 77].forEach(k => K.defVar("上" + k, 0));
// 物理步进 scratch
["iPH", "iIN", "样XPH", "样YPH", "距PH", "最距PH", "最点XPH", "最点YPH", "找到PH",
 "最距F", "最点XF", "最点YF", "找到F",
 "pdXPH", "pdYPH", "pLPH", "nxPH", "nyPH", "susXPH", "susYPH",
 "dXR", "dYR", "dLR", "dirXR", "dirYR", "relR", "dmpR", "dvXR", "dvYR",
 "dXF", "dYF", "dLF", "dirXF", "dirYF", "relF", "dmpF", "dvXF", "dvYF",
 "midXPH", "midYPH", "distPH", "kPH", "pfXPH", "pfYPH", "pfLPH",
 "atXPH", "atYPH", "atLPH", "ppXPH", "ppYPH", "forkXPH", "adxPH", "adyPH", "dAPH",
 "csPH", "snPH", "hdxPH", "hdyPH", "hxPH", "hyPH", "sPH", "tPH",
 "角1X", "角1Y", "角2X", "角2Y", "角3X", "角3Y", "角4X", "角4Y",
 "iCC", "cdPH", "cfPH", "iCS", "iCS2", "空槽CS", "远槽CS", "远XCS", "近食CS", "槽CS",
 "iFS", "新食XFS", "空槽FS", "远槽FS", "远XFS", "槽FS",
 "iFC", "frPH", "食能PH", "iNF"].forEach(n => K.defVar(n, 0));
// 采样/渲染 scratch
["iTR", "样XTR", "样YTR", "dYTR", "LTR", "iTE", "iTD", "iTO", "iCL", "clP", "clX", "clY",
 "牌LX", "牌LY", "牌X", "牌Y", "时总", "时分", "时秒"].forEach(n => K.defVar(n, 0));

// 列表
["表Y", "偏X", "偏Y"].forEach(n => K.defList(n));            // 65
["币X", "币Y", "币活"].forEach(n => K.defList(n));            // 10
["食X", "食Y", "食活", "食型"].forEach(n => K.defList(n));    // 4
["云X", "云Y", "云大", "云视"].forEach(n => K.defList(n));    // 6
K.defList("记录");                                             // 4
["车解锁", "食解锁", "车速", "耐久", "车价", "食价", "食能"].forEach(n => K.defList(n)); // 3

// ============================================================ 地形函数（角度制）
// 原版弧度参数已 x57.29578 换算为 VM 角度制；SIN/COS 结果 2 位小数由 VM 舍入
function terrainExpr(which) {
  const IX = div(param("x"), N(10));
  const OB = add(N(1), div(param("x"), N(10000)));
  const s = (k, amp) => mul(sinD(mul(IX, N(k))), amp);
  if (which === 1) {
    // 月球
    return add(add(add(add(
      s(K002, mul(N(200), OB)),
      mul(sinD(add(mul(IX, N(K005)), cosD(mul(IX, N(K001))))), mul(N(50), OB))),
      mul(sinD(add(mul(IX, N(K025B)), cosD(mul(IX, N(K003))))), add(N(4), OB))),
      mul(sinD(mul(IX, N(K015))), N(20))),
      mul(cosD(mul(IX, N(K02))), N(10)));
  }
  if (which === 2) {
    // 高速公路
    return add(add(add(add(
      s(K002, mul(N(1000), OB)),
      mul(sinD(mul(IX, N(K005))), mul(N(50), OB))),
      mul(sinD(mul(IX, N(K025B))), add(N(4), OB))),
      mul(sinD(mul(IX, N(K015))), N(20))),
      mul(cosD(mul(IX, N(K02))), N(10)));
  }
  if (which === 3) {
    // 沙丘
    return add(s(K012, mul(N(400), OB)), s(K007, mul(N(150), OB)));
  }
  // 图0 地球山丘
  return add(add(add(add(
    s(K004, mul(N(120), OB)),
    mul(sinD(add(mul(IX, N(K025)), cosD(mul(IX, N(K002))))), mul(N(60), OB))),
    mul(sinD(add(mul(IX, N(K013)), cosD(mul(IX, N(K003))))), add(N(18), mul(OB, N(5))))),
    sinD(mul(IX, N(K0025)))),
    mul(cosD(mul(IX, N(K07))), N(2)));
}
defProc("地形", ["x"], [
  K.ifChain([
    { cond: eq(V("地图"), N(1)), body: [ retProc(terrainExpr(1)) ] },
    { cond: eq(V("地图"), N(2)), body: [ retProc(terrainExpr(2)) ] },
    { cond: eq(V("地图"), N(3)), body: [ retProc(terrainExpr(3)) ] },
    { cond: null, body: [ retProc(terrainExpr(0)) ] },
  ]),
], 60);

// ============================================================ 角度计算（atan2 度）→ 画角
defProc("算角", [], [
  S("adxPH", sub(V("FAX"), V("RAX"))),
  S("adyPH", sub(V("FAY"), V("RAY"))),
  K.ifChain([
    { cond: eq(V("adxPH"), N(0)), body: [
      K.ifChain([
        { cond: gt(V("adyPH"), N(0)), body: [ S("画角", N(90)) ] },
        { cond: lt(V("adyPH"), N(0)), body: [ S("画角", N(-90)) ] },
        { cond: null, body: [ S("画角", N(0)) ] },
      ]),
    ]},
    { cond: null, body: [
      S("画角", atanD(div(V("adyPH"), V("adxPH")))),
      K.ifChain([
        { cond: lt(V("adxPH"), N(0)), body: [
          K.ifChain([
            { cond: gte(V("adyPH"), N(0)), body: [ CH("画角", N(180)) ] },
            { cond: null, body: [ CH("画角", N(-180)) ] },
          ]),
        ]},
      ]),
    ]},
  ]),
], 200);

// ============================================================ 悬挂阻尼（damp_relative_speed）
function dampRelative(x1, y1, vx1, vy1, x2, y2, vx2, vy2, k, sfx) {
  return [
    S("dX" + sfx, sub(V(x1), V(x2))),
    S("dY" + sfx, sub(V(y1), V(y2))),
    K.ifChain([
      { cond: and(eq(V("dX" + sfx), N(0)), eq(V("dY" + sfx), N(0))), body: [] },
      { cond: null, body: [
        S("dL" + sfx, sqrt(add(mul(V("dX" + sfx), V("dX" + sfx)), mul(V("dY" + sfx), V("dY" + sfx))))),
        S("dirX" + sfx, div(V("dX" + sfx), V("dL" + sfx))),
        S("dirY" + sfx, div(V("dY" + sfx), V("dL" + sfx))),
        S("rel" + sfx, add(mul(sub(V(vx1), V(vx2)), V("dirX" + sfx)),
                           mul(sub(V(vy1), V(vy2)), V("dirY" + sfx)))),
        S("dmp" + sfx, mul(V("rel" + sfx), sub(N(1), V(k)))),
        S("dvX" + sfx, mul(V("dirX" + sfx), V("dmp" + sfx))),
        S("dvY" + sfx, mul(V("dirY" + sfx), V("dmp" + sfx))),
        S(vx1, sub(V(vx1), mul(V("dvX" + sfx), N("0.5")))),
        S(vy1, sub(V(vy1), mul(V("dvY" + sfx), N("0.5")))),
        S(vx2, add(V(vx2), mul(V("dvX" + sfx), N("0.5")))),
        S(vy2, add(V(vy2), mul(V("dvY" + sfx), N("0.5")))),
      ]},
    ]),
  ];
}

// ============================================================ 轮碰撞（输出 找到PH/最点XPH/最点YPH/最距PH 或 F 后缀）
function wheelCollision(wx, wy, sfx) {
  const out = [
    S("最距" + sfx, N(40)),
    S("最点X" + sfx, N(0)), S("最点Y" + sfx, N(0)), S("找到" + sfx, N(0)),
    S("iPH", N(0)),
  ];
  out.push(rep(N(WHEEL_SUB), [
    CH("iPH", N(1)),
    S("样XPH", add(sub(V(wx), N(40)), mul(V("iPH"), N("1.6326530612244898")))),
    S("样YPH", callV("地形", [V("样XPH")])),
    S("距PH", sqrt(add(mul(sub(V("样XPH"), V(wx)), sub(V("样XPH"), V(wx))),
                       mul(sub(V("样YPH"), V(wy)), sub(V("样YPH"), V(wy)))))),
    K.ifChain([{ cond: lt(V("距PH"), V("最距" + sfx)), body: [
      S("最距" + sfx, V("距PH")), S("最点X" + sfx, V("样XPH")), S("最点Y" + sfx, V("样YPH")),
      S("找到" + sfx, N(1)),
    ]}]),
  ]));
  return out;
}

// ============================================================ 物理步进（严格按 fyzika.py）
defProc("物理步进", [], [
  // ---- 1. 重力 ----
  CH("RAVY", V("重力")), CH("FAVY", V("重力")), CH("RWVY", V("重力")), CH("FWVY", V("重力")),
  // ---- 2. 后悬挂 ----
  S("susXPH", mul(sub(V("RAX"), V("RWX")), V("SUS_R"))),
  S("susYPH", mul(sub(V("RAY"), V("RWY")), V("SUS_R"))),
  CH("RWX", V("susXPH")), CH("RWY", V("susYPH")),
  CH("RAX", neg(V("susXPH"))), CH("RAY", neg(V("susYPH"))),
  ...dampRelative("RWX", "RWY", "RWVX", "RWVY", "RAX", "RAY", "RAVX", "RAVY", "DAMP_R", "R"),
  // ---- 3. 前悬挂 ----
  S("susXPH", mul(sub(V("FAX"), V("FWX")), V("SUS_F"))),
  S("susYPH", mul(sub(V("FAY"), V("FWY")), V("SUS_F"))),
  CH("FWX", V("susXPH")), CH("FWY", V("susYPH")),
  CH("FAX", neg(V("susXPH"))), CH("FAY", neg(V("susYPH"))),
  ...dampRelative("FWX", "FWY", "FWVX", "FWVY", "FAX", "FAY", "FAVX", "FAVY", "DAMP_F", "F"),
  // ---- 4. 车架等长约束 ----
  S("midXPH", div(add(V("RAX"), V("FAX")), N(2))),
  S("midYPH", div(add(V("RAY"), V("FAY")), N(2))),
  S("distPH", sqrt(add(mul(sub(V("FAX"), V("RAX")), sub(V("FAX"), V("RAX"))),
                       mul(sub(V("FAY"), V("RAY")), sub(V("FAY"), V("RAY")))))),
  S("kPH", div(N(120), V("distPH"))),
  S("nxPH", add(V("midXPH"), mul(sub(V("RAX"), V("midXPH")), V("kPH")))),
  S("nyPH", add(V("midYPH"), mul(sub(V("RAY"), V("midYPH")), V("kPH")))),
  CH("RAVX", sub(V("nxPH"), V("RAX"))), CH("RAVY", sub(V("nyPH"), V("RAY"))),
  S("RAX", V("nxPH")), S("RAY", V("nyPH")),
  S("nxPH", add(V("midXPH"), mul(sub(V("FAX"), V("midXPH")), V("kPH")))),
  S("nyPH", add(V("midYPH"), mul(sub(V("FAY"), V("midYPH")), V("kPH")))),
  CH("FAVX", sub(V("nxPH"), V("FAX"))), CH("FAVY", sub(V("nyPH"), V("FAY"))),
  S("FAX", V("nxPH")), S("FAY", V("nyPH")),
  // ---- 5. 后轮碰撞（写 PH 后缀 scratch）----
  S("后触", N(0)),
  ...wheelCollision("RWX", "RWY", "PH"),
  K.ifChain([{ cond: eq(V("找到PH"), N(1)), body: [
    S("后触", N(1)),
    S("pdXPH", sub(V("RWX"), V("最点XPH"))),
    S("pdYPH", sub(V("RWY"), V("最点YPH"))),
    S("pLPH", sqrt(add(mul(V("pdXPH"), V("pdXPH")), mul(V("pdYPH"), V("pdYPH"))))),
    S("nxPH", add(V("RWX"), mul(div(V("pdXPH"), V("pLPH")), sub(N(40), V("最距PH"))))),
    S("nyPH", add(V("RWY"), mul(div(V("pdYPH"), V("pLPH")), sub(N(40), V("最距PH"))))),
    CH("RWVX", sub(V("nxPH"), V("RWX"))), CH("RWVY", sub(V("nyPH"), V("RWY"))),
    S("RWX", V("nxPH")), S("RWY", V("nyPH")),
    // 踩踏（触地且能量>0）
    K.ifChain([{ cond: gt(V("能量"), N(0)), body: [
      K.ifChain([{ cond: keyDown(65), body: [
        CH("动画", N("-0.5")),
        K.ifChain([{ cond: lt(V("动画"), N(0)), body: [ S("动画", N(12)) ] }]),
        S("pfXPH", sub(V("RAX"), V("FAX"))), S("pfYPH", sub(V("RAY"), V("FAY"))),
        S("pfLPH", sqrt(add(mul(V("pfXPH"), V("pfXPH")), mul(V("pfYPH"), V("pfYPH"))))),
        CH("RWX", mul(div(V("pfXPH"), V("pfLPH")), V("SLAP"))),
        CH("RWY", mul(div(V("pfYPH"), V("pfLPH")), V("SLAP"))),
      ]}]),
      K.ifChain([{ cond: keyDown(68), body: [
        CH("动画", N("0.5")),
        K.ifChain([{ cond: gte(V("动画"), N(13)), body: [ S("动画", N(0)) ] }]),
        S("pfXPH", sub(V("FAX"), V("RAX"))), S("pfYPH", sub(V("FAY"), V("RAY"))),
        S("pfLPH", sqrt(add(mul(V("pfXPH"), V("pfXPH")), mul(V("pfYPH"), V("pfYPH"))))),
        CH("RWX", mul(div(V("pfXPH"), V("pfLPH")), V("SLAP"))),
        CH("RWY", mul(div(V("pfYPH"), V("pfLPH")), V("SLAP"))),
      ]}]),
    ]}]),
  ]}]),
  // ---- 6. 空中扭矩 ----
  K.ifChain([{ cond: keyDown(65), body: [
    K.ifChain([{ cond: gt(V("能量"), N(0)), body: [
      CH("动画", N("-0.5")),
      K.ifChain([{ cond: lt(V("动画"), N(0)), body: [ S("动画", N(12)) ] }]),
    ]}]),
    S("atXPH", sub(V("RAX"), V("FAX"))), S("atYPH", sub(V("RAY"), V("FAY"))),
    S("atLPH", sqrt(add(mul(V("atXPH"), V("atXPH")), mul(V("atYPH"), V("atYPH"))))),
    S("atXPH", div(V("atXPH"), V("atLPH"))), S("atYPH", div(V("atYPH"), V("atLPH"))),
    K.ifChain([
      { cond: eq(V("atXPH"), N(0)), body: [ S("ppXPH", N(0)), S("ppYPH", N(1)) ] },
      { cond: null, body: [ S("ppXPH", V("atYPH")), S("ppYPH", neg(V("atXPH"))) ] },
    ]),
    CH("FAX", mul(V("ppXPH"), N("0.2"))), CH("FAY", mul(V("ppYPH"), N("0.2"))),
    CH("RAX", neg(mul(V("ppXPH"), N("0.2")))), CH("RAY", neg(mul(V("ppYPH"), N("0.2")))),
  ]}]),
  K.ifChain([{ cond: keyDown(68), body: [
    K.ifChain([{ cond: gt(V("能量"), N(0)), body: [
      CH("动画", N("0.5")),
      K.ifChain([{ cond: gte(V("动画"), N(13)), body: [ S("动画", N(0)) ] }]),
    ]}]),
    S("atXPH", sub(V("RAX"), V("FAX"))), S("atYPH", sub(V("RAY"), V("FAY"))),
    S("atLPH", sqrt(add(mul(V("atXPH"), V("atXPH")), mul(V("atYPH"), V("atYPH"))))),
    S("atXPH", div(V("atXPH"), V("atLPH"))), S("atYPH", div(V("atYPH"), V("atLPH"))),
    K.ifChain([
      { cond: eq(V("atXPH"), N(0)), body: [ S("ppXPH", N(0)), S("ppYPH", N(1)) ] },
      { cond: null, body: [ S("ppXPH", V("atYPH")), S("ppYPH", neg(V("atXPH"))) ] },
    ]),
    CH("FAX", neg(mul(V("ppXPH"), N("0.2")))), CH("FAY", neg(mul(V("ppYPH"), N("0.2")))),
    CH("RAX", mul(V("ppXPH"), N("0.2"))), CH("RAY", mul(V("ppYPH"), N("0.2"))),
  ]}]),
  // ---- 7. 前轮碰撞 ----
  S("前触", N(0)),
  ...wheelCollision("FWX", "FWY", "F"),
  K.ifChain([{ cond: eq(V("找到F"), N(1)), body: [
    S("前触", N(1)),
    S("pdXPH", sub(V("FWX"), V("最点XF"))),
    S("pdYPH", sub(V("FWY"), V("最点YF"))),
    S("pLPH", sqrt(add(mul(V("pdXPH"), V("pdXPH")), mul(V("pdYPH"), V("pdYPH"))))),
    S("nxPH", add(V("FWX"), mul(div(V("pdXPH"), V("pLPH")), sub(N(40), V("最距F"))))),
    S("nyPH", add(V("FWY"), mul(div(V("pdYPH"), V("pLPH")), sub(N(40), V("最距F"))))),
    CH("FWVX", sub(V("nxPH"), V("FWX"))), CH("FWVY", sub(V("nyPH"), V("FWY"))),
    S("FWX", V("nxPH")), S("FWY", V("nyPH")),
  ]}]),
  // ---- 8. 叉约束（原版 quirk：x 取中点，y 不变，速度不变）----
  S("forkXPH", div(add(V("RAX"), V("RWX")), N(2))),
  S("RAX", V("forkXPH")), S("RWX", V("forkXPH")),
  S("forkXPH", div(add(V("FAX"), V("FWX")), N(2))),
  S("FAX", V("forkXPH")), S("FWX", V("forkXPH")),
  // ---- 9. Verlet tick ----
  CH("RAX", V("RAVX")), CH("RAY", V("RAVY")),
  CH("FAX", V("FAVX")), CH("FAY", V("FAVY")),
  CH("RWX", V("RWVX")), CH("RWY", V("RWVY")),
  CH("FWX", V("FWVX")), CH("FWY", V("FWVY")),
  // ---- 10. 显示速度 ----
  S("速度", mul(absB(V("RWVX")), N("0.03"))),
  // ---- 11. 空翻累积 ----
  call("算角", []),
  S("dAPH", sub(V("画角"), V("上帧角"))),
  K.ifChain([
    { cond: gt(V("dAPH"), N(180)), body: [ CH("dAPH", N(-360)) ] },
    { cond: lt(V("dAPH"), N(-180)), body: [ CH("dAPH", N(360)) ] },
  ]),
  K.ifChain([
    { cond: and(eq(V("后触"), N(0)), eq(V("前触"), N(0))), body: [
      CH("总旋转", V("dAPH")),
      K.ifChain([
        { cond: gt(V("总旋转"), N(270)), body: [ S("前翻", N(1)), S("总旋转", N(0)) ] },
        { cond: lt(V("总旋转"), N(-270)), body: [ S("后翻", N(1)), S("总旋转", N(0)) ] },
      ]),
    ]},
    { cond: null, body: [ S("总旋转", N(0)) ] },
  ]),
  S("上帧角", V("画角")),
  // ---- 12. 能量衰减 ----
  CH("能量", neg(V("能耗"))),
  // ---- 13. 翻转奖励 ----
  K.ifChain([{ cond: eq(V("后翻"), N(1)), body: [
    S("后翻", N(0)),
    K.ifChain([
      { cond: gt(V("后计时"), N(0)), body: [ CH("后连击", N(1)) ] },
      { cond: null, body: [ S("后连击", N(1)) ] },
    ]),
    S("后计时", N(2)),
    K.play(SND_FLIP),
    CH("金钱", mul(V("后连击"), N(5))),
    CH("本次金钱", mul(V("后连击"), N(5))),
    K.ifChain([
      { cond: eq(V("后连击"), N(1)), body: [ S("文本", T("Backflip! +5$")) ] },
      { cond: eq(V("后连击"), N(2)), body: [ S("文本", T("Double Backflip! +10$")) ] },
      { cond: eq(V("后连击"), N(3)), body: [ S("文本", T("Triple Backflip! +15$")) ] },
      { cond: null, body: [ S("文本", joinN([roundB(V("后连击")), T("x Backflip! +"), mul(V("后连击"), N(5)), T("$")])) ] },
    ]),
    S("文本计时", N(2)),
  ]}]),
  K.ifChain([{ cond: eq(V("前翻"), N(1)), body: [
    S("前翻", N(0)),
    K.ifChain([
      { cond: gt(V("前计时"), N(0)), body: [ CH("前连击", N(1)) ] },
      { cond: null, body: [ S("前连击", N(1)) ] },
    ]),
    S("前计时", N(2)),
    K.play(SND_FLIP),
    CH("金钱", mul(V("前连击"), N(5))),
    CH("本次金钱", mul(V("前连击"), N(5))),
    K.ifChain([
      { cond: eq(V("前连击"), N(1)), body: [ S("文本", T("Frontflip! +5$")) ] },
      { cond: eq(V("前连击"), N(2)), body: [ S("文本", T("Double Frontflip! +10$")) ] },
      { cond: eq(V("前连击"), N(3)), body: [ S("文本", T("Triple Frontflip! +15$")) ] },
      { cond: null, body: [ S("文本", joinN([roundB(V("前连击")), T("x Frontflip! +"), mul(V("前连击"), N(5)), T("$")])) ] },
    ]),
    S("文本计时", N(2)),
  ]}]),
  // ---- 14. 计时器 ----
  K.ifChain([
    { cond: gt(V("后计时"), N(0)), body: [ CH("后计时", N("-0.016666666666666666")) ] },
    { cond: null, body: [ S("后连击", N(0)) ] },
  ]),
  K.ifChain([
    { cond: gt(V("前计时"), N(0)), body: [ CH("前计时", N("-0.016666666666666666")) ] },
    { cond: null, body: [ S("前连击", N(0)) ] },
  ]),
  K.ifChain([
    { cond: gt(V("文本计时"), N(0)), body: [ CH("文本计时", N("-0.016666666666666666")) ] },
  ]),
  // ---- 15. 金币生成（while RAX+1280 >= 最近币+500）----
  rep(N(4), [
    K.ifChain([{ cond: gte(add(V("RAX"), N(1280)), add(V("最近币"), N(500))), body: [
      CH("最近币", N(500)),
      // 距食物 50 内不生成
      S("近食CS", N(0)),
      S("iCS2", N(0)),
      rep(N(NB_FOOD), [
        CH("iCS2", N(1)),
        K.ifChain([{ cond: and(eq(LG("食活", V("iCS2")), N(1)),
                              lt(absB(sub(V("最近币"), LG("食X", V("iCS2")))), N(50))), body: [
          S("近食CS", N(1)),
        ]}]),
      ]),
      K.ifChain([{ cond: eq(V("近食CS"), N(0)), body: [
        // 找空槽 / 否则复用最靠后槽
        S("空槽CS", N(0)), S("远槽CS", N(0)), S("远XCS", N(999999999)),
        S("iCS", N(0)),
        rep(N(NB_COIN), [
          CH("iCS", N(1)),
          K.ifChain([{ cond: and(eq(V("空槽CS"), N(0)), eq(LG("币活", V("iCS")), N(0))), body: [
            S("空槽CS", V("iCS")),
          ]}]),
          K.ifChain([{ cond: and(eq(LG("币活", V("iCS")), N(1)), lt(LG("币X", V("iCS")), V("远XCS"))), body: [
            S("远XCS", LG("币X", V("iCS"))), S("远槽CS", V("iCS")),
          ]}]),
        ]),
        K.ifChain([
          { cond: gt(V("空槽CS"), N(0)), body: [ S("槽CS", V("空槽CS")) ] },
          { cond: null, body: [ S("槽CS", V("远槽CS")) ] },
        ]),
        K.ifChain([{ cond: gt(V("槽CS"), N(0)), body: [
          LS("币活", V("槽CS"), N(1)),
          LS("币X", V("槽CS"), V("最近币")),
          LS("币Y", V("槽CS"), sub(callV("地形", [V("最近币")]),
                                   add(N(100), modB(mul(V("最近币"), N(7)), N(151))))),
        ]}]),
      ]}]),
    ]}]),
  ]),
  // ---- 16. 金币采集 ----
  S("iCC", N(0)),
  rep(N(NB_COIN), [
    CH("iCC", N(1)),
    K.ifChain([{ cond: eq(LG("币活", V("iCC")), N(1)), body: [
      K.ifChain([{ cond: lt(absB(sub(LG("币X", V("iCC")), V("RAX"))), N(400)), body: [
        S("cdPH", sqrt(add(mul(sub(LG("币X", V("iCC")), V("RWX")), sub(LG("币X", V("iCC")), V("RWX"))),
                           mul(sub(LG("币Y", V("iCC")), V("RWY")), sub(LG("币Y", V("iCC")), V("RWY")))))),
        S("cfPH", sqrt(add(mul(sub(LG("币X", V("iCC")), V("FWX")), sub(LG("币X", V("iCC")), V("FWX"))),
                           mul(sub(LG("币Y", V("iCC")), V("FWY")), sub(LG("币Y", V("iCC")), V("FWY")))))),
        K.ifChain([{ cond: or(lt(V("cdPH"), N(60)), lt(V("cfPH"), N(60))), body: [
          LS("币活", V("iCC"), N(0)),
          CH("金钱", N(1)), CH("本次金钱", N(1)),
          K.play(SND_COIN),
        ]}]),
      ]}]),
    ]}]),
  ]),
  // ---- 17. 食物采集 ----
  S("iFC", N(0)),
  rep(N(NB_FOOD), [
    CH("iFC", N(1)),
    K.ifChain([{ cond: eq(LG("食活", V("iFC")), N(1)), body: [
      K.ifChain([{ cond: lt(absB(sub(LG("食X", V("iFC")), V("RAX"))), N(400)), body: [
        K.ifChain([
          { cond: eq(LG("食型", V("iFC")), N(1)), body: [ S("frPH", N(29)) ] },
          { cond: eq(LG("食型", V("iFC")), N(2)), body: [ S("frPH", N(25)) ] },
          { cond: null, body: [ S("frPH", N(28)) ] },
        ]),
        S("cdPH", sqrt(add(mul(sub(LG("食X", V("iFC")), V("RWX")), sub(LG("食X", V("iFC")), V("RWX"))),
                           mul(sub(LG("食Y", V("iFC")), V("RWY")), sub(LG("食Y", V("iFC")), V("RWY")))))),
        S("cfPH", sqrt(add(mul(sub(LG("食X", V("iFC")), V("FWX")), sub(LG("食X", V("iFC")), V("FWX"))),
                           mul(sub(LG("食Y", V("iFC")), V("FWY")), sub(LG("食Y", V("iFC")), V("FWY")))))),
        K.ifChain([{ cond: or(lt(V("cdPH"), add(N(40), V("frPH"))), lt(V("cfPH"), add(N(40), V("frPH")))), body: [
          LS("食活", V("iFC"), N(0)),
          K.ifChain([
            { cond: eq(LG("食型", V("iFC")), N(1)), body: [ S("食能PH", N(30)) ] },
            { cond: eq(LG("食型", V("iFC")), N(2)), body: [ S("食能PH", N(50)) ] },
            { cond: null, body: [ S("食能PH", N(100)) ] },
          ]),
          K.ifChain([
            { cond: gt(add(V("能量"), V("食能PH")), N(100)), body: [ S("能量", N(100)) ] },
            { cond: null, body: [ CH("能量", V("食能PH")) ] },
          ]),
          K.play(SND_EAT),
        ]}]),
      ]}]),
    ]}]),
  ]),
  // ---- 18. 食物生成 ----
  K.ifChain([{ cond: gt(V("RAX"), V("食物距离")), body: [
    CH("第几个食", N(1)),
    CH("食物距离", mul(N(200), V("第几个食"))),
    S("新食XFS", add(V("RAX"), V("食物距离"))),
    S("空槽FS", N(0)), S("远槽FS", N(0)), S("远XFS", N(999999999)),
    S("iFS", N(0)),
    rep(N(NB_FOOD), [
      CH("iFS", N(1)),
      K.ifChain([{ cond: and(eq(V("空槽FS"), N(0)), eq(LG("食活", V("iFS")), N(0))), body: [
        S("空槽FS", V("iFS")),
      ]}]),
      K.ifChain([{ cond: and(eq(LG("食活", V("iFS")), N(1)), lt(LG("食X", V("iFS")), V("远XFS"))), body: [
        S("远XFS", LG("食X", V("iFS"))), S("远槽FS", V("iFS")),
      ]}]),
    ]),
    K.ifChain([
      { cond: gt(V("空槽FS"), N(0)), body: [ S("槽FS", V("空槽FS")) ] },
      { cond: null, body: [ S("槽FS", V("远槽FS")) ] },
    ]),
    K.ifChain([{ cond: gt(V("槽FS"), N(0)), body: [
      LS("食活", V("槽FS"), N(1)),
      LS("食X", V("槽FS"), V("新食XFS")),
      LS("食Y", V("槽FS"), sub(callV("地形", [V("新食XFS")]), N(150))),
      LS("食型", V("槽FS"), add(V("选食"), N(1))),
    ]}]),
  ]}]),
  // ---- 19. 死亡：能量 ----
  K.ifChain([{ cond: lt(V("能量"), N(-10)), body: [ call("死亡", [N(1)]) ] }]),
  // ---- 20. 死亡：头部撞地 ----
  S("撞头", N(0)),
  S("csPH", cosD(V("画角"))),
  S("snPH", sinD(V("画角"))),
  // 四角（offset 78.6555,-114.9576，尺寸 28.2353，绕后轴旋转）
  S("hdxPH", N("78.6555")), S("hdyPH", N("-114.9576")),
  S("角1X", add(V("RAX"), sub(mul(V("hdxPH"), V("csPH")), mul(V("hdyPH"), V("snPH"))))),
  S("角1Y", add(V("RAY"), add(mul(V("hdxPH"), V("snPH")), mul(V("hdyPH"), V("csPH"))))),
  S("hdxPH", add(N("78.6555"), N("28.2353"))),
  S("角2X", add(V("RAX"), sub(mul(V("hdxPH"), V("csPH")), mul(V("hdyPH"), V("snPH"))))),
  S("角2Y", add(V("RAY"), add(mul(V("hdxPH"), V("snPH")), mul(V("hdyPH"), V("csPH"))))),
  S("hdyPH", add(N("-114.9576"), N("28.2353"))),
  S("角3X", add(V("RAX"), sub(mul(V("hdxPH"), V("csPH")), mul(V("hdyPH"), V("snPH"))))),
  S("角3Y", add(V("RAY"), add(mul(V("hdxPH"), V("snPH")), mul(V("hdyPH"), V("csPH"))))),
  S("hdxPH", N("78.6555")),
  S("角4X", add(V("RAX"), sub(mul(V("hdxPH"), V("csPH")), mul(V("hdyPH"), V("snPH"))))),
  S("角4Y", add(V("RAY"), add(mul(V("hdxPH"), V("snPH")), mul(V("hdyPH"), V("csPH"))))),
  // 4 条边 x 11 采样（t=0.0~1.0 含两端，镜像原版 hra.py：for s in range(krok+1): t=s/krok；
  // sPH 必须每边重置——它是全局变量，会被轮碰撞循环累加污染）
  ...[["角1X", "角1Y", "角2X", "角2Y"], ["角2X", "角2Y", "角3X", "角3Y"],
      ["角3X", "角3Y", "角4X", "角4Y"], ["角4X", "角4Y", "角1X", "角1Y"]].flatMap(e => [
    S("sPH", N(0)),
    rep(N(HEAD_SUB), [
      S("tPH", div(V("sPH"), N(10))),
      CH("sPH", N(1)),
      S("hxPH", add(V(e[0]), mul(sub(V(e[2]), V(e[0])), V("tPH")))),
      S("hyPH", add(V(e[1]), mul(sub(V(e[3]), V(e[1])), V("tPH")))),
      K.ifChain([{ cond: and(eq(V("撞头"), N(0)), gt(V("hyPH"), callV("地形", [V("hxPH")]))), body: [
        S("撞头", N(1)),
      ]}]),
    ]),
  ]),
  K.ifChain([{ cond: eq(V("撞头"), N(1)), body: [ call("死亡", [N(2)]) ] }]),
], 340);

// ============================================================ 死亡
defProc("死亡", ["因"], [
  S("状态", N(3)),
  K.ifChain([
    { cond: eq(param("因"), N(1)), body: [ S("死亡因", T("Out of energy!")) ] },
    { cond: null, body: [ S("死亡因", T("Skull cracked!")) ] },
  ]),
  K.play(SND_DEAD),
  S("终距", round2(div(V("RAX"), N(1000)))),
  K.ifChain([{ cond: gt(V("终距"), LG("记录", add(V("地图"), N(1)))), body: [
    LS("记录", add(V("地图"), N(1)), V("终距")),
  ]}]),
], 540);

// ============================================================ 回菜单
defProc("回菜单", [], [
  S("状态", N(0)),
  S("CAMX", N(0)), S("CAMY", N(-400)),
  S("指示距", N(0)),
  S("iIN", N(0)),
  rep(N(NB_COIN), [ CH("iIN", N(1)), LS("币活", V("iIN"), N(0)) ]),
], 640);

// ============================================================ 初始化菜单
defProc("初始化菜单", [], [
  S("状态", N(0)),
  S("地图", N(0)), S("选车", N(0)), S("选食", N(0)),
  S("金钱", N(0)), S("本次金钱", N(0)),
  S("CAMX", N(0)), S("CAMY", N(-400)),
  S("上帧时间", getTimer()),
  S("累加", N(0)), S("游戏时间", N(0)),
  S("针角", N(220)),
  // 列表预填充（kitten4 列表 1 基；越界 replace 静默 → 必须先 append）
  rep(N(NB_SAMPLE), [ K.listAdd("表Y", N(0)) ]),
  rep(N(NB_SAMPLE), [ K.listAdd("偏X", N(0)) ]),
  rep(N(NB_SAMPLE), [ K.listAdd("偏Y", N(0)) ]),
  rep(N(NB_COIN), [ K.listAdd("币X", N(0)), K.listAdd("币Y", N(0)), K.listAdd("币活", N(0)) ]),
  rep(N(NB_FOOD), [ K.listAdd("食X", N(0)), K.listAdd("食Y", N(0)), K.listAdd("食活", N(0)), K.listAdd("食型", N(0)) ]),
  // 云：3 层 x 2 朵，视差 0.15/0.35/0.55
  ...[0.15, 0.15, 0.35, 0.35, 0.55, 0.55].flatMap((p, i) => [
    K.listAdd("云X", N([300, 1500, 600, 1800, 2700, 3400][i])),
    K.listAdd("云Y", N([-75, -75, -65, -65, -55, -55][i])),
    K.listAdd("云大", N([0.75, 0.95, 0.85, 0.7, 0.9, 0.8][i])),
    K.listAdd("云视", N(p)),
  ]),
  // 记录 / 解锁 / 升级 / 价格
  rep(N(4), [ K.listAdd("记录", N(0)) ]),
  ...[1, 0, 0].flatMap(v => [K.listAdd("车解锁", N(v))]),
  ...[1, 0, 0].flatMap(v => [K.listAdd("食解锁", N(v))]),
  ...[0, 0, 0].flatMap(v => [K.listAdd("车速", N(v))]),
  ...[0, 0, 0].flatMap(v => [K.listAdd("耐久", N(v))]),
  ...[0, 100, 500].flatMap(v => [K.listAdd("车价", N(v))]),
  ...[0, 50, 200].flatMap(v => [K.listAdd("食价", N(v))]),
  ...[30, 50, 100].flatMap(v => [K.listAdd("食能", N(v))]),
], 740);

// ============================================================ 初始化（开始游戏）
defProc("初始化", [], [
  S("状态", N(1)),
  // 悬挂参数
  K.ifChain([
    { cond: eq(V("选车"), N(0)), body: [ S("SUS_F", N("0.5")), S("SUS_R", N("0.5")), S("DAMP_F", N("0.95")), S("DAMP_R", N("0.95")) ] },
    { cond: eq(V("选车"), N(1)), body: [ S("SUS_F", N("0.12")), S("SUS_R", N("0.5")), S("DAMP_F", N("0.5")), S("DAMP_R", N("0.9")) ] },
    { cond: null, body: [ S("SUS_F", N("0.12")), S("SUS_R", N("0.12")), S("DAMP_F", N("-0.4")), S("DAMP_R", N("-0.4")) ] },
  ]),
  S("SLAP", add(N(1), mul(LG("车速", add(V("选车"), N(1))), N("0.2")))),
  S("能耗", mul(N("0.1"), sub(N(1), mul(N("0.15"), LG("耐久", add(V("选车"), N(1))))))),
  K.ifChain([
    { cond: eq(V("地图"), N(1)), body: [ S("重力", N("0.1")) ] },
    { cond: null, body: [ S("重力", N("0.2")) ] },
  ]),
  // 自行车初始状态
  S("RAX", N(0)),
  S("RAY", sub(callV("地形", [N(0)]), N(200))),
  S("RAVX", N(0)), S("RAVY", N(0)),
  S("FAX", N(120)), S("FAY", V("RAY")), S("FAVX", N(0)), S("FAVY", N(0)),
  S("RWX", N(0)), S("RWY", V("RAY")), S("RWVX", N(0)), S("RWVY", N(0)),
  S("FWX", N(120)), S("FWY", V("RAY")), S("FWVX", N(0)), S("FWVY", N(0)),
  S("后触", N(0)), S("前触", N(0)),
  S("动画", N(0)), S("能量", N(100)),
  S("总旋转", N(0)), S("上帧角", N(0)),
  S("前翻", N(0)), S("后翻", N(0)),
  S("前连击", N(0)), S("后连击", N(0)), S("前计时", N(0)), S("后计时", N(0)),
  S("文本", T("")), S("文本计时", N(0)),
  S("速度", N(0)),
  S("CAMX", N(0)), S("CAMY", N(0)), S("针角", N(220)),
  S("累加", N(0)), S("游戏时间", N(0)),
  S("最近币", N(0)), S("食物距离", N(1000)), S("第几个食", N(0)),
  S("本次金钱", N(0)), S("指示距", N(0)),
  // 清空金币/食物
  S("iIN", N(0)),
  rep(N(NB_COIN), [ CH("iIN", N(1)), LS("币活", V("iIN"), N(0)) ]),
  S("iIN", N(0)),
  rep(N(NB_FOOD), [ CH("iIN", N(1)), LS("食活", V("iIN"), N(0)) ]),
  // 预置第一个食物 x=1000
  LS("食活", N(1), N(1)),
  LS("食X", N(1), N(1000)),
  LS("食Y", N(1), sub(callV("地形", [N(1000)]), N(150))),
  LS("食型", N(1), add(V("选食"), N(1))),
], 840);

// ============================================================ 输入处理
defProc("输入", [], [
  // ---- 菜单按键（状态 0）----
  K.ifChain([{ cond: eq(V("状态"), N(0)), body: [
    keyEdge(37, "上37", [ S("选车", modB(add(V("选车"), N(2)), N(3))) ]),
    keyEdge(39, "上39", [ S("选车", modB(add(V("选车"), N(1)), N(3))) ]),
    keyEdge(38, "上38", [ S("选食", modB(add(V("选食"), N(2)), N(3))) ]),
    keyEdge(40, "上40", [ S("选食", modB(add(V("选食"), N(1)), N(3))) ]),
    keyEdge(188, "上188", [ S("地图", modB(add(V("地图"), N(3)), N(4))) ]),
    keyEdge(190, "上190", [ S("地图", modB(add(V("地图"), N(1)), N(4))) ]),
    // 1: 买速度升级
    keyEdge(49, "上49", [
      K.ifChain([{ cond: eq(LG("车解锁", add(V("选车"), N(1))), N(1)), body: [
        K.ifChain([{ cond: and(lt(LG("车速", add(V("选车"), N(1))), N(5)), gte(V("金钱"), N(50))), body: [
          CH("金钱", N(-50)),
          LS("车速", add(V("选车"), N(1)), add(LG("车速", add(V("选车"), N(1))), N(1))),
          K.play(SND_CLICK),
        ]}]),
      ]}]),
    ]),
    // 2: 买耐久升级
    keyEdge(50, "上50", [
      K.ifChain([{ cond: eq(LG("车解锁", add(V("选车"), N(1))), N(1)), body: [
        K.ifChain([{ cond: and(lt(LG("耐久", add(V("选车"), N(1))), N(5)), gte(V("金钱"), N(100))), body: [
          CH("金钱", N(-100)),
          LS("耐久", add(V("选车"), N(1)), add(LG("耐久", add(V("选车"), N(1))), N(1))),
          K.play(SND_CLICK),
        ]}]),
      ]}]),
    ]),
    // Enter: 购买 / 开始
    keyEdge(13, "上13", [
      K.ifChain([
        { cond: eq(LG("车解锁", add(V("选车"), N(1))), N(0)), body: [
          K.ifChain([{ cond: gte(V("金钱"), LG("车价", add(V("选车"), N(1)))), body: [
            CH("金钱", neg(LG("车价", add(V("选车"), N(1))))),
            LS("车解锁", add(V("选车"), N(1)), N(1)),
            K.play(SND_CLICK),
          ]}]),
        ]},
        { cond: eq(LG("食解锁", add(V("选食"), N(1))), N(0)), body: [
          K.ifChain([{ cond: gte(V("金钱"), LG("食价", add(V("选食"), N(1)))), body: [
            CH("金钱", neg(LG("食价", add(V("选食"), N(1))))),
            LS("食解锁", add(V("选食"), N(1)), N(1)),
            K.play(SND_CLICK),
          ]}]),
        ]},
        { cond: null, body: [ K.play(SND_START), call("初始化", []) ] },
      ]),
    ]),
  ]}]),
  // ---- P: 暂停/继续（状态 1/2）----
  K.ifChain([{ cond: or(eq(V("状态"), N(1)), eq(V("状态"), N(2))), body: [
    keyEdge(80, "上80", [
      K.ifChain([
        { cond: eq(V("状态"), N(1)), body: [ S("状态", N(2)) ] },
        { cond: null, body: [ S("状态", N(1)) ] },
      ]),
    ]),
  ]}]),
  // ---- R: 重开（状态 2/3）----
  K.ifChain([{ cond: or(eq(V("状态"), N(2)), eq(V("状态"), N(3))), body: [
    keyEdge(82, "上82", [ call("初始化", []) ]),
  ]}]),
  // ---- M: 回菜单（状态 2/3）----
  K.ifChain([{ cond: or(eq(V("状态"), N(2)), eq(V("状态"), N(3))), body: [
    keyEdge(77, "上77", [ call("回菜单", []) ]),
  ]}]),
], 940);

// ============================================================ 渲染：天空
function bandBody(colors) {
  const out = [];
  colors.forEach((c, i) => {
    const ytop = 360 - 60 * i, ybot = ytop - 60;
    out.push(fillStyle(c));
    if (i === 0) out.push(moveTo(N(-640), N(360)));
    out.push(penPathStart());
    out.push(moveTo(N(640), N(ytop)));
    out.push(moveTo(N(640), N(ybot)));
    out.push(moveTo(N(-640), N(ybot)));
    out.push(penPathEnd());
  });
  return out;
}
defProc("画天空", [], [
  K.ifChain([
    { cond: eq(V("地图"), N(1)), body: bandBody(SKY_MOON) },
    { cond: null, body: bandBody(SKY_EARTH) },
  ]),
], 1100);

// ============================================================ 渲染：地形采样
defProc("采样地形", [], [
  S("iTR", N(0)),
  rep(N(NB_SAMPLE), [
    CH("iTR", N(1)),
    S("样XTR", add(V("CAMX"), add(N(-660), mul(N(20), V("iTR"))))),
    S("样YTR", callV("地形", [V("样XTR")])),
    LS("表Y", V("iTR"), sub(N(360), sub(V("样YTR"), V("CAMY")))),
    K.ifChain([
      { cond: eq(V("iTR"), N(1)), body: [ LS("偏X", N(1), N(0)), LS("偏Y", N(1), N(-50)) ] },
      { cond: null, body: [
        S("dYTR", sub(LG("表Y", V("iTR")), LG("表Y", sub(V("iTR"), N(1))))),
        S("LTR", sqrt(add(N(400), mul(V("dYTR"), V("dYTR"))))),
        LS("偏X", V("iTR"), div(mul(N(50), V("dYTR")), V("LTR"))),
        LS("偏Y", V("iTR"), div(N(-1000), V("LTR"))),
      ]},
    ]),
  ]),
], 1400);

// ============================================================ 渲染：地形
// 纪录牌几何（相对 牌LX/牌LY：纪录点的逻辑坐标）
const SIGN = {
  x1: -100, x2: 100, y1: 220, y2: 300,     // 木牌
  px1: -8, px2: 8, py1: -30, py2: 220,     // 柱子
  ty: 260,                                   // 文字 y
};
defProc("画地形", [], [
  call("采样地形", []),
  // 草多边形
  K.ifChain([
    { cond: eq(V("地图"), N(0)), body: [ fillStyle(TERRA[0][0]) ] },
    { cond: eq(V("地图"), N(1)), body: [ fillStyle(TERRA[1][0]) ] },
    { cond: eq(V("地图"), N(2)), body: [ fillStyle(TERRA[2][0]) ] },
    { cond: eq(V("地图"), N(3)), body: [ fillStyle(TERRA[3][0]) ] },
    { cond: null, body: [ fillStyle(TERRA[0][0]) ] },
  ]),
  moveTo(N(-640), N(-360)), penPathStart(),
  rep(N(NB_SAMPLE), [
    CH("iTE", N(1)),
    moveTo(add(N(-660), mul(N(20), V("iTE"))), LG("表Y", V("iTE"))),
  ]),
  moveTo(N(640), N(-360)), penPathEnd(),
  // 土多边形
  K.ifChain([
    { cond: eq(V("地图"), N(0)), body: [ fillStyle(TERRA[0][1]) ] },
    { cond: eq(V("地图"), N(1)), body: [ fillStyle(TERRA[1][1]) ] },
    { cond: eq(V("地图"), N(2)), body: [ fillStyle(TERRA[2][1]) ] },
    { cond: eq(V("地图"), N(3)), body: [ fillStyle(TERRA[3][1]) ] },
    { cond: null, body: [ fillStyle(TERRA[0][1]) ] },
  ]),
  moveTo(N(-640), N(-360)), penPathStart(),
  rep(N(NB_SAMPLE), [
    CH("iTD", N(1)),
    moveTo(add(add(N(-660), mul(N(20), V("iTD"))), LG("偏X", V("iTD"))),
           add(LG("表Y", V("iTD")), LG("偏Y", V("iTD")))),
  ]),
  moveTo(N(640), sub(LG("表Y", N(NB_SAMPLE)), N(50))),
  moveTo(N(640), N(-360)), penPathEnd(),
  // 黑色轮廓
  penColorHex("#000000"), penSizeB(1), K.penUp(),
  moveTo(N(-640), LG("表Y", N(1))), K.penDown(),
  rep(N(NB_SAMPLE - 1), [
    CH("iTO", N(1)),
    moveTo(add(N(-640), mul(N(20), V("iTO"))), LG("表Y", add(V("iTO"), N(1)))),
  ]),
  K.penUp(),
  // 纪录牌
  S("牌X", mul(LG("记录", add(V("地图"), N(1))), N(1000))),
  S("牌Y", callV("地形", [V("牌X")])),
  S("牌LX", sub(V("牌X"), add(V("CAMX"), N(640)))),
  S("牌LY", sub(N(360), sub(V("牌Y"), V("CAMY")))),
  K.ifChain([{ cond: and(gt(sub(V("牌X"), V("CAMX")), N(-200)), lt(sub(V("牌X"), V("CAMX")), N(1480))), body: [
    // 柱子
    ...fillRect("#4A4A4A", add(V("牌LX"), N(SIGN.px1)), add(V("牌LY"), N(SIGN.py1)),
                add(V("牌LX"), N(SIGN.px2)), add(V("牌LY"), N(SIGN.py2))),
    // 木牌填充（土色）
    K.ifChain([
      { cond: eq(V("地图"), N(0)), body: [ fillStyle(TERRA[0][1]) ] },
      { cond: eq(V("地图"), N(1)), body: [ fillStyle(TERRA[1][1]) ] },
      { cond: eq(V("地图"), N(2)), body: [ fillStyle(TERRA[2][1]) ] },
      { cond: eq(V("地图"), N(3)), body: [ fillStyle(TERRA[3][1]) ] },
      { cond: null, body: [ fillStyle(TERRA[0][1]) ] },
    ]),
    // 木牌填充（复用上方 ifChain 选定的填充色，手工多边形避免 fillRect 覆盖颜色）
    moveTo(add(V("牌LX"), N(SIGN.x1)), add(V("牌LY"), N(SIGN.y1))), penPathStart(),
    moveTo(add(V("牌LX"), N(SIGN.x2)), add(V("牌LY"), N(SIGN.y1))),
    moveTo(add(V("牌LX"), N(SIGN.x2)), add(V("牌LY"), N(SIGN.y2))),
    moveTo(add(V("牌LX"), N(SIGN.x1)), add(V("牌LY"), N(SIGN.y2))),
    penPathEnd(),
    // 木牌描边
    ...strokeRect("#4A4A4A", add(V("牌LX"), N(SIGN.x1)), add(V("牌LY"), N(SIGN.y1)),
                  add(V("牌LX"), N(SIGN.x2)), add(V("牌LY"), N(SIGN.y2)), 2),
    // 文字
    penColorHex("#000000"),
    stampC(V("牌LX"), add(V("牌LY"), N(SIGN.ty)),
           joinN([T("Personal best: "), round2(div(V("牌X"), N(1000))), T(" km")]), 20, "center"),
  ]}]),
], 1700);

// ============================================================ 渲染：云/星
defProc("画云", [], [
  K.ifChain([
    { cond: eq(V("地图"), N(1)), body: [ K.costume(4) ] },
    { cond: null, body: [ K.costume(3) ] },
  ]),
  S("iCL", N(0)),
  rep(N(NB_CLOUD), [
    CH("iCL", N(1)),
    setScale(mul(LG("云大", V("iCL")), N(100))),
    S("clP", LG("云视", V("iCL"))),
    S("clX", sub(sub(LG("云X", V("iCL")), mul(V("CAMX"), V("clP"))), N(640))),
    S("clY", add(sub(N(360), LG("云Y", V("iCL"))), mul(V("CAMY"), V("clP")))),
    moveTo(V("clX"), V("clY")),
    K.imageStamp(),
    K.ifChain([
      { cond: lt(V("clX"), neg(mul(N(158), LG("云大", V("iCL"))))), body: [
        LS("云X", V("iCL"), add(LG("云X", V("iCL")), add(N(2560), mul(N(158), LG("云大", V("iCL")))))),
      ]},
      { cond: gt(V("clX"), add(N(1280), mul(N(158), LG("云大", V("iCL"))))), body: [
        LS("云X", V("iCL"), sub(LG("云X", V("iCL")), add(N(2560), mul(N(158), LG("云大", V("iCL")))))),
      ]},
    ]),
  ]),
], 2600);

// ============================================================ 渲染：HUD
// 暂停按钮 12 边形（cx=587.5, cy=306.6, r=33.3，顶点硬编码避免运行时 trig）
const PAUSE_CX = 587.5, PAUSE_CY = 306.6, PAUSE_R = 33.3;
const PAUSE_POLY = [];
for (let k = 0; k < 12; k++) {
  const a = k * 30;
  PAUSE_POLY.push([N(PAUSE_CX + PAUSE_R * Math.cos(a * Math.PI / 180)),
                   N(PAUSE_CY + PAUSE_R * Math.sin(a * Math.PI / 180))]);
}
defProc("画HUD", [], [
  // 距离
  penColorHex("#FFFFFF"),
  stampC(N(-626), N(346), joinN([T("Distance: "), round1(div(V("RAX"), N(1000))), T(" km")]), 33, "left"),
  // 能量条
  ...fillRect("#323232", N(-626), N(273), N(-460), N(300)),
  K.ifChain([{ cond: gt(V("能量"), N(0)), body: [
    ...fillRect("#FFD700", N(-626), N(273),
                add(N(-626), mul(N("1.6675"), V("能量"))), N(300)),
  ]}]),
  ...strokeRect("#000000", N(-626), N(273), N(-460), N(300), 1),
  // 时间
  S("时总", floorB(V("游戏时间"))),
  S("时秒", modB(V("时总"), N(60))),
  S("时分", modB(floorB(div(V("时总"), N(60))), N(60))),
  stampC(N(-472), N(-287), joinN([floorB(div(V("时总"), N(3600))), T(":"), V("时分"), T(":"), V("时秒")]), 20, "center"),
  // 金钱
  penColorHex("#FFD700"),
  stampC(N(-626), N(263), joinN([roundB(V("金钱")), T(" $")]), 33, "left"),
  // 下一食物距离
  K.ifChain([{ cond: gt(V("指示距"), N(0)), body: [
    penColorHex("#FFFFFF"),
    stampC(N(626), N(227), joinN([round1(div(V("指示距"), N(1000))), T(" km →")]), 33, "right"),
  ]}]),
  // 空翻文本
  K.ifChain([{ cond: gt(V("文本计时"), N(0)), body: [
    penColorHex("#FFC800"),
    stampC(N(0), N(180), V("文本"), 67, "center"),
  ]}]),
  // 暂停按钮
  ...fillPoly("#F0F0FF", PAUSE_POLY),
  ...strokePoly("#000000", PAUSE_POLY, 2),
  ...fillRect("#000000", N(574), N(290), N(582), N(323)),
  ...fillRect("#000000", N(593), N(290), N(601), N(323)),
], 2900);

// ============================================================ 渲染：菜单
defProc("画菜单", [], [
  penColorHex("#FFD700"),
  stampC(N(0), N(290), T("TOUR DE BIKE"), 64, "center"),
  // 车
  K.ifChain([
    { cond: eq(V("选车"), N(0)), body: [ S("车名", T("Road bike")) ] },
    { cond: eq(V("选车"), N(1)), body: [ S("车名", T("Hardtail")) ] },
    { cond: null, body: [ S("车名", T("Full suspension")) ] },
  ]),
  K.ifChain([
    { cond: eq(LG("车解锁", add(V("选车"), N(1))), N(1)), body: [ S("车态", T("owned")) ] },
    { cond: null, body: [ S("车态", joinN([T("buy "), LG("车价", add(V("选车"), N(1))), T(" $")])) ] },
  ]),
  penColorHex("#FFFFFF"),
  stampC(N(0), N(205), joinN([T("Bike: "), V("车名"), T("   -   "), V("车态")]), 36, "center"),
  // 食物
  K.ifChain([
    { cond: eq(V("选食"), N(0)), body: [ S("食名", T("Banana")) ] },
    { cond: eq(V("选食"), N(1)), body: [ S("食名", T("Protein bar")) ] },
    { cond: null, body: [ S("食名", T("Chicken")) ] },
  ]),
  K.ifChain([
    { cond: eq(LG("食解锁", add(V("选食"), N(1))), N(1)), body: [ S("食态", T("owned")) ] },
    { cond: null, body: [ S("食态", joinN([T("buy "), LG("食价", add(V("选食"), N(1))), T(" $")])) ] },
  ]),
  stampC(N(0), N(155), joinN([T("Food: "), V("食名"), T("  +"), LG("食能", add(V("选食"), N(1))), T("   -   "), V("食态")]), 36, "center"),
  // 地图
  K.ifChain([
    { cond: eq(V("地图"), N(0)), body: [ S("图名", T("Earth hills")) ] },
    { cond: eq(V("地图"), N(1)), body: [ S("图名", T("Moon")) ] },
    { cond: eq(V("地图"), N(2)), body: [ S("图名", T("Highway D1")) ] },
    { cond: null, body: [ S("图名", T("Sand dunes")) ] },
  ]),
  stampC(N(0), N(105), joinN([T("Map: "), V("图名")]), 36, "center"),
  // 升级
  stampC(N(0), N(55), joinN([T("Speed Lv"), LG("车速", add(V("选车"), N(1))), T("/5 (key 1: 50$)     Endurance Lv"),
    LG("耐久", add(V("选车"), N(1))), T("/5 (key 2: 100$)")]), 26, "center"),
  // 金钱
  penColorHex("#FFD700"),
  stampC(N(-600), N(330), joinN([roundB(V("金钱")), T(" $")]), 36, "left"),
  // 帮助
  penColorHex("#FFFFFF"),
  stampC(N(0), N(-320), T("Left/Right: bike    Up/Down: food    ,/. : map    Enter: start / buy    1/2: upgrades"), 20, "center"),
], 3200);

// ============================================================ 渲染：暂停 / 结束
defProc("画暂停", [], [
  ...fillRect("#000000", N(-300), N(-100), N(300), N(250)),
  penColorHex("#FFFFFF"),
  stampC(N(0), N(200), T("PAUSED"), 80, "center"),
  stampC(N(0), N(100), T("P: continue"), 36, "center"),
  stampC(N(0), N(50), T("R: restart"), 36, "center"),
  stampC(N(0), N(0), T("M: back to menu"), 36, "center"),
], 3500);

defProc("画结束", [], [
  ...fillRect("#000000", N(-350), N(-350), N(350), N(250)),
  penColorHex("#FF5050"),
  stampC(N(0), N(190), T("GAME OVER"), 72, "center"),
  penColorHex("#F79999"),
  stampC(N(0), N(120), V("死亡因"), 40, "center"),
  penColorHex("#FFD700"),
  stampC(N(0), N(60), joinN([T("This run: "), roundB(V("本次金钱")), T(" $")]), 36, "center"),
  stampC(N(0), N(20), joinN([T("Total: "), roundB(V("金钱")), T(" $")]), 36, "center"),
  penColorHex("#FFFFFF"),
  stampC(N(0), N(-20), joinN([T("Distance: "), round2(div(V("RAX"), N(1000))), T(" km")]), 36, "center"),
  stampC(N(0), N(-80), T("R: restart      M: back to menu"), 28, "center"),
], 3800);

// ============================================================ 主脚本（画笔角色）
K.script(PEN, K.onStart(
  K.warp([ call("初始化菜单", []) ]),
  K.forever([ K.warp([
    call("输入", []),
    // dt
    S("新时间", getTimer()),
    S("dt", sub(V("新时间"), V("上帧时间"))),
    S("上帧时间", V("新时间")),
    K.ifChain([{ cond: gt(V("dt"), N("0.25")), body: [ S("dt", N("0.25")) ] }]),
    K.ifChain([{ cond: lt(V("dt"), N(0)), body: [ S("dt", N(0)) ] }]),
    // 物理（固定步长累加器）
    K.ifChain([{ cond: eq(V("状态"), N(1)), body: [
      CH("累加", V("dt")),
      CH("游戏时间", V("dt")),
      S("步数", floorB(mul(V("累加"), N(60)))),
      K.ifChain([{ cond: gt(V("步数"), N(4)), body: [ S("步数", N(4)) ] }]),
      CH("累加", neg(div(V("步数"), N(60)))),
      rep(V("步数"), [ call("物理步进", []) ]),
    ]}]),
    // 相机 + 指针 + 下一食物（每帧）
    K.ifChain([{ cond: eq(V("状态"), N(1)), body: [
      S("CAMX", add(mul(V("CAMX"), N("0.9")), mul(sub(V("RAX"), N(900)), N("0.1")))),
      S("CAMY", add(mul(V("CAMY"), N("0.9")), mul(sub(V("RAY"), N(675)), N("0.1")))),
      S("针角", add(V("针角"), mul(sub(add(N(220), neg(mul(V("速度"), N(262)))), V("针角")), N("0.15")))),
      S("指示距", N(0)), S("指示X", N(999999999)),
      S("iNF", N(0)),
      rep(N(NB_FOOD), [
        CH("iNF", N(1)),
        K.ifChain([{ cond: and(eq(LG("食活", V("iNF")), N(1)), gt(LG("食X", V("iNF")), V("RAX"))), body: [
          K.ifChain([{ cond: lt(LG("食X", V("iNF")), V("指示X")), body: [
            S("指示X", LG("食X", V("iNF"))),
            S("指示距", sub(LG("食X", V("iNF")), V("RAX"))),
          ]}]),
        ]}]),
      ]),
    ]}]),
    // 渲染
    K.clearDraw(),
    call("画天空", []),
    call("画云", []),
    call("画地形", []),
    K.ifChain([{ cond: gte(V("状态"), N(1)), body: [
      K.costume(2), setScale(N("30.76")), moveTo(N(-473), N(-207)), K.imageStamp(),
    ]}]),
    K.ifChain([
      { cond: eq(V("状态"), N(0)), body: [ call("画菜单", []) ] },
      { cond: eq(V("状态"), N(1)), body: [ call("画HUD", []) ] },
      { cond: eq(V("状态"), N(2)), body: [ call("画HUD", []), call("画暂停", []) ] },
      { cond: eq(V("状态"), N(3)), body: [ call("画结束", []) ] },
    ]),
    K.costume(1),
  ])])), 5000, true);

// ============================================================ 傀儡角色脚本
// 车架
K.script(FRAME, K.onStart(K.forever([K.warp([
  K.ifChain([
    { cond: eq(V("状态"), N(0)), body: [
      K.costume(add(mul(V("选车"), N(14)), N(1))),
      moveTo(N(-330), N(10)), pointT(N(0)), K.appear(),
    ]},
    { cond: null, body: [
      K.costume(add(add(mul(V("选车"), N(14)), floorB(V("动画"))), N(1))),
      moveTo(sub(V("RAX"), add(V("CAMX"), N(640))), sub(N(360), sub(V("RAY"), V("CAMY")))),
      pointT(neg(V("画角"))), K.appear(),
    ]},
  ]),
])])), 50, false);

// 后轮 / 前轮
K.script(WHEEL_R, K.onStart(K.forever([K.warp([
  K.ifChain([
    { cond: eq(V("状态"), N(0)), body: [ moveTo(N(-330), N(10)), pointT(N(0)) ] },
    { cond: null, body: [
      moveTo(sub(V("RWX"), add(V("CAMX"), N(640))), sub(N(360), sub(V("RWY"), V("CAMY")))),
      pointT(mul(V("RWX"), N("1.43239"))),
    ]},
  ]),
  K.appear(),
])])), 150, false);
K.script(WHEEL_F, K.onStart(K.forever([K.warp([
  K.ifChain([
    { cond: eq(V("状态"), N(0)), body: [ moveTo(N(-210), N(10)), pointT(N(0)) ] },
    { cond: null, body: [
      moveTo(sub(V("FWX"), add(V("CAMX"), N(640))), sub(N(360), sub(V("FWY"), V("CAMY")))),
      pointT(mul(V("FWX"), N("1.43239"))),
    ]},
  ]),
  K.appear(),
])])), 250, false);

// 金币
COINS.forEach((cid, i) => {
  K.script(cid, K.onStart(K.forever([K.warp([
    K.ifChain([
      { cond: and(gte(V("状态"), N(1)), eq(LG("币活", N(i + 1)), N(1))), body: [
        K.appear(),
        moveTo(sub(LG("币X", N(i + 1)), add(V("CAMX"), N(640))),
               sub(N(360), sub(LG("币Y", N(i + 1)), V("CAMY")))),
      ]},
      { cond: null, body: [ K.hide() ] },
    ]),
  ])])), 350 + i * 40, false);
});

// 食物
FOODS.forEach((fid, i) => {
  K.script(fid, K.onStart(K.forever([K.warp([
    K.ifChain([
      { cond: and(gte(V("状态"), N(1)), eq(LG("食活", N(i + 1)), N(1))), body: [
        K.appear(),
        K.costume(LG("食型", N(i + 1))),
        moveTo(sub(LG("食X", N(i + 1)), add(V("CAMX"), N(640))),
               sub(N(360), sub(LG("食Y", N(i + 1)), V("CAMY")))),
      ]},
      { cond: null, body: [ K.hide() ] },
    ]),
  ])])), 900 + i * 40, false);
});

// 食物指示
K.script(FOOD_IND, K.onStart(K.forever([K.warp([
  K.ifChain([
    { cond: eq(V("状态"), N(0)), body: [
      K.appear(), K.costume(add(V("选食"), N(1))), moveTo(N(450), N(205)),
    ]},
    { cond: and(gte(V("状态"), N(1)), gt(V("指示距"), N(0))), body: [
      K.appear(), K.costume(add(V("选食"), N(1))), moveTo(N(430), N(227)),
    ]},
    { cond: null, body: [ K.hide() ] },
  ]),
])])), 1100, false);

// 指针
K.script(NEEDLE, K.onStart(K.forever([K.warp([
  K.ifChain([
    { cond: gte(V("状态"), N(1)), body: [
      K.appear(), moveTo(N(-473), N(-207)), pointT(V("针角")),
    ]},
    { cond: null, body: [ K.hide() ] },
  ]),
])])), 1150, false);

// ============================================================ 后处理（procedures shadows/mutation + text_join 槽位）
patchAll();
function patchAll() {
  const bdjs = [];
  for (const a of Object.values(K.state.actors)) bdjs.push(a.block_data_json);
  if (K.state.SCENE_BDJ) bdjs.push(K.state.SCENE_BDJ);
  let nDef = 0, nCall = 0, nRet = 0, nJoin = 0;
  for (const bdj of bdjs) {
    for (const blk of Object.values(bdj.blocks)) {
      const conns = bdj.connections[blk.id] || {};
      const countPref = pre => Object.values(conns)
        .filter(c => String(c.input_name || "").startsWith(pre)).length;
      if (blk.type === "procedures_2_defnoreturn") {
        const k = countPref("PARAMS");
        const sh = { PROCEDURES_2_DEFNORETURN_DEFINE: "", PROCEDURES_2_DEFNORETURN_MUTATOR: "", STACK: "" };
        for (let n = 0; n < k; n++) sh["PARAMS" + n] = mathNumShadow();
        blk.shadows = sh;
        let mut = '<mutation xmlns="http://www.w3.org/1999/xhtml">';
        for (let n = 0; n < k; n++) mut += '<arg name="PARAMS' + n + '"></arg>';
        blk.mutation = mut + "</mutation>";
        nDef++;
      } else if (blk.type === "procedures_2_return_value") {
        blk.shadows = { PROCEDURES_2_DEFRETURN_RETURN: "", VALUE: mathNumShadow(), PROCEDURES_2_DEFRETURN_MUTATOR: "" };
        blk.mutation = '<mutation xmlns="http://www.w3.org/1999/xhtml" items="1"></mutation>';
        nRet++;
      } else if (blk.type === "procedures_2_callnoreturn" || blk.type === "procedures_2_callreturn") {
        const k = countPref("ARG");
        const def = PROCS[blk.fields.NAME];
        if (!def) throw new Error("call to undefined proc: " + blk.fields.NAME);
        const sh = { NAME: "" };
        for (let n = 0; n < k; n++) {
          const iname = "ARG" + n;
          const hasChild = Object.values(conns).some(c => c.input_name === iname);
          sh[iname] = hasChild && blk.shadows[iname] ? blk.shadows[iname] : defValShadow();
        }
        blk.shadows = sh;
        let mut = '<mutation xmlns="http://www.w3.org/1999/xhtml" name="' + esc(blk.fields.NAME)
          + '" def_id="' + def.id + '">';
        for (const p of def.params) mut += '<procedures_2_parameter_shadow name="' + esc(p) + '" value="0"></procedures_2_parameter_shadow>';
        blk.mutation = mut + "</mutation>";
        nCall++;
      } else if (blk.type === "text_join") {
        const items = Number((blk.mutation.match(/items="(\d+)"/) || [])[1] || 0);
        const sh = Object.assign({}, blk.shadows);
        sh.TITLE_HEAD = ""; sh.TITLE_TAIL = ""; sh.MUTATE_BUTTON = "";
        for (let n = 0; n < items; n++) {
          const iname = "ADD" + n;
          if (!sh[iname]) sh[iname] = textShadow("");
        }
        blk.shadows = sh;
        nJoin++;
      }
    }
  }
  return { nDef, nCall, nRet, nJoin };
}
};
