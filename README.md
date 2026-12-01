# 勇者之刃：Python 三关演示版

这是原 Flash 游戏《勇者之刃》的 Python 迁移版本，包含原版开始界面、城镇、背包、三关战斗及结算。当前只迁移剑士职业和第 1、2、7 关；其他职业和服务器功能尚未开放。

- 开始按钮、存档格、武器选择和城镇 NPC 使用原版悬停/按下素材与点击判定区。按下与释放需要落在同一有效按钮上，模态窗口和画面黑边不穿透。
- 新档从第 1 关开始，通关后依次解锁第 2、7 关。每关普通首次通关开放困难，困难首次通关开放英雄。
- 系统按钮打开原版小菜单，提供画质、暂停、键位设置、保存进度和返回城镇。暂停点击任意画面位置继续。
- 手动保存写入独立的 `python_save_slots.json`，支持八个槽位，保留背包、随机装备、人物属性、解锁、键位及画质。原 Flash 存档不参与读写。

原版角色和武器各有 413 帧，动作标签与帧区间一致，来自 `PlayerMc_X0_v940.swf` 和 `WuQi_X0_v1905.swf`。`tools/extract_swf_timeline.py` 用于生成 `python_assets` 下的时间轴索引。角色使用固定脚底锚点，武器根据站立帧里的手柄注册到手部；动作播放时复用相同帧号。

近战判定读取武器 SWF 中透明的 `HitXX` 子对象：`python_assets/weapon_hitboxes.json` 保存五把剑的逐帧框位置，`tools/extract_weapon_hitboxes.py` 可从 SWF 重建。判定数据以 FFDec 导出的武器帧画布为坐标基准。剑士逐帧动作参数从 `DataX_v1920.swf` 的 `PlayerXML_0` 提取至 `python_assets/original_swordsman_player_frames.json`；技能1–4按原版动作帧、武器有效帧和技能次数结算，并读取冷却、MP 消耗、重力、位移、伤害、挑高、击退和硬直数据。技能2“断空追击”的空中连击和无敌时间也按原版数据驱动。敌人属性、受击框和完整战斗公式仍属于原型近似。

## 第 7 关 · 火山的噩梦

火山已接回 `Map7.swf` 的五张原生 1600×600 子地图、远景视差、前景、地面曲线和传送门。按 v19200 的难度数据加载小恐龙3、小恐龙4、火鸟与熔岩魔，保留开场 4 秒出怪等待、同屏数量、补怪节奏及最后一区击败首领的通关条件。怪物、火球、熔岩柱、火鸟冲击和火图腾使用 `Enemy7_v2.swf` 的原始帧图与注册点。

地面伤害来自熔岩魔的天火术：一次生成 10 枚火图腾，经过预警和下落后，地面火焰仍能命中玩家。每枚火焰对同一玩家只判定一次，跳出火焰攻击框可以避开；空中仍可能撞到下落的火焰。伤害按原版基础攻击、防御、随机附伤和魔抗计算，并保留技能无敌。暂停、打开背包时停止更新，换区域清除旧火焰。已核对的原版静态地板没有定时扣血代码，因此没有额外添加全地面持续失血。

构建工具为 `tools/build_volcano_assets.py`、`tools/build_volcano_encounters.py`、`tools/build_volcano_enemies.py`；素材来源和伤害证据见 `python_assets/volcano/SOURCE.md` 与 `HAZARDS.md`。第五张地图的前景目前保留初始帧；完整装备被动与通用受击位移仍沿用现有战斗系统。

火山五张地图保留可见范围外的原版地面，覆盖两侧刷怪位置。怪物移动及击退按原版根坐标限制在 `-200 … 地图宽度+200`，屏幕内的地形和地图宽度不变。

## 原版物品掉落

已接入当前关卡怪物在普通、困难、英雄、挑战四种数据表下的原版金币、经验、掉落次数和概率表。每次独立抽取 1–10000 的整数，按原表累计区间判定，保留不掉落的概率；装备和宝石从原版池选取具体物品，再生成该物品的随机属性。金币和经验在击杀时结算一次，火鸟自行消失不发奖励。

地面物品使用 `src.obj` 原图及拾取范围，每个 27Hz 逻辑帧下落 10 像素；靠近后按住 `S` / `↓` 拾取。满背包时物品保留在地上；暂停或打开背包会暂停掉落更新。装备各占一格，宝石、材料遵守原版堆叠上限。拾取后的物品在切换区域、回城、重新挑战时保留，未拾取物品随旧区域清除。背包使用原版 `Shop_picNEW` 图标与槽位注册点。

数据出处与系统边界见 `python_assets/ORIGINAL_LOOT_SOURCE.md`、`python_assets/loot/SOURCE.md`。当前装备战斗适配使用生命、魔力、攻击、防御、魔抗、破魔六项最终属性；其他词条与装备技能保留在实例记录中，尚未接入完整战斗效果。人物穿戴外观仍限于已迁移的武器和服装。任务品需要任务状态门控，宠物装备需要独立宠物背包，尚未接入这两套系统。系统菜单的“保存进度”可持久化背包及随机属性；未手动保存的本次进度不会写入槽位。

