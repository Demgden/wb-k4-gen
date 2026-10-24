# bikeman (.bcm4) 设计定稿 + VM 语义实证记录

> 目标：把 `G:/celeste/Tour-de-Bike-main`（Python/Pygame）完整移植为 kitten4 `.bcm4` 积木作品。
> 本文档记录所有**已实证**的 VM 语义（含 kitten.js bundle 逆向证据）与架构决策，防上下文丢失。

## 1. 画笔系统语义（2026-10-24 从 kitten.js bundle 实证）

| 积木 | type | 字段/输入 | VM 动作 | 语义 |
|---|---|---|---|---|
| 设置填充色 | `set_fill_style` | field `color`（field_colour，存 `#RRGGBB`） | `set_fill_color` | VM 用 `z()` 去掉 `#` 前缀 |
| 画笔路径 | `set_pen_path` | field `point` = `"start_point"`/`"end_point"` | `begin_path`/`close_path` | 见下 |
| 文字盖章 | `stamp` | inputs `text`/`size`，field `align` | `text_stamp` | 见下 |
| 图片盖章 | `image_stamp` | 无 | `draw_image_stamp` | 盖当前造型 |
| 画笔色 | `self_set_pen_color` | field `color` | `set_brush_color_to` | 描边色（文字/线条用） |

**填充路径（fill polygon）时序**（实证：`set_fill_start(){is_recording_fill_path=!0; fill_path=[]; update_fill_point(actor.position.x, actor.position.y)}`）：
1. `set_fill_style(色)` — 设 fill_color
2. `moveTo(v1)` — 角色到位（**不记录**，因为 is_recording=false）
3. `set_pen_path(start_point)` — begin_path：**把角色当前位置记录为路径第 0 点**
4. `moveTo(v2..vn)` — 每个 moveTo 触发 actor `"change"` 事件 → `update_fill_point` 记录该点
5. `set_pen_path(end_point)` — close_path：以 `[v1,v2..vn]` 闭合填充

- 填充色优先级：`fill_color ? "#"+fill_color : "#"+stroke_color`
- `set_position(e,t)` → pixi `(e, -t)` 并 `emit_event("change")`（moveTo 即触发记录）
- 画布映射：`stage.toGlobal(pos)` = canvas `(640+lx, 360-ly)`（舞台 1280x720）

**文字盖章**：`font = bold {size}px Arial , Microsoft YaHei`；`textBaseline="middle"`；**文字色 = stroke_color**（不是 fill_color）；`textAlign` = field align 值。dropdown 标签与值**相反**：标签"左对齐"→值 `"right"`，标签"右对齐"→值 `"left"`，居中 → `"center"`。

**图片盖章**：`drawImage(texture, -w/2, -h/2, w, h)` —— 以角色位置为中心、随 actor scale/rotation 变换。角色不可见时 sprite/texture 生命周期未实证 → **画笔角色用 visible:true + 1x1 透明默认造型**（BLANK），盖章前切 CLOUD/STAR 造型，帧末切回 BLANK。真实作品《一些子弹效果.bcm4》的画笔角色是 `visible:False` + `self_appear`（只用文字盖章，未用图片盖章）。

## 2. 坐标系统

- **世界坐标**（沿用原版 pygame）：x 右、**y 下**。物理/地形/碰撞全部用世界坐标。
- **舞台逻辑坐标**：x 右、**y 上**。actor 位置 (lx,ly) → pixi (lx,-ly) → canvas (640+lx, 360-ly)。
- 换算：`lx = wx - camX - 640`；`ly = 360 - wy + camY`。
- 相机：原版 `camera = lerp(camera, RA - (900, 675), 0.1)`（1920 基准 → 车出现在逻辑 (260,-315)）。
- 原版屏幕 1920x1080 →  kitten 舞台 1280x720：**一切屏幕尺寸 ×0.667**。

## 3. 角色旋转（实证）

- `self_point_towards(deg)` → VM `set_rotation`：**绝对旋转，数学惯例 CCW 正**（逻辑坐标 y 上）。
- 车架 sprite 旋转值 = `-画角`，其中 `画角 = atan2(FA.y-RA.y, FA.x-RA.x)`（世界坐标角度）。
- 头部碰撞盒：四角按**标准旋转矩阵 R(画角)** 在世界坐标旋转（`x'=dx·cos−dy·sin, y'=dx·sin+dy·cos`，角度制）。
- 轮辋 rotation = `wheel_x * 1.43239`（= `wheel_x * 180/(40π)`）。
- VM 的 SIN/COS/ATAN 结果**四舍五入到 2 位小数**（`f(x,2)=Math.round(x*100)/100`）；ATAN 单参返回 (-90,90)。

