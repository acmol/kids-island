# 目标 #735 设计与实现记录：启蒙岛全站关卡统一多知识点 Meta、权威大纲字库与覆盖度统计

## 1. 背景与用户原始诉求

围绕属主关于「每关具备结构化 Meta 属性（类别 + 多知识点）」「权威知识点总清单与覆盖度诊断」「对标教育部与统编版一二年级识字大纲」「合法合规开源教学素材调研」以及「1 Mbps 弱网首屏不加载全部素材」共 6 条核心原话诉求，本方案在 `acmol/kids-island` 落地了完整的元数据底座与按需统计能力。

## 2. 核心设计决策

| 议题 | 采纳方案 | 理由与权衡 |
|---|---|---|
| 多知识点结构 | `LessonMeta.knowledge_points: list[str]`（非空去重数组） | 满足「当然不可能不只是一个知识点」，同时兼顾综合关/复习关多对多覆盖统计 |
| 与 #714 互通 | `knowledge_catalog.json` 每条知识点显式带 `domain` + `skill_tag`，提供 `skill_key_for_lesson()` 生成 `skill:<domain>:<skill_tag>:<difficulty>` | 避免两套知识点命名割裂，#714 星星衰减与细颗粒度学习档案可直接复用 |
| 1 Mbps 弱网按需加载 | `knowledge_catalog.json` 与 1600 字 `hanzi_curriculum.json` 纯后端存储，严禁打进前端包或首屏请求；覆盖度接口默认仅返轻量摘要（缺字只给前 24 样本），点选学段才分页拉取 `/api/knowledge/hanzi` | 首页 `boot()` 零膨胀、不抢占实时语音通话带宽 |
| 向后兼容与数据安全 | `Lesson.meta` 设为可选；`stage.show` 维持原有 8 键契约；SQLite `dynamic_lessons` 启动期幂等 `ALTER TABLE ADD COLUMN meta_json` | 100% 兼容旧测试、旧动态关与 `/data/kids.db` 既有星星及历史数据 |
| 版权合规 | 课标字目基于教育部公开教育事实自建；开源素材仅选 MIT / ISC / CC-BY-4.0 / CC-BY-SA-4.0 / ARPL，明确排除 AGPL-3.0 仓库与商用教材扫描件 | 避免强传染协议与版权风险 |

## 3. 关键文件清单

- `docs/curriculum-standards.md`：权威分龄/分年级教学大纲对标与合法合规开源素材清单
- `backend/data/knowledge_catalog.json`：8 大类别、7 个学段、81 个权威知识点总清单
- `backend/data/hanzi_curriculum.json`：学前 64 字 + 统编版一上 300 / 一下 403 / 二上 477 / 二下 459（一二年级去重累计 1600 字）
- `backend/app/knowledge.py`：`LessonMeta` 模型、校验器、覆盖度与按需识字统计引擎
- `backend/app/courses.py` / `db.py` / `main.py` / `site.json`：后端模型、SQLite 幂等迁移、API 与站点只读能力声明
- `courses/**` & `curriculum/age-4-5.yaml` & `generator/{build_course,validator}.py`：全站 119 节内置关卡逐关补齐多知识点 Meta 与编译器守卫
- `frontend/{app.js,styles.css}`：选课抽屉难度/知识点徽章、家长看板按需覆盖度卡片与懒加载缺字查看
- `tools/check_knowledge_coverage.py`：CLI 校验与覆盖度报告工具
- `backend/tests/test_knowledge_meta.py` & `frontend_tests/test_knowledge_meta_e2e.py`：全量后端守卫与 Playwright 无头浏览器 E2E
