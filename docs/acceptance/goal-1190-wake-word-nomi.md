# 目标 #1190 验收清单：启蒙岛默认「波波」唤醒词模式 + NOMI 四态视觉 + 显式免唤醒切换

| # | 用户原话（Task #17 · 2027-01-02） | 对应实现 | 验证方式 |
|---|---|---|---|
| 1 | 就我觉得有可能将来是有两种模式可以切，一种是这种，它直接一说话它就能响应的模式。另外一种呢，是说只有提前说了个唤醒词，举个例子说，波波。在开头，有这个开头的才那个触触发给 AI。 | `site.json`（`wake_words: ["波波","宝宝","伯伯","播播"]`）+ `SupaiSdkBridge` 双模式切换（`wake_word` / `free_talk`） | `test_goal1190_wake_word_nomi.py` + `test_goal1190_wake_word_nomi_e2e.py` |
| 2 | 但是我觉得你前面说那个一定时间内免放唤醒这个事有一个很大的问题，就是说有的时候我说了一句话，然后那个 AI 在执行中。然后我同时这个时候旁边小朋友有的时候会同时会去说一个别的话，然后他就一直在听一直在听一直被打断。然后小朋友就一直在等结果，一直没等的时候又又说一句话又被打断。 | `busy` 态暖琥珀专注视觉反馈 + 提示「波波正在忙，有事喊“波波”叫我」，配合 `#1189` 底座执行期屏蔽无唤醒词旁白打断 | `test_goal1190_wake_word_nomi_e2e.py` |
| 3 | 或者是只留一个比较短的这个接话窗口。 | 配置 `reply_window_ms: 6000` 并提供本地超时兜底归位 `standby` | `test_goal1190_wake_word_nomi.py` + `test_goal1190_wake_word_nomi_e2e.py` |
| 4 | 比如说你参考一下蔚来的那个 NOMI。 | `BoboView` 四态光环与转向/思考/倾听活体动效 + 0ms 轻“叮”音（`Sfx.play("wake")`） | `test_goal1190_wake_word_nomi_e2e.py` + 双视口截图 |
| 5 | 他一般会留一个比较短的回复的窗口，特别是有 AI 要问你问题的时候。 | `reply_window` 天蓝倾听光环 + 声波弧 + 「可以直接回答哦」轻提示，到期自动熄灭退回 `standby` | `test_goal1190_wake_word_nomi_e2e.py` |
| 6 | 我觉得默认应该是带唤醒词的这种模式吧。然后但是要加好提示，让用户知道这样能够唤醒它。 | 默认 `voice_trigger_mode: "wake_word"`；首页气泡、底栏胶囊、首次连线 toast 清晰温和引导，零技术黑话、不遮挡主舞台 | `test_goal1190_wake_word_nomi_e2e.py` + iPad/手机双视口截图 |
| 7 | 然后那个也可以用户显示的去开启这个免唤醒模式，但是呢他就要承担这个这个东西了。 | `#talk-layer` 与 `#assistant-diag-panel` 提供显式开关，附直白风险说明并持久化至 `localStorage` | `test_goal1190_wake_word_nomi_e2e.py` + 刷新持久化校验 |