## 原版交互和二段跳

`system_menu.py` 接入 `Play_Interface.file_mc`、`GameStop` 和 `SetKeyPanel`。键位设置期间冻结游戏；重复绑定会清空旧动作的键位，原版提示要求全部设置后再确认，关闭则放弃本次修改。保存冷却使用原版 800 个 27Hz 逻辑帧。画质选项控制放大时的滤波方式，默认仍为原版分辨率。

二段跳按 `PlayerData.d1=1` 默认开放，复用 `Player.KeyControl` 的次数和位移处理；第二跳保留技能位移，并在起跳位置播放 `newMc_v1840.swf` 的六帧 SCREEN 特效。源码说明分别见 `python_assets/system_menu/SOURCE.md`、`python_assets/double_jump/SOURCE.md` 和 `python_assets/lobby/NPC_BUTTONS.md`。

地图的挑战模式使用独立表 5，依赖原版服务器费用及每日次数配置，当前保留入口但不能进入，不能当作普通的第四颗星。尚未开发的关卡不开放。

## 项目结构

- `main.py`、`character_preview.py`：当前 Python 原型与角色预览入口。
- `python_assets/`：逐帧素材、时间轴、原版动作/技能数据和合成缓存。
- `tools/`：SWF 数据提取、素材构建、校准和检查工具。
- `scripts/`：原版 ActionScript 反编译源码。
- `yzzr_all_swf/`：导入的原版 SWF 文件；其他按版本命名的导出目录仍放在根目录，脚本依赖这些相对路径。
- `prototypes/legacy_core/`：早期独立战斗原型，和当前 `main.py` 分开保存。
- 根目录的存档文件与 `output/` 中的个人文档属于用户数据，不参与源码归类。

原版 `Head` 是矢量子图层，`Player.headFrame` 默认为 1。`tools/build_player_fixed_frames.py` 在临时 SWF 中固定该帧，并用 FFDec 按原始图层变换和画布直接渲染全部 413 帧；保留抗锯齿、遮挡及注册点，不再缩放头部 PNG 或人为调整头颈位置。运行 `python tools/build_player_fixed_frames.py --force` 可重建角色帧，需要 FFDec 和 Java JDK。S4 按原版 `noHead` 隐藏头部子图层，保留被头部遮挡的身体，再叠加时装；运行 `python tools/build_player_headless_frames.py --force` 可重建对应素材。两个工具都只修改临时副本，原 SWF 保持不变。X0 默认白甲逐帧图位于 `python_assets/player_default_armor_frames/`，S4 时装位于 `python_assets/player_s4_costume_frames/`；对应注册点和动作标签记录在各自的时间轴 JSON 文件中，按 `C` 可切换。

## 启动

需要 Python 3 和 Pygame：

```powershell
python -m pip install pygame-ce
python main.py
```

默认使用原版 940×580 窗口和 1:1 素材绘制。`F9` 恢复原生尺寸，`F10` 按系统 DPI 放大，`F12` 使用 2 倍窗口，`F11` 切换全屏。移动按原版 27Hz 逻辑更新，位置在 60Hz 绘制时插值，避免走跑和镜头逐帧跳动。

单独预览人物（白色背景、无敌人和地图）：

```powershell
python character_preview.py
```

运行原版技能逻辑回归测试：

```powershell
python -m unittest discover -s tests -v
```

## 操作

- **开始界面与新档起步**：
  - 鼠标左键点击各按钮与存档槽位（支持 8 个独立存档卡槽）
  - **新存档流程（原版一致）**：
    - 点击空存档槽开启新征程，播放原版卷轴开场序章剧情（可按 `Esc` / `Space` / `Enter` 或点击右上角跳过）
    - 进入原版 `WQ_Interface` 武器选择面板：显示原版四类武器及悬停效果，目前只开放剑士，支持数字键或鼠标选取，按 `R` 重置选择，按 `Enter` / `J` 确认
    - 进入第 888 号【新手指导 · 试炼之地】：按序完成移动、跳跃、普攻三连击、升龙挑击浮空与下劈、冲刺斩击与 `L` 键切武器；迎战 4 批教学怪木桩后顺利结业，保留本次武器配置回到城镇（教学中按 `P` 或 `Esc` 可随时跳过直接进入关卡）
  - `Enter` / `Space` / `J`：快捷确认进入单人游戏
  - `Esc`：关闭当前弹窗或返回上级菜单