## 4. 线程/循环语义（已实证）

- `step_code()` 每解释器每帧一次 `step()`；`step_iteration_yield`：warp 外每次迭代后 yield；**warp 内有界循环同帧跑完**（上限 10000 迭代/100ms）。
- 权威范式：`onStart(warp([初始化]), forever([warp([每帧逻辑])]))`。
- `start_on_click` = 绿旗事件（when_start），项目启动即触发，与可见性无关。
- 每个 actor 的脚本是独立解释器，每帧各推进一次；21 个 actor = 21 个解释器，无问题。
- 变量全局共享（无局部作用域，只有参数栈帧隔离）→ 跨函数 scratch 变量必须唯一命名。

## 5. 层级架构（2026-10-24 第二轮 kitten.js 实证，**权威**）

### 5.1 场景容器子节点顺序（Scene 构造函数实证）
```
scene 容器 children: [0]=background(背景造型)  [1]=brush_sprite(画笔画布)  [2]=actor_container(全体角色)
```
- **默认**：画笔画布在 background 之上、**所有 actor 之下**（与 Scratch 相反！）。
- `set_brush_target(actorId)`：把 brush_sprite `addChild` 进该 actor 的 wrapper（渲染到该 actor 的 z 层，且盖住该 actor 自己的 sprite）。
- `unset_brush_target()`：`addChildAt(brush_sprite, 1)` 回到场景 index 1。

### 5.2 `set_layer_with_pen` 语义（VM handler @2533684 实证）
```
set_layer_with_pen("below")：若无 brush target → set_brush_target(本actor)；然后 本actor.zIndex = 0（最底）
set_layer_with_pen("above")：若 brush target 是本 actor → 移交给前一个 actor（或 unset）；然后 本actor.zIndex = max（最顶）
```
→ 本架构：**PEN 角色脚本首行 `set_layer_with_pen(below)`**（bcm4gen `script(...,withPenLayer=true)` 自动插）。
   效果：brush_sprite 进 PEN.wrapper，PEN.z=0 → **全部 pen 内容（天空/地形/云/表盘/HUD 文字）在 z=0 层，
   在所有 sprite actor 之下**。车/轮/币/食/指针自动盖在 terrain 上，指针盖在表盘 stamp 上。✓ 正是原版观感。

### 5.3 group_order / zIndex 方向（load_stage_from_state @1553015 + update_actors_order 实证）
- `F = scene.group_order.map(g => groups[g].actors).flat()`（数组序）
- `update_actors_order(scene, F.reverse())`：**zIndex = 反转后的序号**（pixi 高 index = 上层）
- ⇒ **group_order[0] = 最上层；group_order 末位 = 最底层**。group 内 actors[0] = 该组最上层。
- 编辑器「置顶」操作 = `unshift` 到 group_order[0]（`mi` 函数实证），一致。
- **本作品**：20 角色各占 1 group，`group_order = reverse(创建序)`（= bcm4gen `build()` 的
  `Object.keys(groups).reverse()`）⇒ 创建序即 z 从底到顶：
  `画笔(0) < 后轮(1) < 前轮(2) < 车架(3) < 币0-9(4-13) < 食0-3(14-17) < 食指示(18) < 指针(19)`
  - 轮子必须在车架之下（原版 `vykresli_kolo`：先 blit 轮辋再 blit 车架）→ 创建序已调换。
  - 币/食在车架之上（原版先画车再画币/食）✓。

### 5.4 已知局限（接受）
- HUD 文字是 pen stamp（z=0）→ 会被币/食/车"穿过"时盖住。原版 UI 在最上，但 UI 集中在左上角、
  车恒在屏幕中部，实际重叠罕见。表盘图/指针/食指示（关键 HUD）层级正确。
- 原因：pen 画布只有一个，同一帧内多 actor 的 pen 绘制顺序不可控 → 全部 pen 绘制必须归 PEN 一个 actor。

## 6. 角色表（20 角色）

