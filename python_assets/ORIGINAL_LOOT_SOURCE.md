# 原版掉落数据与物品工厂

重建命令：`python tools/build_original_loot_data.py`。
生成文件 `python_assets/original_loot.json` 记录每份输入 XML 的相对路径与 SHA-256。
数据来自仓库 `(SWF Data)/binaryData/` 的原版文件，不从现有背包的少量展示物品推断。

## 当前迁移范围

- 运行中森林和火山怪物 ID：1–6、20–23，以及源表中的 100。
- 难度：普通 1、困难 2、英雄 3、炼狱 5；UI 第四星对应源表 5。
- 各怪物完整保留 20 个普通掉落区间、3 个任务品概率、金币、经验、掉落次数。
- 普通装备、宝石、其他道具：17 个掉落池、344 条真实基础物品记录；任务品另存 8 条记录。
- 新手教学、脚本移除、超时/自消失不调用击杀奖励流程。

## 源码依据

代码以 `(SWF Data)/scripts/` 为根：

- `src/Enemy.as:1370` 与 `:1543`：正常伤害、持续伤害造成死亡后立即加金币与经验，然后计算物品掉落。金币飘字不是需要拾取的物品。
- `src/Enemy.as:1797`：装备掉落；次数为 `uint(掉落数量 * GetDOWNxN())`，再加每个已佩戴 25 号称号的一次机会。普通掉落出生在怪物 x±100、y−100。
- `src/Enemy.as:1938`：一次 1–10000 整数抽签，按顺序累加 20 个概率；ID 为 0 的区间和剩余概率都不掉落。不能把现有非零物品权重重新归一化。
- `src/Enemy.as:2061`：存在时间耗尽只置零生命并移除更新；不经过经验、金币、掉落的伤害击杀入口。
- `src/Enemy.as:2671`、`:2706`：任务品使用同一个 1–10000 抽签，依次比较三条各自的概率，不累加。另需任务接取、数量、完成状态门控。
- `src/InitData.as:351`、`:427`：虽然双倍变量值为 2，默认计时器为 0，因此默认 GetDOWNxN 返回 1。
- `com/hotpoint/braveManIII/repository/equip/EquipFactory.as:87`：第二位数字为 1 的掉落 ID 是 `掉落等级` 池编号，在匹配池的原始 XML 顺序中均匀抽取装备基础记录。
- `com/hotpoint/braveManIII/repository/equip/EquipBaseData.as:470`、`:492`、`:578`：随机附加属性权重为 22/22/22/17/17，蓝色选一条，品质 3、4 选两条不同属性；品质≥5 三次允许重复。每条固定和已选随机属性减少 `[0, 原值/10)` 的截断整数；位置 8、9 不具有该属性数组。
- `com/hotpoint/braveManIII/repository/gem/GemFactory.as` 与 `GemBaseData.as:398`、`:422`：第二位数字为 2 的掉落 ID 是宝石池；属性宝石按 16/17/17/17/17/16 权重生成属性，允许重复，不做装备浮动。可堆叠白色属性石使用第一条固定属性。
- `com/hotpoint/braveManIII/repository/other/OtherFactory.as`：首位数字为 6 的普通道具按真实 `编号` 查找，不能按 `掉落等级` 查找。
- `src/obj.as`：原版地面物品下落、按 S/↓ 拾取、满背包保留在地面。由 `world_loot.py` 接入，不由概率模块负责。

## 接口与后续系统边界

`loot_rules.get_enemy_loot_profile` 返回选中难度的源奖励和完整概率行；
`roll_enemy_loot` 返回独立实例 payload，`source_id` 是实际物品编号，`drop_id` 是抽中的掉落编号。
装备 `base_fixed_stats` 与 `random_affix_bounds` 保留源上限，`fixed_stats` 是本次浮动后的固定部分，
`random_affixes` 保留本次逐条附加，`attributes` 是原始顺序的全部属性，`rolled_stats` 是用于装备实际效果的合计。
同一来源装备每次掉落仍需独立背包实例 ID。

任务系统尚未提供接取/完成状态时，`roll_quest_loot` 默认不生成任务品；显式传入外部状态门控后才按源规则抽取。
9 个宠物装备掉落编号仍原样保留概率，列在 `unresolved_drop_ids`；原版把它们直接放入独立宠物背包，当前没有该背包，不能伪造成普通装备或把概率转移给其他物品。
节日活动、悬赏、特殊怪物 4010 的金币地面实体、宠物系统及任务系统本身不在当前关卡迁移范围。
