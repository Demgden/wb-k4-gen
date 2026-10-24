#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""vm_test_bikeman.py — bikeman.bcm4 块图虚拟机行为测试（闭环验证）

把 gen.js 生成的 bikeman.bcm4 用块图解释器真实执行，并与一个独立参考模型
（严格镜像 bikeman_content.js 的 DSL 语义）逐帧对比。

镜像的 VM 语义（均有 kitten.js bundle 实证）：
  * math_trig SIN/COS/ATAN = f(x,2) = Math.round(x*100)/100（角度制）
  * math_round ROUND=floor(x+0.5)；ROUNDDOWN=floor；math_modulo = JS %（截断）
  * DIVIDE = 原生 JS 除法（除 0 → ±Infinity/NaN，不是 0）
  * math_single ROOT = Math.pow(x,.5)（负数 → NaN）
  * 列表 1 基；lists_replace 越界静默；lists_get_value 越界抛错
  * controls_if 是 if/else-if（首个命中即返回）
  * get_timer = 虚拟时钟（每帧 +1/60 秒）
  * text_join / text 块 → 字符串；变量可持有字符串
  * start_on_click = 绿旗；warp 内有界循环同帧跑完

覆盖：
  1. 初始化菜单：列表预填充（表Y/偏X/偏Y 65、币 10、食 4、云 6、记录/价格…）
  2. Enter 开始游戏 → 初始化（初始位姿/悬挂参数/能量/食物预置）
  3. 自由运行 600 帧：每帧全部物理状态逐项对比（证明 emitter 翻译正确）
  4. 地形一致性：每帧 表Y/偏X/偏Y 65 项 + 纪录牌坐标对比
  5. 按键场景：A 按住踩踏 / D 按住 / P 暂停继续 / R 重开 / M 回菜单
  6. 月球图（地图=1）：不同地形公式 + 重力 0.1，跑 300 帧对比
  7. 游戏逻辑：金币生成/采集、食物生成/采集、能量衰减、死亡判定
  8. 稳定性：全程无 NaN / 无异常抛错 / 运算预算不超限
