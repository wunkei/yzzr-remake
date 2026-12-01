# 火山地面火焰的源代码依据

本次确认并迁移的是熔岩魔释放的火图腾。火焰落地后仍有攻击判定，踩入会掉血；它不是整片地图地板按固定间隔扣血。

## 来源

- `yzzr_all_swf/Enemy7_v2.swf` SHA-256：`4acf94cd4ed962c49ada5ae6ab4d271778dbe97d7fb0acc10ca316481f671508`。
- 该包的 `src/Skin/EnemyBoss7.as:18–25`：`otherGoTo("攻击3")` 添加 10 个 `火图腾`。
- 该包的 `src/other/天火术.as:38–55`：继承释放者的攻击参数，将对象移到世界特效层，`y = 520`、`x = Math.random() * 1500 + 50`。这个 override 没有对特效执行方向翻转。
- 火图腾为 SWF symbol 37，共 43 帧；第 1 帧标签为“运行”，第 40 帧为“结束”。它内部的 symbol 16 是 `src.HitXX`。
- v19200 `src/Main.as` 设置逻辑帧率 27。原始位置、动画注册点与攻击矩形由 `tools/build_volcano_enemies.py` 从 SWF 读取，记录于 `enemies.json` 的 `volcano_fire_totem`。

## 判定与生命周期

第 1–19 帧为预警，尚无 HitXX。第 20–27 帧攻击矩形随火焰下落；第 28–39 帧火焰到达地面，仍能命中玩家。第 40–43 帧收尾时已移除攻击矩形。

第 20–39 帧保持同一个 depth 1 的 HitXX 实例。v19200 `src/HitXX.as:333–374` 用 `objArr` 记录已经碰到的玩家，因此每枚火图腾只对同一玩家判定一次，不应每个渲染帧重复扣血。一次碰撞被玩家无敌状态拒绝时也会记录该玩家。独立火图腾分别记录命中，不共享冷却。

伤害对象来自怪物技能；不是 `Player.HpXX2`、`Hit3000`，也不是 `HPdown.Open`。后者只负责飘字。本次火图腾捕获怪物的攻击伤害和破魔属性，经 `monster_system.source_enemy_damage` 复现 `Player.HpXX` 的逐步整数截断、防御、2%–5%随机附伤及魔抗比例，再进入现有 `Player.take_hit` 路径，保留技能无敌、受击、击退和死亡处理。火图腾的攻击次数是 1；完整的通用装备特殊减伤/被动仍由通用战斗系统负责。

`volcano_hazards.py` 按原始 27 帧推进并检测跨越的攻击帧，防止渲染帧率下降时漏掉攻击窗口。每个房间独立创建，换图清理；释放者死亡后已释放的火焰仍完成自己的时间轴。

## 静态地面检查

`yzzr_all_swf/Map7.swf` SHA-256：`d74643365bc1b85ea290af111225cc28b932d3f305811d5e7e2fc50dee546b63`。

五个 `Map_7_1` 至 `Map_7_5` 类均直接继承 `src.Map`，没有自定义扣血代码。五个 `_Data` 类仅声明 `Data1` 碰撞图，没有独立的 `Data2` 伤害层。该包的 SymbolClass 中没有 HitXX、Fly 或地形伤害子类。

递归检查 258 帧的 `moveChild`（symbol 14）发现它只引用地形 shape 11、80 帧空时间轴 symbol 12 和单帧空时间轴 symbol 13。此显示树没有攻击框；Map7 的标签中也没有 AS2 DoAction 脚本。

v19200 `src/Player.as`、`src/Map.as` 中没有针对关卡 7 的地面扣血分支。旧 Map7 包内的 Player/Map 同样没有发现该逻辑，因此未加入没有源码依据的“站在任何地面持续失血”规则。

## 验证

`python -m unittest tests.test_volcano_hazards -v` 检查十枚火焰的生成与去重、预警/坠落/地面/结束窗口、站地受伤、跳出攻击范围、空中被落火击中、技能无敌、低帧率不漏判、死亡与清理，以及 1 倍、1.5 倍和 2 倍绘制注册点。