- **城镇与关卡战斗**：
  - `A/D` 或方向键：左右移动
  - 相邻两次按下同一个 `A/D` 或方向键，间隔小于 300 毫秒，并按住第二次：原版冲刺（跑速为走速的 1.5 倍，松开方向停止，本身没有冷却）
  - 冲刺中按 `J/Z`：原版“跑攻”特殊普攻（更长攻击距离，冷却为 27 个逻辑帧，即 1 秒）
  - `K`：跳跃；新角色默认拥有二段跳，空中再次按 `K` 重置上升轨迹并播放原版蓝色特效，落地恢复次数。`下＋跳` 按原版仍然起跳
  - `J` 或 `Z`：近战攻击
  - `W` 或 `↑` + `J/Z`：上挑；`S` 或 `↓` + `J/Z`：下斩
  - 靠近地面掉落物并按住 `S` / `↓`：拾取；背包满时留在地面
  - `H`：剑士技能1“魔光闪”
  - `U`：剑士技能2“断空追击”（空中连击浮空）
  - `I`：剑士技能3“风切”（多段御风旋转切割）
  - `O` / `4`：剑士技能4“皇龙霸气斩”（单段高伤强击破硬直）
  - `1` / `2` / `3`：使用快捷物品；技能也可点击技能栏施放
  - 城镇中攻击和技能同样消耗 MP 并等待动作结束；NPC 使用鼠标点击或 `Enter` / `Space` 交互，传送门附近按 `W` / `↑` 出征
  - `L` / `V`：切换五把原版武器（金剑9、金剑11、蓝剑1、蓝剑4、玫瑰剑）
  - `C`：切换默认白甲与 S4 时装
  - `Esc`：关卡中暂停/继续；城镇中关闭当前面板或切换系统菜单。系统菜单内可修改原版按键
  - `F3`：开启/关闭实时攻击判定与受击判定框（Debug Hitboxes）
- **关卡结算与胜负**：
  - 各区域清空后靠近传送门按 `W` / `↑` 继续；最终区域进入原版结算，可重新挑战或返回村庄
  - 第 1、2 关结算后按 `J` / `Enter` 可进入下一已解锁关；第 7 关完成本轮流程
  - 战败后：按 `R` 重新挑战当前关卡，按 `Esc` 返回主菜单

人物预览（`character_preview.py`）里也可用 `1`–`4` 直接查看四段普攻动作，`H`/`U`/`I`/`O` 触发技能1–4，`P` 显示原版逐帧攻击判定框，`L` 切换武器，`C` 切换时装，`B` 在白底与深色背景间切换，`R` 把人物移回画面中央。

## 预烘焙固定帧 Cache（时装与武器组合）

为避免运行时的多图层重复渲染、注册点浮点重算和每帧 CPU 图像翻转，所有时装与武器的组合已通过 `tools/build_character_cache.py` 预烘焙至 `python_assets/character_cache/`：

- 2 套时装（默认白甲、S4 时装）× 5 把武器（金剑9、金剑11、蓝剑1、蓝剑4、玫瑰剑）共 10 组独立组合。
- 每组包含 413 帧预合成透明 PNG 和注册点包围盒偏移清单（`manifest.json`），并在内存中常驻预翻转的左右朝向 Surface。
- 阴影位置与宽度也逐帧预计算；原生及放大窗口共用合成缓存，避免首次播放动作时重复读取身体、装备与武器图片。
- 运行时角色绘制降为单次 Blit，武器与时装切换保留当前动作帧，已解码的组合复用内存缓存。
- 运行 `python tools/build_character_cache.py --force` 可随时重建整套预渲染缓存。

## 武器位置与帧图

在 `main.py` 的 `OriginalCharacterVisual` 中调节 `WEAPON_HAND_ANCHOR`（角色素材画布上的手部锚点），以及 `WEAPON_TUNING` 里每把武器各自的 `scale` 和 `offset`。`offset` 的 X 沿角色朝向移动，Y 向下移动。五把武器初始都使用原始尺寸和零偏移。

原版逐帧 PNG 位于 `WuQi_X0_v1905/sprites/DefineSprite_<编号>_剑蓝<序号>/` 或 `DefineSprite_492_剑金10/`。动作1–4分别是 `47–54`、`55–62`、`63–70`、`71–78` 帧。白底动作总览图在 `python_assets/weapon_previews/`，可用 `python tools/generate_weapon_contact_sheets.py` 重建。部分挥砍特效帧带有不透明黑底；这是导出 PNG 保留了 SWF 特效素材的像素，当前不能当作普通透明背景直接叠加。

武器帧去黑依照 SWF 原始放置记录中的 ADD 混合模式识别光效，避免把深色剑身轮廓误判为黑底，也保留较淡的挥砍尾光。金剑9的剑身从 SWF 原始形状和逐帧矩阵重建，运行时叠回去黑后的攻击帧；`tools/build_gold9_sword_layers.py` 可重建 `python_assets/weapon_layers/gold9_sword/`。独立挥砍特效来自子片段 296，`tools/build_gold9_slash_layers.py` 导出到 `python_assets/weapon_layers/gold9_slash/`，目前仍用于校准，尚未单独接入运行时。`tools/inspect_gold9_timeline.py` 查看子对象和矩阵，`tools/calibrate_gold9_sword_layers.py` 校验剑身图层对齐。运行 `python tools/build_weapon_matte_cache.py` 可重建武器去黑缓存；运行 `python tools/generate_weapon_contact_sheets.py --matte` 可生成白底动作总览。
