"""Stages shared by the title screen and the battle scene."""

import json
from pathlib import Path
from typing import NamedTuple


class Stage(NamedTuple):
    name: str
    boss: str
    background: Path


_MAP_IMAGES = Path(__file__).resolve().parent / "Map0_v1910" / "images"
_MAPS_DIR = Path(__file__).resolve().parent / "python_assets" / "maps"
_ONBOARDING_DIR = Path(__file__).resolve().parent / "python_assets" / "onboarding"
_VOLCANO_DIR = Path(__file__).resolve().parent / "python_assets" / "volcano"
_VOLCANO_MANIFEST = _VOLCANO_DIR / "maps.json"
VOLCANO_MAPS = (
    json.loads(_VOLCANO_MANIFEST.read_text(encoding="utf-8")).get("submaps", {})
    if _VOLCANO_MANIFEST.is_file() else {}
)

# Stage 2 still uses its existing three encounter groups; stages 1 and 7
# traverse each of the five source submaps in order.
STAGE_WAVE_COUNTS = {1: 5, 2: 3, 7: 5}

STAGES = {
    1: Stage(
        "落月之原",
        "BOSS眼镜蛇",
        (_MAPS_DIR / "map_1_1.png") if (_MAPS_DIR / "map_1_1.png").is_file() else (_MAP_IMAGES / "232.png"),
    ),
    2: Stage(
        "落月之森",
        "Boss长脖怪",
        (_MAPS_DIR / "map_2_1.png") if (_MAPS_DIR / "map_2_1.png").is_file() else (_MAP_IMAGES / "555.jpg"),
    ),
}

STAGE_SUBMAPS: dict[int, dict[int, Path]] = {
    1: {sub: _MAPS_DIR / f"map_1_{sub}.png" for sub in range(1, 6)},
    2: {sub: _MAPS_DIR / f"map_2_{sub}.png" for sub in range(1, 6)},
    7: {sub: _VOLCANO_DIR / f"map_7_{sub}.png" for sub in range(1, 6)},
}

# Exact door name ("继续" or "回村") and SWF registration coordinates (x, y) extracted from Map1_v2.swf & Map2_v2.swf
STAGE_SUBMAP_DOORS: dict[tuple[int, int], tuple[str, tuple[float, float]]] = {
    (1, 1): ("继续", (1499.5, 461.1)),
    (1, 2): ("继续", (1420.5, 516.5)),
    (1, 3): ("继续", (1487.5, 517.1)),
    (1, 4): ("继续", (1459.5, 522.1)),
    (1, 5): ("回村", (998.0, 515.1)),
    (2, 1): ("继续", (1435.5, 520.1)),
    (2, 2): ("继续", (1455.5, 524.1)),
    (2, 3): ("继续", (1457.5, 523.1)),
    (2, 4): ("继续", (1433.5, 521.1)),
    (2, 5): ("回村", (991.5, 522.1)),
}
for _sub, _map in VOLCANO_MAPS.items():
    STAGE_SUBMAP_DOORS[(7, int(_sub))] = (_map["door_name"], tuple(_map["door_pos"]))