| # | 角色 | 造型 | scale | 锚点 rotate_center | 说明 |
|---|---|---|---|---|---|
| 0 | 画笔 | [BLANK 1x1, TACHO 868x837, 云 158x89, 星 59x56] | 100 | 云/星=中心，TACHO=(434,419) | 唯一 withPenLayer=true；全部 pen 绘制 + 表盘/云/星 image_stamp |
| 1 | 后轮 | RIM 144x144 | 66.67 | (72,72) | rotation=FWX/RWX×1.43239 |
| 2 | 前轮 | RIM | 66.67 | (72,72) | 同上 |
| 3 | 车架 | 42（3 车×14 帧） | 50.42 | (12,240) 后轴 | rotation=-画角 |
| 4-13 | 币0-9 | COIN 60x60 | 66.67 | 中心 | 12 槽位（币X/币Y/币活 列表，实际 10） |
| 14-17 | 食0-3 | [香蕉70x87, 能量棒120x34, 鸡肉85x55] | 66.67 | 中心 | |
| 18 | 食指示 | 同上 3 造型 | 66.67 | 中心 | 菜单 (450,205) / 游戏 (430,227) |
| 19 | 指针 | 120x6 红线 | 94.4 | (0,3) | rotation=220-速度×262（ease 0.15），固定 (-473,-207) |

（表盘不再是独立 actor —— 改为 PEN 的 image_stamp，见 5.2/5.4）

## 7. 状态机

- 0=菜单（←→车 37/39，↑↓食 38/40，,.图 188/190，Enter 13 开始/购买，1/2 买升级 49/50）
- 1=游戏（A 65/D 68 按住，P 80 暂停）
- 2=暂停（P 继续，R 82 重开，M 77 菜单）
- 3=结束（R 重开，M 菜单）
- 边缘触发：上帧状态变量去抖。

## 8. 物理步进（严格按 fyzika.py，世界坐标，速度显式存储）

状态：RAX/RAY/RAVX/RAVY、FAX/FAY/FAVX/FAVY、RWX/RWY/RWVX/RWVY、FWX/FWY/FWVX/FWVY（4 实体×4）。
- `apply_gravity/force(f)`：pos+=f；`set_position(p)`：v+=(p−pos) 再 pos=p；`move_by/move_to`：v 不变；`tick()`：pos+=v。
1. 四实体加重力（图1 月球 0.1，其余 0.2）
2. 后悬挂：sus=(RA−RW)×SUS_R；RW+=sus；RA−=sus；RW.damp_relative(RA, DAMP_R)
3. 前悬挂：SUS_F/DAMP_F
4. 车架等长：mid=(RA+FA)/2；k=120/|RA−FA|；RA=mid+(RA−mid)×k（set_position）；FA 同理
5. 后轮碰撞（50 细分）：找最近点 touch；RW=RW+norm(RW−touch)×(40−|RW−touch|)（set_position）；触地且能量>0 时 A/D：动画±0.5（回绕 0..12）+ RW±=(RA−FA).norm×SLAP
6. A/D 空中扭矩（与是否触地无关）：FA+=perp((RA−FA).norm)×±INAIR；RA∓同值；能量>0 时动画±0.5（**与 5 重复计数，原版 quirk，保留**）
   - perp：若 dx==0 → (0,1)，否则 (dy,−dx)/L
7. 前轮碰撞（同 5，无踩踏）
8. 叉约束（**原版 quirk**：第二点=(RA−RA).perp=(0,1) → 垂直直线）：closest=(RA.x, RW.y)；mid=((RA.x+RW.x)/2, RW.y)；RA.x+=mid.x−RA.x（即 RA.x=(RA.x+RW.x)/2）；RW=(同值, RW.y)。速度不变。前轮同理。
9. 四实体 tick
10. 空翻累积：画角=atan2 度；Δ 回绕 ±180；双轮离地：总旋转+=Δ；>270° 前翻标志 / <−270° 后翻标志（总旋转清零）；触地则总旋转=0

每步后（原版 while 循环内）：能量−=能耗；翻转奖励（连击 2s 窗口，+5×连击数）；计时器递减；金币生成/采集；食物生成/采集；死亡判定（能量<−10 / 头撞地）。

## 9. 渲染（每帧，画笔角色）