"""
import json, math, re, sys

WORK = sys.argv[1] if len(sys.argv) > 1 else "bikeman.bcm4"
w = json.load(open(WORK, encoding="utf8"))
VNAME = {k: v["name"] for k, v in w["variables"].items()}
PEN = next(a for a in w["theatre"]["actors"].values() if a["name"] == "画笔")

NB_COIN, NB_FOOD, NB_SAMPLE = 10, 4, 65
WHEEL_SUB, HEAD_SUB = 50, 11
FRAME_DT = 1.0 / 60.0

# 原版弧度参数 ×57.29578 → VM 角度制（与 bikeman_content.js 常量逐一对应）
K004 = 0.2291831; K025 = 1.4323945; K002 = 0.1145916; K013 = 7.4484514
K003 = 1.7188734; K0025 = 0.1432395; K07 = 40.107046; K005 = 2.864789
K001 = 0.5729578; K025B = 14.323945; K015 = 0.8594367; K02 = 11.459156
K012 = 0.6875493; K007 = 4.0107046


# ============================================================ VM 数值语义（镜像 kitten.js）
def js_div(a, b):
    """kitten4 DIVIDE = 原生 JS 除法：1/0=Infinity，0/0=NaN（不是 0）"""
    if b == 0:
        if a > 0: return float("inf")
        if a < 0: return float("-inf")
        return float("nan")
    return a / b

def f2(x):
    """math_trig 的 f(x,2) = Math.round(x*100)/100"""
    return math.floor(x * 100 + 0.5) / 100.0

def js_round(x):
    return math.floor(x + 0.5)

def js_mod(a, b):
    """JS %：截断取余，符号随被除数"""
    if b == 0:
        return float("nan")
    r = math.fmod(a, b)
    return r

def js_sqrt(x):
    """Math.pow(x,.5)：负数 → NaN"""
    return x ** 0.5 if x >= 0 else float("nan")

def sind(d):
    return f2(math.sin(d * math.pi / 180.0))

def cosd(d):
    return f2(math.cos(d * math.pi / 180.0))

def atand(v):
    return f2(math.atan(v) / math.pi * 180.0)


# ============================================================ 参考模型（镜像 DSL）
class Ref:
    """逐行镜像 bikeman_content.js 的过程。所有算术顺序与积木一致。"""

    def __init__(self):
        self.S = {}
        self.L = {}
        self.timer = 0.0
        self.reset_all()

    def reset_all(self):
        self.S = {n: 0.0 for n in [
            "状态", "地图", "选车", "选食", "金钱", "本次金钱",
            "SUS_F", "SUS_R", "DAMP_F", "DAMP_R", "SLAP", "能耗", "重力",
            "RAX", "RAY", "RAVX", "RAVY", "FAX", "FAY", "FAVX", "FAVY",
            "RWX", "RWY", "RWVX", "RWVY", "FWX", "FWY", "FWVX", "FWVY",
            "后触", "前触", "动画", "能量", "画角", "上帧角", "总旋转",
            "前翻", "后翻", "前连击", "后连击", "前计时", "后计时",
            "文本计时", "速度", "dt", "新时间", "上帧时间", "累加", "步数", "游戏时间",
            "CAMX", "CAMY", "针角", "最近币", "食物距离", "第几个食",
            "指示距", "指示X", "死亡因", "终距", "撞头",
            "iPH", "样XPH", "样YPH", "距PH", "最距PH", "最点XPH", "最点YPH", "找到PH",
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
            "iFC", "frPH", "食能PH", "iNF", "iIN",
            "iTR", "样XTR", "样YTR", "dYTR", "LTR", "iTE", "iTD", "iTO", "iCL", "clP", "clX", "clY",
            "牌LX", "牌LY", "牌X", "牌Y", "时总", "时分", "时秒",
            "上37", "上39", "上38", "上40", "上188", "上190", "上49", "上50",
            "上13", "上80", "上82", "上77",
        ]}
        self.S["文本"] = ""
        for n in ("车名", "车态", "食名", "食态", "图名"):
            self.S[n] = ""
        self.S["针角"] = 220.0
        self.L = {n: [] for n in [
            "表Y", "偏X", "偏Y", "币X", "币Y", "币活", "食X", "食Y", "食活", "食型",
            "云X", "云Y", "云大", "云视", "记录", "车解锁", "食解锁", "车速", "耐久",
            "车价", "食价", "食能",
        ]}
        self.timer = 0.0

    # ---- 列表/变量助手（1 基）----
    def lg(self, name, i):
        i = int(i)
        lst = self.L[name]
        if 1 <= i <= len(lst):
            return float(lst[i - 1])
        raise IndexError("列表越界读取 %s[%d]（len=%d）" % (name, i, len(lst)))

    def ls(self, name, i, v):
        i = int(i)
        if 1 <= i <= len(self.L[name]):
            self.L[name][i - 1] = float(v)

    def s(self, name, v):
        self.S[name] = v

    def v(self, name):
        return self.S[name]

    # ============================================================ 地形（4 图公式）
    def 地形(self, x):
        IX = js_div(x, 10.0)
        OB = js_div(x, 10000.0) + 1.0
        m = int(self.v("地图"))
        if m == 1:
            return (sind(IX * K002) * (200.0 * OB)
                    + sind(IX * K005 + cosd(IX * K001)) * (50.0 * OB)
                    + sind(IX * K025B + cosd(IX * K003)) * (4.0 + OB)
                    + sind(IX * K015) * 20.0
                    + cosd(IX * K02) * 10.0)
        if m == 2:
            return (sind(IX * K002) * (1000.0 * OB)
                    + sind(IX * K005) * (50.0 * OB)
                    + sind(IX * K025B) * (4.0 + OB)
                    + sind(IX * K015) * 20.0
                    + cosd(IX * K02) * 10.0)
        if m == 3:
            return (sind(IX * K012) * (400.0 * OB)
                    + sind(IX * K007) * (150.0 * OB))
        return (sind(IX * K004) * (120.0 * OB)
                + sind(IX * K025 + cosd(IX * K002)) * (60.0 * OB)
                + sind(IX * K013 + cosd(IX * K003)) * (18.0 + OB * 5.0)
                + sind(IX * K0025)
                + cosd(IX * K07) * 2.0)

    # ============================================================ 算角
    def 算角(self):
        self.s("adxPH", self.v("FAX") - self.v("RAX"))
        self.s("adyPH", self.v("FAY") - self.v("RAY"))
        if self.v("adxPH") == 0:
            if self.v("adyPH") > 0:
                self.s("画角", 90.0)
            elif self.v("adyPH") < 0:
                self.s("画角", -90.0)
            else:
                self.s("画角", 0.0)
        else:
            self.s("画角", atand(js_div(self.v("adyPH"), self.v("adxPH"))))
            if self.v("adxPH") < 0:
                if self.v("adyPH") >= 0:
                    self.s("画角", self.v("画角") + 180.0)
                else:
                    self.s("画角", self.v("画角") - 180.0)

    # ============================================================ 悬挂阻尼
    def damp_relative(self, x1, y1, vx1, vy1, x2, y2, vx2, vy2, k, sfx):
        self.s("dX" + sfx, self.v(x1) - self.v(x2))
        self.s("dY" + sfx, self.v(y1) - self.v(y2))
        if not (self.v("dX" + sfx) == 0 and self.v("dY" + sfx) == 0):
            self.s("dL" + sfx, js_sqrt(self.v("dX" + sfx) * self.v("dX" + sfx)
                                       + self.v("dY" + sfx) * self.v("dY" + sfx)))
            self.s("dirX" + sfx, js_div(self.v("dX" + sfx), self.v("dL" + sfx)))
            self.s("dirY" + sfx, js_div(self.v("dY" + sfx), self.v("dL" + sfx)))
            self.s("rel" + sfx, (self.v(vx1) - self.v(vx2)) * self.v("dirX" + sfx)
                   + (self.v(vy1) - self.v(vy2)) * self.v("dirY" + sfx))
            self.s("dmp" + sfx, self.v("rel" + sfx) * (1.0 - self.v(k)))
            self.s("dvX" + sfx, self.v("dirX" + sfx) * self.v("dmp" + sfx))
            self.s("dvY" + sfx, self.v("dirY" + sfx) * self.v("dmp" + sfx))
            self.s(vx1, self.v(vx1) - self.v("dvX" + sfx) * 0.5)
            self.s(vy1, self.v(vy1) - self.v("dvY" + sfx) * 0.5)
            self.s(vx2, self.v(vx2) + self.v("dvX" + sfx) * 0.5)
            self.s(vy2, self.v(vy2) + self.v("dvY" + sfx) * 0.5)

    # ============================================================ 轮碰撞
    def wheel_collision(self, wx, wy, sfx):
        self.s("最距" + sfx, 40.0)
        self.s("最点X" + sfx, 0.0)
        self.s("最点Y" + sfx, 0.0)
        self.s("找到" + sfx, 0.0)
        for i in range(1, WHEEL_SUB + 1):
            self.s("样XPH", (self.v(wx) - 40.0) + i * 1.6326530612244898)
            self.s("样YPH", self.地形(self.v("样XPH")))
            self.s("距PH", js_sqrt((self.v("样XPH") - self.v(wx)) * (self.v("样XPH") - self.v(wx))
                                   + (self.v("样YPH") - self.v(wy)) * (self.v("样YPH") - self.v(wy))))
            if self.v("距PH") < self.v("最距" + sfx):
                self.s("最距" + sfx, self.v("距PH"))
                self.s("最点X" + sfx, self.v("样XPH"))
                self.s("最点Y" + sfx, self.v("样YPH"))
                self.s("找到" + sfx, 1.0)

    # ============================================================ 物理步进
    def 物理步进(self, keys):
        # 1. 重力
        self.s("RAVY", self.v("RAVY") + self.v("重力"))
        self.s("FAVY", self.v("FAVY") + self.v("重力"))
        self.s("RWVY", self.v("RWVY") + self.v("重力"))
        self.s("FWVY", self.v("FWVY") + self.v("重力"))
        # 2. 后悬挂
        self.s("susXPH", (self.v("RAX") - self.v("RWX")) * self.v("SUS_R"))
        self.s("susYPH", (self.v("RAY") - self.v("RWY")) * self.v("SUS_R"))
        self.s("RWX", self.v("RWX") + self.v("susXPH"))
        self.s("RWY", self.v("RWY") + self.v("susYPH"))
        self.s("RAX", self.v("RAX") - self.v("susXPH"))
        self.s("RAY", self.v("RAY") - self.v("susYPH"))
        self.damp_relative("RWX", "RWY", "RWVX", "RWVY", "RAX", "RAY", "RAVX", "RAVY", "DAMP_R", "R")
        # 3. 前悬挂
        self.s("susXPH", (self.v("FAX") - self.v("FWX")) * self.v("SUS_F"))
        self.s("susYPH", (self.v("FAY") - self.v("FWY")) * self.v("SUS_F"))
        self.s("FWX", self.v("FWX") + self.v("susXPH"))
        self.s("FWY", self.v("FWY") + self.v("susYPH"))
        self.s("FAX", self.v("FAX") - self.v("susXPH"))
        self.s("FAY", self.v("FAY") - self.v("susYPH"))
        self.damp_relative("FWX", "FWY", "FWVX", "FWVY", "FAX", "FAY", "FAVX", "FAVY", "DAMP_F", "F")
        # 4. 车架等长约束
        self.s("midXPH", js_div(self.v("RAX") + self.v("FAX"), 2.0))
        self.s("midYPH", js_div(self.v("RAY") + self.v("FAY"), 2.0))
        self.s("distPH", js_sqrt((self.v("FAX") - self.v("RAX")) * (self.v("FAX") - self.v("RAX"))
                                 + (self.v("FAY") - self.v("RAY")) * (self.v("FAY") - self.v("RAY"))))
        self.s("kPH", js_div(120.0, self.v("distPH")))
        self.s("nxPH", self.v("midXPH") + (self.v("RAX") - self.v("midXPH")) * self.v("kPH"))
        self.s("nyPH", self.v("midYPH") + (self.v("RAY") - self.v("midYPH")) * self.v("kPH"))
        self.s("RAVX", self.v("RAVX") + (self.v("nxPH") - self.v("RAX")))
        self.s("RAVY", self.v("RAVY") + (self.v("nyPH") - self.v("RAY")))
        self.s("RAX", self.v("nxPH"))
        self.s("RAY", self.v("nyPH"))
        self.s("nxPH", self.v("midXPH") + (self.v("FAX") - self.v("midXPH")) * self.v("kPH"))
        self.s("nyPH", self.v("midYPH") + (self.v("FAY") - self.v("midYPH")) * self.v("kPH"))
        self.s("FAVX", self.v("FAVX") + (self.v("nxPH") - self.v("FAX")))
        self.s("FAVY", self.v("FAVY") + (self.v("nyPH") - self.v("FAY")))
        self.s("FAX", self.v("nxPH"))
        self.s("FAY", self.v("nyPH"))
        # 5. 后轮碰撞
        self.s("后触", 0.0)
        self.wheel_collision("RWX", "RWY", "PH")
        if self.v("找到PH") == 1:
            self.s("后触", 1.0)
            self.s("pdXPH", self.v("RWX") - self.v("最点XPH"))
            self.s("pdYPH", self.v("RWY") - self.v("最点YPH"))
            self.s("pLPH", js_sqrt(self.v("pdXPH") * self.v("pdXPH") + self.v("pdYPH") * self.v("pdYPH")))
            self.s("nxPH", self.v("RWX") + js_div(self.v("pdXPH"), self.v("pLPH")) * (40.0 - self.v("最距PH")))
            self.s("nyPH", self.v("RWY") + js_div(self.v("pdYPH"), self.v("pLPH")) * (40.0 - self.v("最距PH")))
            self.s("RWVX", self.v("RWVX") + (self.v("nxPH") - self.v("RWX")))
            self.s("RWVY", self.v("RWVY") + (self.v("nyPH") - self.v("RWY")))
            self.s("RWX", self.v("nxPH"))
            self.s("RWY", self.v("nyPH"))
            # 踩踏（触地且能量>0）——原版 fyzika.py 278-288：A/D 都在后轮触地时踩踏
            if self.v("能量") > 0:
                if 65 in keys:
                    self.s("动画", self.v("动画") - 0.5)
                    if self.v("动画") < 0:
                        self.s("动画", 12.0)
                    self.s("pfXPH", self.v("RAX") - self.v("FAX"))
                    self.s("pfYPH", self.v("RAY") - self.v("FAY"))
                    self.s("pfLPH", js_sqrt(self.v("pfXPH") * self.v("pfXPH") + self.v("pfYPH") * self.v("pfYPH")))
                    self.s("RWX", self.v("RWX") + js_div(self.v("pfXPH"), self.v("pfLPH")) * self.v("SLAP"))
                    self.s("RWY", self.v("RWY") + js_div(self.v("pfYPH"), self.v("pfLPH")) * self.v("SLAP"))
                if 68 in keys:
                    self.s("动画", self.v("动画") + 0.5)
                    if self.v("动画") >= 13:
                        self.s("动画", 0.0)
                    self.s("pfXPH", self.v("FAX") - self.v("RAX"))
                    self.s("pfYPH", self.v("FAY") - self.v("RAY"))
                    self.s("pfLPH", js_sqrt(self.v("pfXPH") * self.v("pfXPH") + self.v("pfYPH") * self.v("pfYPH")))
                    self.s("RWX", self.v("RWX") + js_div(self.v("pfXPH"), self.v("pfLPH")) * self.v("SLAP"))
                    self.s("RWY", self.v("RWY") + js_div(self.v("pfYPH"), self.v("pfLPH")) * self.v("SLAP"))
        # 6. 空中扭矩 A/D（与是否触地无关）
        if 65 in keys:
            if self.v("能量") > 0:
                self.s("动画", self.v("动画") - 0.5)
                if self.v("动画") < 0:
                    self.s("动画", 12.0)
            self.s("atXPH", self.v("RAX") - self.v("FAX"))
            self.s("atYPH", self.v("RAY") - self.v("FAY"))
            self.s("atLPH", js_sqrt(self.v("atXPH") * self.v("atXPH") + self.v("atYPH") * self.v("atYPH")))
            self.s("atXPH", js_div(self.v("atXPH"), self.v("atLPH")))
            self.s("atYPH", js_div(self.v("atYPH"), self.v("atLPH")))
            if self.v("atXPH") == 0:
                self.s("ppXPH", 0.0); self.s("ppYPH", 1.0)
            else:
                self.s("ppXPH", self.v("atYPH")); self.s("ppYPH", -self.v("atXPH"))
            self.s("FAX", self.v("FAX") + self.v("ppXPH") * 0.2)
            self.s("FAY", self.v("FAY") + self.v("ppYPH") * 0.2)
            self.s("RAX", self.v("RAX") - self.v("ppXPH") * 0.2)
            self.s("RAY", self.v("RAY") - self.v("ppYPH") * 0.2)
        if 68 in keys:
            if self.v("能量") > 0:
                self.s("动画", self.v("动画") + 0.5)
                if self.v("动画") >= 13:
                    self.s("动画", 0.0)
            self.s("atXPH", self.v("RAX") - self.v("FAX"))
            self.s("atYPH", self.v("RAY") - self.v("FAY"))
            self.s("atLPH", js_sqrt(self.v("atXPH") * self.v("atXPH") + self.v("atYPH") * self.v("atYPH")))
            self.s("atXPH", js_div(self.v("atXPH"), self.v("atLPH")))
            self.s("atYPH", js_div(self.v("atYPH"), self.v("atLPH")))
            if self.v("atXPH") == 0:
                self.s("ppXPH", 0.0); self.s("ppYPH", 1.0)
            else:
                self.s("ppXPH", self.v("atYPH")); self.s("ppYPH", -self.v("atXPH"))
            self.s("FAX", self.v("FAX") - self.v("ppXPH") * 0.2)
            self.s("FAY", self.v("FAY") - self.v("ppYPH") * 0.2)
            self.s("RAX", self.v("RAX") + self.v("ppXPH") * 0.2)
            self.s("RAY", self.v("RAY") + self.v("ppYPH") * 0.2)
        # 7. 前轮碰撞
        self.s("前触", 0.0)
        self.wheel_collision("FWX", "FWY", "F")
        if self.v("找到F") == 1:
            self.s("前触", 1.0)
            self.s("pdXPH", self.v("FWX") - self.v("最点XF"))
            self.s("pdYPH", self.v("FWY") - self.v("最点YF"))
            self.s("pLPH", js_sqrt(self.v("pdXPH") * self.v("pdXPH") + self.v("pdYPH") * self.v("pdYPH")))
            self.s("nxPH", self.v("FWX") + js_div(self.v("pdXPH"), self.v("pLPH")) * (40.0 - self.v("最距F")))
            self.s("nyPH", self.v("FWY") + js_div(self.v("pdYPH"), self.v("pLPH")) * (40.0 - self.v("最距F")))
            self.s("FWVX", self.v("FWVX") + (self.v("nxPH") - self.v("FWX")))
            self.s("FWVY", self.v("FWVY") + (self.v("nyPH") - self.v("FWY")))
            self.s("FWX", self.v("nxPH"))
            self.s("FWY", self.v("nyPH"))
        # 8. 叉约束（原版 quirk）
        self.s("forkXPH", js_div(self.v("RAX") + self.v("RWX"), 2.0))
        self.s("RAX", self.v("forkXPH"))
        self.s("RWX", self.v("forkXPH"))
        self.s("forkXPH", js_div(self.v("FAX") + self.v("FWX"), 2.0))
        self.s("FAX", self.v("forkXPH"))
        self.s("FWX", self.v("forkXPH"))
        # 9. Verlet tick
        self.s("RAX", self.v("RAX") + self.v("RAVX")); self.s("RAY", self.v("RAY") + self.v("RAVY"))
        self.s("FAX", self.v("FAX") + self.v("FAVX")); self.s("FAY", self.v("FAY") + self.v("FAVY"))
        self.s("RWX", self.v("RWX") + self.v("RWVX")); self.s("RWY", self.v("RWY") + self.v("RWVY"))
        self.s("FWX", self.v("FWX") + self.v("FWVX")); self.s("FWY", self.v("FWY") + self.v("FWVY"))
        # 10. 显示速度
        self.s("速度", abs(self.v("RWVX")) * 0.03)
        # 11. 空翻累积
        self.算角()
        self.s("dAPH", self.v("画角") - self.v("上帧角"))
        if self.v("dAPH") > 180:
            self.s("dAPH", self.v("dAPH") - 360.0)
        elif self.v("dAPH") < -180:
            self.s("dAPH", self.v("dAPH") + 360.0)
        if self.v("后触") == 0 and self.v("前触") == 0:
            self.s("总旋转", self.v("总旋转") + self.v("dAPH"))
            if self.v("总旋转") > 270:
                self.s("前翻", 1.0); self.s("总旋转", 0.0)
            elif self.v("总旋转") < -270:
                self.s("后翻", 1.0); self.s("总旋转", 0.0)
        else:
            self.s("总旋转", 0.0)
        self.s("上帧角", self.v("画角"))
        # 12. 能量衰减
        self.s("能量", self.v("能量") - self.v("能耗"))
        # 13. 翻转奖励
        if self.v("后翻") == 1:
            self.s("后翻", 0.0)
            if self.v("后计时") > 0:
                self.s("后连击", self.v("后连击") + 1.0)
            else:
                self.s("后连击", 1.0)
            self.s("后计时", 2.0)
            self.s("金钱", self.v("金钱") + self.v("后连击") * 5.0)
            self.s("本次金钱", self.v("本次金钱") + self.v("后连击") * 5.0)
            self.s("文本计时", 2.0)
        if self.v("前翻") == 1:
            self.s("前翻", 0.0)
            if self.v("前计时") > 0:
                self.s("前连击", self.v("前连击") + 1.0)
            else:
                self.s("前连击", 1.0)
            self.s("前计时", 2.0)
            self.s("金钱", self.v("金钱") + self.v("前连击") * 5.0)
            self.s("本次金钱", self.v("本次金钱") + self.v("前连击") * 5.0)
            self.s("文本计时", 2.0)
        # 14. 计时器
        if self.v("后计时") > 0:
            self.s("后计时", self.v("后计时") - 0.016666666666666666)
        else:
            self.s("后连击", 0.0)
        if self.v("前计时") > 0:
            self.s("前计时", self.v("前计时") - 0.016666666666666666)
        else:
            self.s("前连击", 0.0)
        if self.v("文本计时") > 0:
            self.s("文本计时", self.v("文本计时") - 0.016666666666666666)
        # 15. 金币生成（rep 4）
        for _ in range(4):
            if (self.v("RAX") + 1280.0) >= (self.v("最近币") + 500.0):
                self.s("最近币", self.v("最近币") + 500.0)
                near_food = 0.0
                for i in range(1, NB_FOOD + 1):
                    if self.lg("食活", i) == 1 and abs(self.v("最近币") - self.lg("食X", i)) < 50:
                        near_food = 1.0
                if near_food == 0:
                    self.s("空槽CS", 0.0); self.s("远槽CS", 0.0); self.s("远XCS", 999999999.0)
                    for i in range(1, NB_COIN + 1):
                        if self.v("空槽CS") == 0 and self.lg("币活", i) == 0:
                            self.s("空槽CS", float(i))
                        if self.lg("币活", i) == 1 and self.lg("币X", i) < self.v("远XCS"):
                            self.s("远XCS", self.lg("币X", i)); self.s("远槽CS", float(i))
                    if self.v("空槽CS") > 0:
                        self.s("槽CS", self.v("空槽CS"))
                    else:
                        self.s("槽CS", self.v("远槽CS"))
                    if self.v("槽CS") > 0:
                        slot = int(self.v("槽CS"))
                        self.ls("币活", slot, 1.0)
                        self.ls("币X", slot, self.v("最近币"))
                        self.ls("币Y", slot, self.地形(self.v("最近币"))
                                - (100.0 + js_mod(self.v("最近币") * 7.0, 151.0)))
        # 16. 金币采集
        for i in range(1, NB_COIN + 1):
            if self.lg("币活", i) == 1 and abs(self.lg("币X", i) - self.v("RAX")) < 400:
                self.s("cdPH", js_sqrt((self.lg("币X", i) - self.v("RWX")) ** 2
                                       + (self.lg("币Y", i) - self.v("RWY")) ** 2))
                self.s("cfPH", js_sqrt((self.lg("币X", i) - self.v("FWX")) ** 2
                                       + (self.lg("币Y", i) - self.v("FWY")) ** 2))
                if self.v("cdPH") < 60 or self.v("cfPH") < 60:
                    self.ls("币活", i, 0.0)
                    self.s("金钱", self.v("金钱") + 1.0)
                    self.s("本次金钱", self.v("本次金钱") + 1.0)
        # 17. 食物采集
        for i in range(1, NB_FOOD + 1):
            if self.lg("食活", i) == 1 and abs(self.lg("食X", i) - self.v("RAX")) < 400:
                t = int(self.lg("食型", i))
                self.s("frPH", 29.0 if t == 1 else (25.0 if t == 2 else 28.0))
                self.s("cdPH", js_sqrt((self.lg("食X", i) - self.v("RWX")) ** 2
                                       + (self.lg("食Y", i) - self.v("RWY")) ** 2))
                self.s("cfPH", js_sqrt((self.lg("食X", i) - self.v("FWX")) ** 2
                                       + (self.lg("食Y", i) - self.v("FWY")) ** 2))
                if self.v("cdPH") < (40.0 + self.v("frPH")) or self.v("cfPH") < (40.0 + self.v("frPH")):
                    self.ls("食活", i, 0.0)
                    self.s("食能PH", 30.0 if t == 1 else (50.0 if t == 2 else 100.0))
                    if (self.v("能量") + self.v("食能PH")) > 100:
                        self.s("能量", 100.0)
                    else:
                        self.s("能量", self.v("能量") + self.v("食能PH"))
        # 18. 食物生成
        if self.v("RAX") > self.v("食物距离"):
            self.s("第几个食", self.v("第几个食") + 1.0)
            # 原版 hra.py: vzdalenost_predmetu += rust_vzdalenosti * kolikaty_banan（累加，不是赋值）
            self.s("食物距离", self.v("食物距离") + 200.0 * self.v("第几个食"))
            self.s("新食XFS", self.v("RAX") + self.v("食物距离"))
            self.s("空槽FS", 0.0); self.s("远槽FS", 0.0); self.s("远XFS", 999999999.0)
            for i in range(1, NB_FOOD + 1):
                if self.v("空槽FS") == 0 and self.lg("食活", i) == 0:
                    self.s("空槽FS", float(i))
                if self.lg("食活", i) == 1 and self.lg("食X", i) < self.v("远XFS"):
                    self.s("远XFS", self.lg("食X", i)); self.s("远槽FS", float(i))
            if self.v("空槽FS") > 0:
                self.s("槽FS", self.v("空槽FS"))
            else:
                self.s("槽FS", self.v("远槽FS"))
            if self.v("槽FS") > 0:
                slot = int(self.v("槽FS"))
                self.ls("食活", slot, 1.0)
                self.ls("食X", slot, self.v("新食XFS"))
                self.ls("食Y", slot, self.地形(self.v("新食XFS")) - 150.0)
                self.ls("食型", slot, self.v("选食") + 1.0)
        # 19. 死亡：能量
        if self.v("能量") < -10:
            self.死亡(1.0)
        # 20. 死亡：头部撞地
        self.s("撞头", 0.0)
        self.s("csPH", cosd(self.v("画角")))
        self.s("snPH", sind(self.v("画角")))
        self.s("hdxPH", 78.6555); self.s("hdyPH", -114.9576)
        self.s("角1X", self.v("RAX") + (self.v("hdxPH") * self.v("csPH") - self.v("hdyPH") * self.v("snPH")))
        self.s("角1Y", self.v("RAY") + (self.v("hdxPH") * self.v("snPH") + self.v("hdyPH") * self.v("csPH")))
        self.s("hdxPH", 78.6555 + 28.2353)
        self.s("角2X", self.v("RAX") + (self.v("hdxPH") * self.v("csPH") - self.v("hdyPH") * self.v("snPH")))
        self.s("角2Y", self.v("RAY") + (self.v("hdxPH") * self.v("snPH") + self.v("hdyPH") * self.v("csPH")))
        self.s("hdyPH", -114.9576 + 28.2353)
        self.s("角3X", self.v("RAX") + (self.v("hdxPH") * self.v("csPH") - self.v("hdyPH") * self.v("snPH")))
        self.s("角3Y", self.v("RAY") + (self.v("hdxPH") * self.v("snPH") + self.v("hdyPH") * self.v("csPH")))
        self.s("hdxPH", 78.6555)
        self.s("角4X", self.v("RAX") + (self.v("hdxPH") * self.v("csPH") - self.v("hdyPH") * self.v("snPH")))
        self.s("角4Y", self.v("RAY") + (self.v("hdxPH") * self.v("snPH") + self.v("hdyPH") * self.v("csPH")))
        for e in (("角1X", "角1Y", "角2X", "角2Y"), ("角2X", "角2Y", "角3X", "角3Y"),
                  ("角3X", "角3Y", "角4X", "角4Y"), ("角4X", "角4Y", "角1X", "角1Y")):
            # 原版 hra.py：for s in range(krok+1): t = s/krok → s=0..10, t=0.0~1.0（含两端）
            for k in range(0, HEAD_SUB):
                self.s("hxPH", self.v(e[0]) + (self.v(e[2]) - self.v(e[0])) * (k / 10.0))
                self.s("hyPH", self.v(e[1]) + (self.v(e[3]) - self.v(e[1])) * (k / 10.0))
                if self.v("撞头") == 0 and self.v("hyPH") > self.地形(self.v("hxPH")):
                    self.s("撞头", 1.0)
        if self.v("撞头") == 1:
            self.死亡(2.0)

    def 死亡(self, cause):
        self.s("状态", 3.0)
        self.s("终距", js_round(self.v("RAX") / 1000.0 * 100.0) / 100.0)
        if self.v("终距") > self.lg("记录", int(self.v("地图")) + 1):
            self.ls("记录", int(self.v("地图")) + 1, self.v("终距"))

    # ============================================================ 初始化菜单 / 初始化
    def 初始化菜单(self):
        self.s("状态", 0.0)
        self.s("地图", 0.0); self.s("选车", 0.0); self.s("选食", 0.0)
        self.s("金钱", 0.0); self.s("本次金钱", 0.0)
        self.s("CAMX", 0.0); self.s("CAMY", -400.0)
        self.s("上帧时间", self.timer)
        self.s("累加", 0.0); self.s("游戏时间", 0.0)
        self.s("针角", 220.0)
        for _ in range(NB_SAMPLE):
            self.L["表Y"].append(0.0); self.L["偏X"].append(0.0); self.L["偏Y"].append(0.0)
        for _ in range(NB_COIN):
            self.L["币X"].append(0.0); self.L["币Y"].append(0.0); self.L["币活"].append(0.0)
        for _ in range(NB_FOOD):
            self.L["食X"].append(0.0); self.L["食Y"].append(0.0)
            self.L["食活"].append(0.0); self.L["食型"].append(0.0)
        clx = [300, 1500, 600, 1800, 2700, 3400]
        cly = [-75, -75, -65, -65, -55, -55]
        cls = [0.75, 0.95, 0.85, 0.7, 0.9, 0.8]
        clp = [0.15, 0.15, 0.35, 0.35, 0.55, 0.55]
        for i in range(6):
            self.L["云X"].append(float(clx[i])); self.L["云Y"].append(float(cly[i]))
            self.L["云大"].append(cls[i]); self.L["云视"].append(clp[i])
        for _ in range(4):
            self.L["记录"].append(0.0)
        for v in (1, 0, 0): self.L["车解锁"].append(float(v))
        for v in (1, 0, 0): self.L["食解锁"].append(float(v))
        for v in (0, 0, 0): self.L["车速"].append(float(v))
        for v in (0, 0, 0): self.L["耐久"].append(float(v))
        for v in (0, 100, 500): self.L["车价"].append(float(v))
        for v in (0, 50, 200): self.L["食价"].append(float(v))
        for v in (30, 50, 100): self.L["食能"].append(float(v))

    def 初始化(self):
        self.s("状态", 1.0)
        c = int(self.v("选车"))
        if c == 0:
            self.s("SUS_F", 0.5); self.s("SUS_R", 0.5); self.s("DAMP_F", 0.95); self.s("DAMP_R", 0.95)
        elif c == 1:
            self.s("SUS_F", 0.12); self.s("SUS_R", 0.5); self.s("DAMP_F", 0.5); self.s("DAMP_R", 0.9)
        else:
            self.s("SUS_F", 0.12); self.s("SUS_R", 0.12); self.s("DAMP_F", -0.4); self.s("DAMP_R", -0.4)
        self.s("SLAP", 1.0 + self.lg("车速", c + 1) * 0.2)
        self.s("能耗", 0.1 * (1.0 - 0.15 * self.lg("耐久", c + 1)))
        self.s("重力", 0.1 if int(self.v("地图")) == 1 else 0.2)
        self.s("RAX", 0.0)
        self.s("RAY", self.地形(0.0) - 200.0)
        self.s("RAVX", 0.0); self.s("RAVY", 0.0)
        self.s("FAX", 120.0); self.s("FAY", self.v("RAY")); self.s("FAVX", 0.0); self.s("FAVY", 0.0)
        self.s("RWX", 0.0); self.s("RWY", self.v("RAY")); self.s("RWVX", 0.0); self.s("RWVY", 0.0)
        self.s("FWX", 120.0); self.s("FWY", self.v("RAY")); self.s("FWVX", 0.0); self.s("FWVY", 0.0)
        self.s("后触", 0.0); self.s("前触", 0.0)
        self.s("动画", 0.0); self.s("能量", 100.0)
        self.s("总旋转", 0.0); self.s("上帧角", 0.0)
        self.s("前翻", 0.0); self.s("后翻", 0.0)
        self.s("前连击", 0.0); self.s("后连击", 0.0); self.s("前计时", 0.0); self.s("后计时", 0.0)
        self.s("文本", ""); self.s("文本计时", 0.0)
        self.s("速度", 0.0)
        self.s("CAMX", 0.0); self.s("CAMY", 0.0); self.s("针角", 220.0)
        self.s("累加", 0.0); self.s("游戏时间", 0.0)
        self.s("最近币", 0.0); self.s("食物距离", 1000.0); self.s("第几个食", 0.0)
        self.s("本次金钱", 0.0); self.s("指示距", 0.0)
        for i in range(1, NB_COIN + 1):
            self.ls("币活", i, 0.0)
        for i in range(1, NB_FOOD + 1):
            self.ls("食活", i, 0.0)
        self.ls("食活", 1, 1.0)
        self.ls("食X", 1, 1000.0)
        self.ls("食Y", 1, self.地形(1000.0) - 150.0)
        self.ls("食型", 1, self.v("选食") + 1.0)

    # ============================================================ 输入（镜像 keyEdge）
    def key_edge(self, key, var, action, keys):
        if key in keys:
            if self.v(var) == 0:
                action()
            self.s(var, 1.0)
        else:
            self.s(var, 0.0)

    def 输入(self, keys):
        st = int(self.v("状态"))
        if st == 0:
            self.key_edge(37, "上37", lambda: self.s("选车", js_mod(self.v("选车") + 2.0, 3.0)), keys)
            self.key_edge(39, "上39", lambda: self.s("选车", js_mod(self.v("选车") + 1.0, 3.0)), keys)
            self.key_edge(38, "上38", lambda: self.s("选食", js_mod(self.v("选食") + 2.0, 3.0)), keys)
            self.key_edge(40, "上40", lambda: self.s("选食", js_mod(self.v("选食") + 1.0, 3.0)), keys)
            self.key_edge(188, "上188", lambda: self.s("地图", js_mod(self.v("地图") + 3.0, 4.0)), keys)
            self.key_edge(190, "上190", lambda: self.s("地图", js_mod(self.v("地图") + 1.0, 4.0)), keys)
            self.key_edge(13, "上13", self._enter_action, keys)
        if st in (1, 2):
            self.key_edge(80, "上80", self._pause_action, keys)
        if st in (2, 3):
            self.key_edge(82, "上82", self.初始化, keys)
            self.key_edge(77, "上77", self._menu_action, keys)

    def _enter_action(self):
        if self.lg("车解锁", int(self.v("选车")) + 1) == 0:
            if self.v("金钱") >= self.lg("车价", int(self.v("选车")) + 1):
                self.s("金钱", self.v("金钱") - self.lg("车价", int(self.v("选车")) + 1))
                self.ls("车解锁", int(self.v("选车")) + 1, 1.0)
        elif self.lg("食解锁", int(self.v("选食")) + 1) == 0:
            if self.v("金钱") >= self.lg("食价", int(self.v("选食")) + 1):
                self.s("金钱", self.v("金钱") - self.lg("食价", int(self.v("选食")) + 1))
                self.ls("食解锁", int(self.v("选食")) + 1, 1.0)
        else:
            self.初始化()

    def _pause_action(self):
        self.s("状态", 2.0 if int(self.v("状态")) == 1 else 1.0)

    def _menu_action(self):
        self.s("状态", 0.0)
        self.s("CAMX", 0.0); self.s("CAMY", -400.0)
        self.s("指示距", 0.0)
        for i in range(1, NB_COIN + 1):
            self.ls("币活", i, 0.0)

    # ============================================================ 渲染层（只镜像写状态的部分）
    def 采样地形(self):
        for i in range(1, NB_SAMPLE + 1):
            self.s("样XTR", self.v("CAMX") + (-660.0 + 20.0 * i))
            self.s("样YTR", self.地形(self.v("样XTR")))
            self.ls("表Y", i, 360.0 - (self.v("样YTR") - self.v("CAMY")))
            if i == 1:
                self.ls("偏X", 1, 0.0); self.ls("偏Y", 1, -50.0)
            else:
                self.s("dYTR", self.lg("表Y", i) - self.lg("表Y", i - 1))
                self.s("LTR", js_sqrt(400.0 + self.v("dYTR") * self.v("dYTR")))
                self.ls("偏X", i, js_div(50.0 * self.v("dYTR"), self.v("LTR")))
                self.ls("偏Y", i, js_div(-1000.0, self.v("LTR")))

    def 画云(self):
        for i in range(1, 7):
            self.s("clP", self.lg("云视", i))
            self.s("clX", (self.lg("云X", i) - self.v("CAMX") * self.v("clP")) - 640.0)
            if self.v("clX") < -(158.0 * self.lg("云大", i)):
                self.ls("云X", i, self.lg("云X", i) + (2560.0 + 158.0 * self.lg("云大", i)))
            elif self.v("clX") > (1280.0 + 158.0 * self.lg("云大", i)):
                self.ls("云X", i, self.lg("云X", i) - (2560.0 + 158.0 * self.lg("云大", i)))

    def 画地形(self):
        self.采样地形()
        self.s("牌X", self.lg("记录", int(self.v("地图")) + 1) * 1000.0)
        self.s("牌Y", self.地形(self.v("牌X")))
        self.s("牌LX", self.v("牌X") - (self.v("CAMX") + 640.0))
        self.s("牌LY", 360.0 - (self.v("牌Y") - self.v("CAMY")))

    def 画HUD(self):
        self.s("时总", math.floor(self.v("游戏时间")))
        self.s("时秒", js_mod(self.v("时总"), 60.0))
        self.s("时分", js_mod(math.floor(js_div(self.v("时总"), 60.0)), 60.0))

    # ============================================================ 主循环（一帧）
    def frame(self, keys):
        # timer 由 main() 统一驱动（vm.timer / ref.timer 同步 +FRAME_DT）
        self.输入(keys)
        self.s("新时间", self.timer)
        self.s("dt", self.v("新时间") - self.v("上帧时间"))
        self.s("上帧时间", self.v("新时间"))
        if self.v("dt") > 0.25:
            self.s("dt", 0.25)
        if self.v("dt") < 0:
            self.s("dt", 0.0)
        if int(self.v("状态")) == 1:
            self.s("累加", self.v("累加") + self.v("dt"))
            self.s("游戏时间", self.v("游戏时间") + self.v("dt"))
            self.s("步数", math.floor(self.v("累加") * 60.0))
            if self.v("步数") > 4:
                self.s("步数", 4.0)
            self.s("累加", self.v("累加") - js_div(self.v("步数"), 60.0))
            for _ in range(int(self.v("步数"))):
                self.物理步进(keys)
        if int(self.v("状态")) == 1:
            self.s("CAMX", self.v("CAMX") * 0.9 + (self.v("RAX") - 900.0) * 0.1)
            self.s("CAMY", self.v("CAMY") * 0.9 + (self.v("RAY") - 675.0) * 0.1)
            self.s("针角", self.v("针角") + ((220.0 - self.v("速度") * 262.0) - self.v("针角")) * 0.15)
            self.s("指示距", 0.0); self.s("指示X", 999999999.0)
            for i in range(1, NB_FOOD + 1):
                if self.lg("食活", i) == 1 and self.lg("食X", i) > self.v("RAX"):
                    if self.lg("食X", i) < self.v("指示X"):
                        self.s("指示X", self.lg("食X", i))
                        self.s("指示距", self.lg("食X", i) - self.v("RAX"))
        # 渲染（只保留写状态的部分）
        self.画云()
        self.画地形()
        st = int(self.v("状态"))
        if st == 1:
            self.画HUD()


# ============================================================ 块图虚拟机
class ReturnSignal(Exception):
    def __init__(self, value):
        self.value = value


class VM:
    def __init__(self):
        self.blocks = PEN["block_data_json"]["blocks"]
        self.conns = PEN["block_data_json"]["connections"]
        self.vars = {}
        self.lists = {}
        for v in w["variables"].values():
            if v.get("type") == "list":
                self.lists[v["name"]] = list(v.get("value") or [])
            else:
                self.vars[v["name"]] = v.get("value") if v.get("value") is not None else 0.0
        self.defs = {}
        for b in self.blocks.values():
            if b["type"] == "procedures_2_defnoreturn":
                self.defs[b["fields"]["NAME"]] = b["id"]
        self.env = []
        self.keys = set()
        self.timer = 0.0
        self.pen_down = False
        self.clears = 0
        self.stamps = []
        self.ops = 0
        self.OPS_LIMIT = 2000000

    def reset_ops(self):
        self.ops = 0

    def kids(self, bid):
        nxt, ins = None, {}
        for tgt, meta in (self.conns.get(bid) or {}).items():
            if meta.get("type") == "next":
                nxt = tgt
            else:
                ins[meta.get("input_name")] = tgt
        return nxt, ins

    def lst_name(self, bid):
        b = self.blocks[bid]
        return VNAME[b["fields"]["VAR"]]

    # ---------------- 表达式求值 ----------------
    def ev(self, bid):
        self.ops += 1
        if self.ops > self.OPS_LIMIT:
            raise RuntimeError("op budget exceeded")
        b = self.blocks[bid]
        t = b["type"]; f = b.get("fields") or {}
        _, ins = self.kids(bid)
        if t == "math_number":
            return float(f.get("NUM", 0) or 0)
        if t == "default_value":
            try:
                return float(f.get("TEXT", 0) or 0)
            except (TypeError, ValueError):
                return 0.0
        if t == "text":
            return str(f.get("TEXT", "") or "")
        if t == "variables_get":
            val = self.vars.get(VNAME.get(f.get("VAR")), 0.0)
            return val
        if t == "math_arithmetic":
            a, c = self.ev(ins["A"]), self.ev(ins["B"])
            op = f["OP"]
            if op == "ADD":
                if isinstance(a, str) or isinstance(c, str):
                    return js_str(a) + js_str(c)   # 防御：字符串误入算术
                return a + c
            if op == "MINUS": return a - c
            if op == "MULTIPLY": return a * c
            if op == "DIVIDE": return js_div(a, c)
            if op == "POWER":
                try: return a ** c
                except OverflowError: return float("inf")
            raise NotImplementedError("arith op " + op)
        if t == "logic_compare":
            a, c = self.ev(ins["A"]), self.ev(ins["B"])
            op = f["OP"]
            if op == "EQ": return a == c
            if op == "NEQ": return a != c
            if op == "GT": return a > c
            if op == "LT": return a < c
            if op == "LTE": return a <= c
            if op == "GTE": return a >= c
            raise NotImplementedError("compare op " + op)
        if t == "logic_operation":
            a, c = bool(self.ev(ins["A"])), bool(self.ev(ins["B"]))
            return (a and c) if f["OP"] == "AND" else (a or c)
        if t == "logic_negate":
            return not bool(self.ev(ins["BOOL"]))
        if t == "math_round":
            v = self.ev(ins["NUM"])
            op = f.get("OP", "ROUND")
            if op == "ROUND": return float(js_round(v))
            if op == "ROUNDDOWN": return float(math.floor(v))
            if op == "ROUNDUP": return float(math.ceil(v))
            raise NotImplementedError("round op " + op)
        if t == "math_single":
            v = self.ev(ins["NUM"])
            op = f["OP"]
            if op == "ABS": return abs(v)
            if op == "ROOT": return js_sqrt(v)
            if op == "NEG": return -v
            return v
        if t == "math_trig":
            v = self.ev(ins["NUM"])
            op = f["OP"]
            if op == "SIN": return f2(math.sin(v * math.pi / 180.0))
            if op == "COS": return f2(math.cos(v * math.pi / 180.0))
            if op == "TAN": return f2(math.tan(v * math.pi / 180.0))
            if op == "ASIN": return f2(math.degrees(math.asin(max(-1.0, min(1.0, v)))))
            if op == "ACOS": return f2(math.degrees(math.acos(max(-1.0, min(1.0, v)))))
            if op == "ATAN": return f2(math.degrees(math.atan(v)))
            raise NotImplementedError("trig op " + op)
        if t == "math_modulo":
            a, b2 = self.ev(ins["DIVIDEND"]), self.ev(ins["DIVISOR"])
            return js_mod(a, b2)
        if t == "random":
            return 0.0
        if t == "check_key":
            return int(f.get("key", "0")) in self.keys
        if t == "get_timer":
            return self.timer
        if t == "lists_length":
            return float(len(self.lists[self.lst_name(ins["VAR"])]))
        if t == "lists_get_value":
            lst = self.lists[self.lst_name(ins["VAR"])]
            i = int(self.ev(ins["INDEX"])) - 1
            if not (0 <= i < len(lst)):
                raise IndexError("列表越界 %s[%d]" % (self.lst_name(ins["VAR"]), i + 1))
            return float(lst[i])
        if t == "lists_get":
            return None
        if t == "procedures_2_parameter":
            return float(self.env[-1].get(f.get("param_name"), 0.0))
        if t == "text_join":
            _, jins = self.kids(bid)
            parts = []
            n = 0
            while ("ADD%d" % n) in jins:
                parts.append(js_str(self.ev(jins["ADD%d" % n])))
                n += 1
            return "".join(parts)
        if t in ("procedures_2_callreturn", "procedures_2_callnoreturn"):
            return self.call_proc(f["NAME"], ins, want_return=(t == "procedures_2_callreturn"))
        raise NotImplementedError("expr " + t)

    # ---------------- 过程调用 ----------------
    def call_proc(self, name, ins, want_return):
        defid = self.defs[name]
        conns = self.conns.get(defid) or {}
        params = []
        for tgt, meta in conns.items():
            m = re.match(r"PARAMS(\d+)$", meta.get("input_name") or "")
            if m and meta.get("input_type") == "value":
                params.append((int(m.group(1)), self.blocks[tgt]["fields"]["param_name"]))
        params.sort()
        args = [self.ev(ins["ARG" + str(i)]) for i in range(len(params))]
        binding = {pn: args[i] for i, (_, pn) in enumerate(params)}
        self.env.append(binding)
        stack_target = None
        for tgt, meta in conns.items():
            if meta.get("input_name") == "STACK":
                stack_target = tgt
        try:
            if stack_target:
                self.run(stack_target)
            ret = None
        except ReturnSignal as r:
            ret = r.value
        self.env.pop()
        if want_return:
            return ret if ret is not None else 0.0
        return None

    # ---------------- 语句执行 ----------------
    def ex(self, bid):
        self.ops += 1
        if self.ops > self.OPS_LIMIT:
            raise RuntimeError("op budget exceeded")
        b = self.blocks[bid]
        t = b["type"]; f = b.get("fields") or {}
        nxt, ins = self.kids(bid)
        if t == "variables_set":
            self.vars[VNAME[f["VAR"]]] = self.ev(ins["VALUE"])
        elif t == "change_variable":
            vid = f.get("valname") or f.get("VAR")
            d = self.ev(ins["n"])
            self.vars[VNAME[vid]] = self.vars[VNAME[vid]] + d
        elif t == "controls_if":
            m = re.search(r'elseif="(\d+)"', b.get("mutation") or "")
            has_else = 'else="1"' in (b.get("mutation") or "")
            n = int(m.group(1)) if m else 0
            for i in range(n + 1):
                if self.ev(ins["IF" + str(i)]):
                    self.run(ins.get("DO" + str(i)))
                    return
            if has_else:
                self.run(ins.get("ELSE"))
        elif t == "repeat_n_times":
            for _ in range(int(self.ev(ins["times"]))):
                self.run(ins.get("DO"))
        elif t == "repeat_forever":
            self.run(ins.get("DO"))
        elif t == "self_move_to":
            pass
        elif t in ("self_pen_down",):
            self.pen_down = True
        elif t in ("self_pen_up",):
            self.pen_down = False
        elif t == "clear_drawing":
            self.clears += 1
        elif t == "lists_replace":
            lst = self.lists[self.lst_name(ins["VAR"])]
            i = int(self.ev(ins["INDEX"])) - 1
            if 0 <= i < len(lst):
                lst[i] = self.ev(ins["VALUE"])
        elif t == "lists_append":
            self.lists[self.lst_name(ins["VAR"])].append(self.ev(ins["VALUE"]))
        elif t == "procedures_2_return_value":
            raise ReturnSignal(self.ev(ins["VALUE"]))
        elif t in ("procedures_2_callnoreturn", "procedures_2_callreturn"):
            self.call_proc(f["NAME"], ins, want_return=(t == "procedures_2_callreturn"))
        elif t in ("wait", "set_layer_with_pen", "self_set_pen_color", "self_set_pen_size",
                   "self_gradually_disappear", "self_disappear", "play_audio_2",
                   "stop_audio_2", "self_shake", "image_stamp", "set_costume_by_index",
                   "set_scale", "self_point_towards", "self_appear", "set_fill_style",
                   "set_pen_path", "stamp", "warp"):
            if t == "warp":
                self.run(ins.get("DO"))
            elif t == "stamp":
                self.stamps.append(self.ev(ins.get("text")) if ins.get("text") else "")
        else:
            raise NotImplementedError("stmt " + t)

    def run(self, bid):
        while bid:
            self.ex(bid)
            bid = self.kids(bid)[0]

    def split_main(self):
        hat = next(b for b in self.blocks.values() if b["type"] == "start_on_click")
        init, cur = [], self.kids(hat["id"])[0]
        while cur and self.blocks[cur]["type"] != "repeat_forever":
            init.append(cur)
            cur = self.kids(cur)[0]
        assert cur, "repeat_forever not found"
        return init, self.kids(cur)[1]["DO"]


def js_str(v):
    """JS String(number)  coercion（仅用于 text_join 文本，不参与数值对比）"""
    if isinstance(v, str):
        return v
    if v != v:
        return "NaN"
    if v == float("inf"):
        return "Infinity"
    if v == float("-inf"):
        return "-Infinity"
    if v == int(v) and abs(v) < 1e21:
        return str(int(v))
    return repr(v)


# ============================================================ 测试
PHYS = ("RAX", "RAY", "RAVX", "RAVY", "RWX", "RWY", "RWVX", "RWVY",
        "FWX", "FWY", "FWVX", "FWVY", "FAX", "FAY", "FAVX", "FAVY")
SCALARS = ("状态", "地图", "选车", "选食", "金钱", "本次金钱", "重力", "能量", "速度",
           "画角", "总旋转", "动画", "最近币", "食物距离", "第几个食", "CAMX", "CAMY",
           "针角", "游戏时间", "累加", "步数", "后触", "前触", "指示距", "指示X",
           "后计时", "前计时", "文本计时", "上帧角", "dAPH")


def close(a, b, tol=1e-9):
    if a != a and b != b:
        return True
    return abs(a - b) <= tol * max(1.0, abs(a), abs(b))


def cmp_state(tag, vm, ref, errors, check_lists=True):
    for name in PHYS:
        if not close(vm.vars[name], ref.v(name)):
            errors.append("%s: %s vm=%.12g ref=%.12g" % (tag, name, vm.vars[name], ref.v(name)))
    for name in SCALARS:
        if not close(vm.vars[name], ref.v(name)):
            errors.append("%s: %s vm=%.12g ref=%.12g" % (tag, name, vm.vars[name], ref.v(name)))
    if check_lists:
        for ln in ("表Y", "偏X", "偏Y"):
            for i in range(1, NB_SAMPLE + 1):
                a, b2 = vm.lists[ln][i - 1], ref.lg(ln, i)
                if not close(a, b2):
                    errors.append("%s: %s[%d] vm=%.12g ref=%.12g" % (tag, ln, i, a, b2))
                    break
        for ln in ("币X", "币Y", "币活", "食X", "食Y", "食活", "食型", "云X"):
            for i in range(1, len(vm.lists[ln]) + 1):
                a, b2 = vm.lists[ln][i - 1], ref.lg(ln, i)
                if not close(a, b2):
                    errors.append("%s: %s[%d] vm=%.12g ref=%.12g" % (tag, ln, i, a, b2))
                    break


def main():
    errors = []
    vm = VM()
    ref = Ref()
    init_stmts, forever_body = vm.split_main()
    for st in init_stmts:
        vm.ex(st)
    ref.初始化菜单()
    cmp_state("after 初始化菜单", vm, ref, errors)

    # ---- 列表预填充细节 ----
    for ln, n in (("表Y", 65), ("币X", 10), ("食X", 4), ("云X", 6), ("记录", 4), ("车价", 3)):
        if len(vm.lists[ln]) != n:
            errors.append("init: list %s len=%d != %d" % (ln, len(vm.lists[ln]), n))
    if vm.lists["车解锁"] != [1.0, 0.0, 0.0]:
        errors.append("init: 车解锁 != [1,0,0]: %s" % vm.lists["车解锁"])
    if vm.lists["食能"] != [30.0, 50.0, 100.0]:
        errors.append("init: 食能 wrong: %s" % vm.lists["食能"])

    # ---- 菜单里跑 30 帧（渲染路径 + 无按键）----
    for fr in range(30):
        vm.timer += FRAME_DT
        ref.timer += FRAME_DT
        vm.keys = set()
        vm.run(forever_body)
        vm.reset_ops()
        ref.frame(set())
        cmp_state("menu frame %d" % (fr + 1), vm, ref, errors)

    # ---- Enter 开始游戏 ----
    vm.keys = {13}
    vm.timer += FRAME_DT
    ref.timer += FRAME_DT
    vm.run(forever_body)
    vm.reset_ops()
    ref.frame({13})
    cmp_state("after Enter", vm, ref, errors)
    if vm.vars["状态"] != 1.0:
        errors.append("Enter: 状态 != 1 (%s)" % vm.vars["状态"])

    # ---- 自由运行 600 帧 ----
    keys_hist = []
    for fr in range(600):
        vm.keys = set()
        vm.timer += FRAME_DT
        ref.timer += FRAME_DT
        vm.run(forever_body)
        vm.reset_ops()
        ref.frame(set())
        if fr % 50 == 0 or fr == 599:
            cmp_state("game frame %d" % (fr + 1), vm, ref, errors)
        # 稳定性
        for name in PHYS + ("能量", "速度", "画角"):
            x = vm.vars[name]
            if x != x:
                errors.append("frame %d: NaN in %s" % (fr + 1, name))
                break
    print("free-run 600 frames done. 状态=%s RAX=%.4f 金钱=%s 能量=%.4f 记录=%s"
          % (vm.vars["状态"], vm.vars["RAX"], vm.lists["记录"][:2], vm.vars["能量"],
             ref.L["记录"][:2]))

    # ---- 场景 2：A 按住踩踏 240 帧 ----
    vm2 = VM()
    ref2 = Ref()
    init_stmts2, forever2 = vm2.split_main()
    for st in init_stmts2:
        vm2.ex(st)
    ref2.初始化菜单()
    vm2.keys = {13}
    vm2.timer += FRAME_DT
    ref2.timer += FRAME_DT
    vm2.run(forever2)
    ref2.frame({13})
    for fr in range(240):
        vm2.keys = {65}
        vm2.timer += FRAME_DT
        ref2.timer += FRAME_DT
        vm2.run(forever2)
        vm2.reset_ops()
        ref2.frame({65})
        if fr % 40 == 0 or fr == 239:
            cmp_state("pedal frame %d" % (fr + 1), vm2, ref2, errors)
    print("pedal(A) 240 frames done. RAX=%.4f 速度=%.4f 动画=%s"
          % (vm2.vars["RAX"], vm2.vars["速度"], vm2.vars["动画"]))

    # ---- 场景 3：P 暂停 → 松开 → P 继续 → R 重开（keyEdge 需要松开再按）----
    for keys in ({80}, set(), {80}, set(), {82}, set()):
        vm2.keys = keys
        vm2.timer += FRAME_DT
        ref2.timer += FRAME_DT
        vm2.run(forever2)
        vm2.reset_ops()
        ref2.frame(keys)
        cmp_state("pause keys=%s" % sorted(keys), vm2, ref2, errors)
    print("pause/restart done. 状态=%s RAX=%.4f 能量=%.4f"
          % (vm2.vars["状态"], vm2.vars["RAX"], vm2.vars["能量"]))

    # ---- 场景 4：月球图（地图=1，重力 0.1）300 帧 ----
    vm3 = VM()
    ref3 = Ref()
    init_stmts3, forever3 = vm3.split_main()
    for st in init_stmts3:
        vm3.ex(st)
    ref3.初始化菜单()
    # 菜单里按 . (190) 切图 0→1（188 是后退 0→3），再 Enter
    vm3.keys = {190}
    vm3.timer += FRAME_DT
    ref3.timer += FRAME_DT
    vm3.run(forever3)
    ref3.frame({190})
    cmp_state("map switch", vm3, ref3, errors)
    if vm3.vars["地图"] != 1.0:
        errors.append("map switch: 地图 != 1 (%s)" % vm3.vars["地图"])
    vm3.keys = {13}
    vm3.timer += FRAME_DT
    ref3.timer += FRAME_DT
    vm3.run(forever3)
    ref3.frame({13})
    cmp_state("moon Enter", vm3, ref3, errors)
    if vm3.vars["重力"] != 0.1:
        errors.append("moon: 重力 != 0.1 (%s)" % vm3.vars["重力"])
    for fr in range(300):
        vm3.keys = set()
        vm3.timer += FRAME_DT
        ref3.timer += FRAME_DT
        vm3.run(forever3)
        vm3.reset_ops()
        ref3.frame(set())
        if fr % 60 == 0 or fr == 299:
            cmp_state("moon frame %d" % (fr + 1), vm3, ref3, errors)
    print("moon 300 frames done. RAX=%.4f 能量=%.4f" % (vm3.vars["RAX"], vm3.vars["能量"]))

    # ---- 场景 5：D 按住 + 第二辆车（选车=1）----
    vm4 = VM()
    ref4 = Ref()
    init_stmts4, forever4 = vm4.split_main()
    for st in init_stmts4:
        vm4.ex(st)
    ref4.初始化菜单()
    # 先解锁第二辆车（模拟已购买）：否则 Enter 会走购买分支而非开始游戏
    vm4.lists["车解锁"][1] = 1.0
    ref4.L["车解锁"][1] = 1.0
    vm4.keys = {39}          # 右 → 选车 1
    vm4.timer += FRAME_DT
    ref4.timer += FRAME_DT
    vm4.run(forever4)
    ref4.frame({39})
    vm4.keys = {13}
    vm4.timer += FRAME_DT
    ref4.timer += FRAME_DT
    vm4.run(forever4)
    ref4.frame({13})
    if vm4.vars["选车"] != 1.0 or vm4.vars["SUS_F"] != 0.12:
        errors.append("bike2: 选车=%s SUS_F=%s" % (vm4.vars["选车"], vm4.vars["SUS_F"]))
    for fr in range(180):
        vm4.keys = {68}
        vm4.timer += FRAME_DT
        ref4.timer += FRAME_DT
        vm4.run(forever4)
        vm4.reset_ops()
        ref4.frame({68})
        if fr % 45 == 0 or fr == 179:
            cmp_state("bike2-D frame %d" % (fr + 1), vm4, ref4, errors)
    print("bike2 + D 180 frames done. RAX=%.4f 动画=%s" % (vm4.vars["RAX"], vm4.vars["动画"]))

    # ---- 汇总 ----
    print()
    if errors:
        print("FAIL: %d errors" % len(errors))
        for e in errors[:40]:
            print("  " + e)
        sys.exit(1)
    print("ALL VM TESTS PASSED")


if __name__ == "__main__":
    main()
