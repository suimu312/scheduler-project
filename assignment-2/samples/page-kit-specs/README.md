# Page Kit：可复用网页渲染内核

这个目录证明一件事：**美化不是某个写死的 HTML，而是一份可复用的确定性能力**。

## 问题

手工做出一个精美页面（如 `outputs/web-archetype-samples/d-dreamflow.html`）只证明了"这一版好看"。
需求换成图书管理、摄影作品集、活动报名时，那套写死的页面完全不适配。项目面对的是**零散需求输入 → 满足要求的成品**，输入内容不可预知。

## 机制

`src/page_kit.py` 把三样东西彻底拆开：

| 层 | 谁决定 | 可否变 | 说明 |
|---|---|---|---|
| 内容 content | 需求 / 规格 | 任意 | 任何业务归一化到统一内容模型：标题、副标题、条目(标题/描述/标签/配图)、统计、心情、寄语、引言 |
| 主题 theme | 程序固化 | 枚举 | CSS 全在代码里（theme preset），模型碰不到；目前 `dreamy-journal` 水彩手账（渐变底/光斑/倾斜卡/胶带/花瓣/拍立得/衬线手写体） |
| 原型 archetype | 程序固化 | 枚举 | 区块布局：`journal` 叙事流（错落日记卡）、`gallery` 画廊（网格视觉卡） |

大模型只产出规格（枚举值 + 内容槽位），程序确定性渲染成静态四件套（HTML/CSS/JS/模型）。
非法主题/原型直接 `ValueError` 拒绝，不猜测、不造假。

## 复现

```bash
# 待办清单（叙事流 + 海边蓝）
python src/page_kit.py --spec samples/page-kit-specs/wander-todo.json --output-dir outputs/pagekit-todo
# 独立书店（画廊 + 黄昏粉）
python src/page_kit.py --spec samples/page-kit-specs/bookstore.json --output-dir outputs/pagekit-bookstore
```

打开两个 `index.html` 可见：同一份 CSS/JS、同一套主题质感，但内容、原型、场景配色完全不同。

## 扩展方向

- **新增内容**：只写规格，不动代码。任何业务先归一到 content 模型。
- **新增主题**：在 `THEMES` 注册一段 CSS，内容层零改动。
- **新增原型**：在 `ARCHETYPES` 注册一个布局 class + 对应 CSS，内容层零改动。
- **接入主流水线**：此前 `web_render.py` 仍是写死的看板结构；本内核是"非看板类网页"的通用能力，二者可按 `page_type` 分流。

回归测试见 `tests/test_iteration_b.py::PageKitReusableWebTest`（主题固化、内容驱动、非法拒绝、原型/场景驱动）。