- 天空：12 条渐变带（每带 set_fill_style + begin + 3 moveTo + end；第 0 带多一个 moveTo）。地球/月球两套配色 proc。逻辑 y：带 i 从 360−60i 到 360−60(i+1)。
- 地形：65 点采样（步长 20，逻辑 x −640..+640）缓存 表X/表Y；草多边形（含底边两点）、土多边形（dirt=(表X[i]+50·Δy/L, 表Y[i]−1000/L)，L=√(400+Δy²)，Δy=表Y[i]−表Y[i−1]，i≥1）、黑轮廓描边。配色 4 分支 ifChain（每折 1 个 set_fill_style）。
- 云/星：image_stamp，6 朵 3 层视差 0.15/0.35/0.55；世界坐标存储，`lx=云X−camX·p−640, ly=360−云Y+camY·p`；包裹阈值 ±图宽，位移 2560+图宽。
- 纪录牌：rekord 处木牌 + 柱子 + "Personal best: X.XX km"。
- HUD：距离文本、能量条（2 填充矩形+描边）、时间 H:MM:SS、金钱、空翻文本、下一食物（图+文本）、暂停按钮（12 边形硬编码顶点）。
- 菜单/暂停/结束覆盖层：文字 stamp（text_join 动态文本，**join 前必须 round 格式化**避免浮点噪声）。

## 10. 帧率无关

`dt = get_timer()−上帧`（截断 0.25）；`累加 += dt`；`步数 = min(floor(累加×60), 4)`；`累加 −= 步数/60`；`repeat 步数: if 状态==1 [物理步进+游戏逻辑]`。渲染用当前态（**不做插值**，原版的 1 帧滞后舍弃）。

## 11. 数值格式化（防浮点噪声）

JS `String(0.1+0.2)="0.30000000000000004"` → 所有进 text_join 的数字必须先 `round(x×10^k)/10^k`。距离 1 位小数、纪录 2 位、其余整数。

## 12. VM 闭环测试（2026-10-24 完成，ALL PASSED）

`vm_test_bikeman.py`：Python 块图解释器真实执行 bikeman.bcm4 的 PEN 积木图，
与独立参考模型（镜像 DSL 语义）逐帧对比 PHYS(16)+SCALARS(30)+列表（表Y/偏X/偏Y 65、币/食/云）。

**8 个场景全部通过**：初始化菜单+列表预填充 / 菜单 30 帧 / Enter / 自由 600 帧 /
A 踩踏 240 帧 / P 暂停-继续-R 重开 / 月球图 300 帧 / 二档车+D 180 帧。

**测试抓出并修复的真实 bug**：
1. **头部撞地采样 sPH 未每边重置**（bikeman_content.js part 20，唯一的内容层 bug）：
   `sPH` 是全局变量，被轮碰撞循环（1..100）累加污染，第 4 条边时 sPH≈133 → t=13.3 而非 0.0~1.0，
   采样点甩出头矩形 → 误判"Skull cracked"秒死。修复：每边前 `S("sPH",0)` + 先算 t 再自增，
   精确镜像原版 `for s in range(krok+1): t=s/krok`（s=0..10，t=0.0~1.0 含两端，hra.py 784-790）。
   **教训： kitten 无局部变量，循环计数器跨 proc 共享 → 每个 rep 循环前必须显式重置计数器**。
2. 参考模型两处偏差（DSL 本身是对的，均已修正 Ref）：
   - 食物距离应为**累加** `+= 200×第几个食`（原版 hra.py 755），Ref 误写为赋值；
   - 后轮触地踩踏 **A/D 都有**（原版 fyzika.py 284-288），Ref 漏了 D 分支。

**测试自身修过的坑**（写测试的注意点）：timer 只能由 main() 统一驱动（frame() 内不能再 +）；
月球图按键是 190（`.`）不是 188（`,`）；未解锁的车按 Enter 会走购买分支；keyEdge 需松开再按。

**结构校验三件套**（重生成后复跑全绿）：validate_bcm4 0 errors/0 warnings；
verify_procedures 过程契约全过；check_connections ALL CONNECTIONS OK。

## 13. 待办

- #6 bikeman_content.js（本文档即其规格）✅
- #7 gen.js 多角色装配 + 生成 + 结构校验 ✅
- #8 VM 闭环测试 ✅（ALL VM TESTS PASSED，见 §12）
- 附加：prep_assets.py 增加 TACHO/MRAK(158x89)/STAR(59x56) ✅
- 遗留可选项：编辑器实开验证（沙箱无编辑器）；PoorPhy.bcm4 对照回归未跑
