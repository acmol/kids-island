# 目标 #700 设计文档：启蒙岛「讲故事与科普知识」推倒重构（方向 C）

## 1. 决策与背景
- **用户原话与痛点**：用户明确指出旧版讲故事（`story_theater`）与静态科普图卡（`science_svg`）做得“很挫、很垃圾、很没意思”，经实拍审计证实 14 节旧故事存在几何图形充数、第 2/3 幕空白画框、错误分支死代码、长文字勾选条等根因，12 张静态科普海报零互动。
- **用户拍板（决策 #264）**：选定 **方向 C（推荐组合）**——立刻砍掉旧版故事与静态科普死海报，将全部 12 周科普升级为离线零流量的动手因果实验玩具，并同步衔接已上线的平台 `#699` 常开语音与专属常驻 AI 底座推出全新「AI 实时语音共创绘本剧场」；同时按用户补充原话“有些课程没法选就把几个都做了”，一次性补齐全部 15 个经典动手科普实验与 8 场 AI 共创剧场（`age-4-5` 7 场 + `island` 1 场，总计 26 节新建互动关）。
- **叠加约束**：
  1. **#735 多知识点 Meta**：全站 26 节新建科普/剧场课均 100% 对齐 `backend/data/knowledge_catalog.json` 权威知识点总清单，携带规范 `meta: {category, secondary_categories, knowledge_points(≥2), difficulty, age_range, stage_codes, tags, learning_goals}`，全站自然科学（11/11）、好习惯安全（5/5）、语言表达（6/6）、AI 启蒙（4/4）及 4–5 岁大纲（25/25）覆盖率达 100%；
  2. **1 Mbps 弱网按需懒加载**：首页首屏零模板/零实验媒体预加载（`frontend/sw.js` 仅缓存极简外壳），仅点进具体关卡时按需拉取几十 KB 模板，拟声音效全部采用 Web Audio 本地合成。

## 2. 双新模板架构设计
### 2.1 `science_lab`（动手科普实验台）
- 源文件：`templates_src/science_lab.src.html` → 编译产物 `templates/science_lab.html`（自包含零外链、零 Emoji 字体依赖）。
- 覆盖 15 个零识字、强因果、全手绘 SVG/Canvas 互动实验：`rain_cycle`（造雨）、`float_sink`（浮沉与橡皮泥变船）、`color_mix`（混色）、`brush_teeth`（刷牙除菌）、`tidy_room`（分类整理）、`day_night`（转转地球）、`traffic_safety`（斑马线指挥与防走失）、`rainbow_prism`（七色彩虹折射音阶）、`breath_windmill`（触控深呼吸吹风车冷静，零麦克风吹气能量条）、`ant_trail`（蚂蚁信息素路标）、`seesaw_share`（跷跷板平衡与轮流）、`butterfly_life`（蝴蝶四阶段蜕变）、`dino_dig`（恐龙化石考古）、`digestion_slide`（食物消化能量滑梯）、`rocket_eco`（火箭组装升空与环保分类）。
- `#699` / `#707` / `#713` 深度集成：使用 `Kit.speak` 自动服从通话期静音避让；通过 `kids-island:game_progress` 与 `stage.state` 静默同步实验进度供常驻 AI 随时答疑；响应 `stage.act(ai_comment / show_hint / trigger_step / celebrate / reset)` 及 `Kit.VoiceCall.on("transcript")`。

### 2.2 `ai_theater`（AI 实时语音共创绘本剧场）
- 源文件：`templates_src/ai_theater.src.html` → 编译产物 `templates/ai_theater.html`。
- 全屏手绘动态舞台支持 5 种世界（草地/太空/海底/森林/彩虹）、4 位主角（小熊/恐龙/小兔/小猫）、4 种座驾（挖掘机/火箭/潜艇/帆船）、6 种魔法道具与可点击彩蛋机关（奶酪月球、海底宝箱、挖掘机铲斗等）。
- 实时监听 `Kit.VoiceCall.on("transcript")` 支持孩子张嘴即改剧情，并接受 AI 导演 `stage.act(apply_story_beat / set_world / set_hero / set_vehicle / add_prop / speak_story)`；离线/未开语音时通过底部 4 要素奇思妙想按钮 100% 流畅游玩并记分领星。

## 3. 决策记录（设计实现层面）
- **保留 `templates/story_theater.html` 静态文件但从所有正式课程包与 AI 路由彻底移除**：避免旧书签/极端历史链接直接 404，同时保证任何儿童在 `island` / `age-4-5` 菜单或语音导航中 100% 只进入新版 `science_lab` 与 `ai_theater`。
- **视觉与跨端一致性**：彻底放弃系统 Unicode Emoji，全部实验道具与角色使用白名单手绘内联 SVG，保证 Linux 无头验证、iPad Safari、Android 手机渲染完全一致。
- **核心约束对照**：
  - §7 同步/异步边界：模板交互与 Web Audio 音效 0ms 同步响应，进度静默快照异步上报；
  - §8 手机/iPad 屏幕空间：语音状态胶囊并入舞台顶栏/操作栏，绝不新增占空间的常驻横幅；
  - §9 属主操作不加过度拦截：孩子可自由点击/拖拽/重玩实验与剧场，无多余二次确认弹窗。
