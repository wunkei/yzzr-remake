# 火山地图来源

地图素材与碰撞均来自原版 `Map7.swf`，不是城镇占位背景。完整文件 SHA-256 记录在 `maps.json`。

官方游戏加载页为 `https://sda.4399.com/4399swf/upload_swf/ftp7/hanbao/20120222/7/zv19200.htm`，该页加载 `v19200.swf`。其 `TempData.as` 的 `Load.mapArr[7]` 指定同目录下的 `Map7.swf`。下载时需保留加载页 Referer，否则网站会返回一个含 `homeBtn` 的提示 SWF；构建工具会检查五个 `Map_7_*` 符号，拒绝该提示文件。

重建：将原文件保存到 `yzzr_all_swf/Map7.swf`，安装 FFDec 与 Java JDK，然后运行 `python tools/build_volcano_assets.py`。

- `_move`：火光远景，原版 `Map.背景移动` 按镜头的 0.5 倍偏移。
- `map_`：洞窟与地面，跟随世界坐标。
- `moveChild`：前景岩石，显示在人物前。PNG 保留该图层的初始帧。
- 各层固定为世界坐标 `(0,0)` 起始的 1600×600 画布，避免 FFDec 按动画总包围盒导出时平移。
- `_Data.Data1`：原矢量碰撞形状，以原始 `(-400,-200)` 变换转换到世界坐标。`slope_points` 为每个整数 x 对原直线和二次曲线求交的结果；没有新增单向跳台。
- 原版碰撞形状并没有单独的熔岩色块区域。地面伤害应按原版人物逻辑判断，不能从画面颜色推断。