EXTENDED_STAGES = {
    3: Stage("冰雪废墟", "冰封巨兽", _MAP_IMAGES / "232.png"),
    4: Stage("死亡流沙", "荒漠沙王", _MAP_IMAGES / "555.jpg"),
    5: Stage("万年雪山", "雪山狂猿", _MAP_IMAGES / "232.png"),
    6: Stage("废弃都市", "失控机甲", _MAP_IMAGES / "414.jpg"),
    7: Stage("火山的噩梦", "熔岩魔", _VOLCANO_DIR / "map_7_1.png"),
    8: Stage("堕落城堡", "堕落魔王", _MAP_IMAGES / "414.jpg"),
    9: Stage("幽灵船", "深渊船长", _MAP_IMAGES / "61.jpg"),
    10: Stage("机械城", "钢铁统帅", _MAP_IMAGES / "414.jpg"),
    11: Stage("雪狼巢穴", "极寒狼王", _MAP_IMAGES / "232.png"),
    12: Stage("火之祭坛", "赤炎祭司", _MAP_IMAGES / "555.jpg"),
    13: Stage("暗影城", "暗影魔君", _MAP_IMAGES / "414.jpg"),
    14: Stage("暗夜遗迹", "漆夜统领", _MAP_IMAGES / "232.png"),
    15: Stage("机械试验场", "暴走核心", _MAP_IMAGES / "414.jpg"),
    16: Stage("熔岩城堡", "烈焰暴君", _MAP_IMAGES / "555.jpg"),
    17: Stage("混沌炼狱", "炼狱魔神", _MAP_IMAGES / "414.jpg"),
    18: Stage("星灵擂台", "星灵守护者", _MAP_IMAGES / "232.png"),
    19: Stage("星灵王座", "星河主宰", _MAP_IMAGES / "414.jpg"),
    20: Stage("双子星灵", "双子星使", _MAP_IMAGES / "232.png"),
    21: Stage("巨蟹星灵", "巨蟹战神", _MAP_IMAGES / "61.jpg"),
    51: Stage("艾尔之海", "深海狂鲨", _MAP_IMAGES / "61.jpg"),
    52: Stage("安塔利亚", "海渊魔龙", _MAP_IMAGES / "61.jpg"),
    53: Stage("阿肯色", "潮汐统领", _MAP_IMAGES / "61.jpg"),
    54: Stage("雅利安", "珊瑚女王", _MAP_IMAGES / "61.jpg"),
    55: Stage("奥戈", "深海泰坦", _MAP_IMAGES / "61.jpg"),
    56: Stage("波塞笛亚", "海皇禁卫", _MAP_IMAGES / "61.jpg"),
    57: Stage("密咒魔城", "密咒魔导师", _MAP_IMAGES / "414.jpg"),
    58: Stage("翡翠城", "翡翠海皇", _MAP_IMAGES / "61.jpg"),
    59: Stage("壁纹洞窟", "远古岩魔", _MAP_IMAGES / "414.jpg"),
    60: Stage("神秘方舟", "方舟裁决者", _MAP_IMAGES / "61.jpg"),
    61: Stage("死亡山脉", "骸骨邪龙", _MAP_IMAGES / "555.jpg"),
    62: Stage("死亡峡谷", "深渊死神", _MAP_IMAGES / "414.jpg"),
    81: Stage("亡海遗迹", "亡海狱神", _MAP_IMAGES / "61.jpg"),
    82: Stage("幻海迷城", "幻海魔尊", _MAP_IMAGES / "61.jpg"),
    83: Stage("渊海玉府", "渊海邪帝", _MAP_IMAGES / "61.jpg"),
    84: Stage("碧海魔窟", "碧海霸主", _MAP_IMAGES / "61.jpg"),
    1000: Stage("极限炼狱", "极限魔神", _MAP_IMAGES / "555.jpg"),
    1001: Stage("轮回炼狱", "轮回主宰", _MAP_IMAGES / "414.jpg"),
    4001: Stage("黑暗结界", "结界守卫", _MAP_IMAGES / "414.jpg"),
    4002: Stage("黑暗长廊", "暗黑魔龙", _MAP_IMAGES / "555.jpg"),
    4003: Stage("黑暗广场", "深渊君王", _MAP_IMAGES / "414.jpg"),
    4004: Stage("黑暗废墟", "混沌神使", _MAP_IMAGES / "555.jpg"),
    4005: Stage("黑暗禁地", "时空魔帝", _MAP_IMAGES / "414.jpg"),
}

TUTORIAL_STAGE = Stage("试炼密林", "试炼教官 · 终极傀儡", _ONBOARDING_DIR / "map888.png")
ALL_STAGES = {
    **STAGES,
    **EXTENDED_STAGES,
    888: TUTORIAL_STAGE,
}
