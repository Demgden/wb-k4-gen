#!/usr/bin/env node
"use strict";
/**
 * gen.js — bikeman（Tour de Bike → kitten4）多角色装配器
 * ==================================================================
 * 参考 tools/gen_mount.js 的单角色挂载，扩展为 N 角色：
 *   1. build(K) 生成全部内容（20 actor + 变量 + 列表 + 音频 + 造型）
 *   2. 信封（envelopes/球体物理.bcm4，已验证可正常打开）深拷贝作外壳
 *   3. 信封只保留 1 个「壳 actor」，按内容 actor 创建序克隆 N 份
 *      （新 uuid + 新 group；block_data_json/styles/name/visible 整体替换）
 *   4. scene 保留外壳，清空其积木；group_order = reverse(创建序)
 *      （VM 实证：update_actors_order 用 reverse 后序号设 zIndex，
 *       故 group_order[0]=最上层、末位=最底层；创建序即 z 从底到顶）
 *   5. styles 合并（信封背景 + 内容造型）；variables / audio 整体替换
 *   6. 绝不写顶层 compile_result；沿用信封 codemao_value
 *
 * 用法：node gen.js [信封路径] [输出路径]
 */
const path = require("path");
const fs = require("fs");
const crypto = require("crypto");
const K = require("../../tools/bcm4gen.js");
const { build } = require("./bikeman_content.js");

const DEFS = path.join(__dirname, "../../data/block_defs.json");
const ENVELOPE = path.join(__dirname, "../../envelopes/球体物理.bcm4");
const OUT = path.join(__dirname, "bikeman.bcm4");

const uuid = () => crypto.randomUUID();

function mountMulti(opts) {
  const envelope = opts.envelope || ENVELOPE;
  if (!fs.existsSync(envelope)) throw new Error("找不到信封模板: " + envelope);

  // 1) 构建内容（积木 + 变量 + 列表 + 音频 + 造型 + 过程后处理）
  K.loadDefs(opts.defsPath || DEFS);
  const stats = opts.build(K) || {};
  const st = K.state;
  const contentOrder = st.actorOrder.map(id => st.actors[id]); // 创建序
  if (!contentOrder.length) throw new Error("内容模块未生成任何 actor");

  // 2) 深拷贝信封
  const out = JSON.parse(JSON.stringify(JSON.parse(fs.readFileSync(envelope, "utf8"))));
  const T = out.theatre;

  // 3) 信封只留 1 个壳 actor + 1 个壳 group，其余删除
  const actorEntries = Object.entries(T.actors);
  const shellId = actorEntries[0][0];
  const shell = JSON.parse(JSON.stringify(T.actors[shellId]));
  for (const id of Object.keys(T.actors)) delete T.actors[id];
  for (const id of Object.keys(T.groups)) delete T.groups[id];

  // 4) 场景：保留外壳，清空积木（信封场景脚本引用自己的变量会悬空）
  const scEntries = Object.entries(T.scenes);
  if (scEntries.length !== 1) throw new Error("信封应有且仅有 1 个 scene，实际 " + scEntries.length);
  const sceneId = scEntries[0][0];
  const scene = T.scenes[sceneId];
  scene.block_data_json = { blocks: {}, connections: {}, comments: {} };
  scene.actors = [];

  // 5) 按内容创建序克隆角色
  const newActorIds = [];
  const newGroupIds = [];
  for (const ca of contentOrder) {
    const aid = uuid();
    const gid = uuid();
    const a = JSON.parse(JSON.stringify(shell));
    a.id = aid;
    a.name = ca.name;
    a.x = ca.x; a.y = ca.y; a.scale = ca.scale;
    a.rotation = ca.rotation;
    a.rotation_type = ca.rotation_type;
    a.visible = ca.visible;
    a.scene = sceneId;
    a.block_data_json = ca.block_data_json;
    a.styles = (ca.styles || []).slice();
    a.current_style_id = ca.current_style_id;
    T.actors[aid] = a;
    T.groups[gid] = {
      id: gid, name: "", is_fold: false, is_group: false,
      actors: [aid], scene: sceneId, visible: true,
    };
    newActorIds.push(aid);
    newGroupIds.push(gid);
  }
  // group_order = reverse(创建序)：group_order[0]=最上层（VM 实证），
  // 创建序即 z 从底到顶 → 反序后首创建者在末位=最底层。✓
  scene.group_order = newGroupIds.slice().reverse();

  // 6) 清理悬空引用（防御性，与 gen_mount 同）
  delete T.current_entity;
  delete T.current_scene;
  scene.group_order = scene.group_order.filter(g => T.groups[g]);
  if (scene.actors) scene.actors = scene.actors.filter(a => T.actors[a]);

  // 7) 变量 / 音频整体替换
  const { variables, variable_order } = K.gatherVariables();
  out.variables = variables;
  out.variable_order = variable_order;
  out.audio = JSON.parse(JSON.stringify(st.audio));
  out.audio_order = st.audio_order.slice();

  // 8) 合并造型（信封背景 + 内容造型；内容造型 id 均为新 uuid，不冲突）
  Object.assign(T.styles, JSON.parse(JSON.stringify(st.styles)));

  // 9) 绝不写 compile_result
  if ("compile_result" in out) delete out.compile_result;

  // 10) 作品标识
  out.project_name = opts.projectName || "Tour de Bike 自行车越野";
  out.sample_id = "";

  const OUTP = opts.outPath || OUT;
  fs.mkdirSync(path.dirname(OUTP), { recursive: true });
  fs.writeFileSync(OUTP, JSON.stringify(out), "utf8");

  const size = (fs.statSync(OUTP).size / 1024).toFixed(1);
  const totalBlocks = Object.values(T.actors)
    .reduce((s, a) => s + Object.keys(a.block_data_json.blocks).length, 0);
  console.log(`Wrote ${OUTP} (${size} KB)`);
  console.log(`  actors: ${Object.keys(T.actors).length}, groups: ${Object.keys(T.groups).length}, styles: ${Object.keys(T.styles).length}, variables: ${Object.keys(out.variables).length}, audio: ${Object.keys(out.audio).length}, blocks: ${totalBlocks}`);
  console.log(`  scene: ${sceneId.slice(0, 8)} group_order[0]=${T.groups[scene.group_order[0]].actors.map(x => T.actors[x].name)} (最上层), 末位=${T.groups[scene.group_order[scene.group_order.length - 1]].actors.map(x => T.actors[x].name)} (最底层)`);
  console.log("procedures: defs=%d calls=%d returns=%d", stats.nDef || 0, stats.nCall || 0, stats.nRet || 0);
  console.log("multi-mount build: OK");
  return OUTP;
}

mountMulti({
  build,
  defsPath: DEFS,
  envelope: process.argv[2] || ENVELOPE,
  projectName: "Tour de Bike 自行车越野",
  outPath: process.argv[3] || OUT,
});
