# 网页版待办清单（静态站点）

一个开箱即用的浏览器内运行的待办清单应用，基于纯前端三件套（`index.html` / `styles.css` / `app.js`）实现，所有数据通过 `localStorage` 持久化，无需服务器。

## ✅ 环境要求

- 任意现代浏览器（Chrome、Firefox、Edge、Safari 最新稳定版）
- 本地文件系统访问权限（用于直接打开 HTML 文件）
- Python 3.8+（仅用于运行测试脚本 `test_web.py`）

## 🚀 使用方式（打开即用）

1. **确保工作目录包含以下三个核心文件**：
   - `index.html`
   - `styles.css`
   - `app.js`

2. **直接在浏览器中打开页面**（任选其一）：
   - 双击 `index.html` 文件
   - 或在终端执行：  
     ```bash
     open index.html        # macOS
     start index.html       # Windows
     xdg-open index.html    # Linux
     ```
   - 或将 `index.html` 拖入已打开的浏览器窗口

> ⚠️ 注意：请勿通过 `file://` URL 在某些浏览器（如 Chrome）中加载时禁用 `localStorage`；若遇功能异常，请改用 `python3 -m http.server 8000` 启动本地服务后访问 `http://localhost:8000`。

## 🔍 验证步骤

### 1. 功能验证（手动）
- 打开 `index.html` 后，页面应显示：
  - 顶部输入框与「添加」按钮
  - 中部任务列表（初始为空）
  - 底部计数区（如“共 0 项，已完成 0 项”）
- 尝试以下操作并确认行为正确：
  - 输入文本 → 点击「添加」→ 新任务出现在列表中，计数更新
  - 点击任务前复选框 → 文字变灰，计数中「已完成」+1
  - 点击任务右侧「×」→ 该项消失，总数 -1
  - 点击「清除已完成」→ 所有已完成任务被移除
  - 刷新页面 → 所有任务状态（含完成标记）仍保留（`localStorage` 持久化生效）

### 2. 自动化测试（推荐）
运行测试脚本验证结构完整性与脚本绑定：

```bash
python3 test_web.py
```

预期输出：
```
✅ 首页存在且可读
✅ <head> 中引用了 styles.css
✅ <body> 底部引用了 app.js
✅ 添加表单元素存在且 id 正确
✅ 任务列表容器存在且 id 为 "todo-list"
✅ 清除已完成按钮存在且 id 为 "clear-completed"
✅ app.js 中事件监听器已绑定（submit/click）
✔ 所有检查通过
```

> 💡 测试脚本 `test_web.py` 基于静态 HTML 解析（无浏览器环境），不依赖 Selenium，轻量可靠。

## ❓ 常见问题

**Q：添加任务后刷新页面，任务消失了？**  
A：检查是否在 Chrome 中直接双击打开（`file://` 协议下部分版本会限制 `localStorage`）。请改用 `python3 -m http.server` 启动本地 HTTP 服务后再访问。

**Q：点击复选框无反应？**  
A：确认 `app.js` 已正确加载（查看浏览器开发者工具 Console 是否报错 `ReferenceError` 或 `404`）；检查 `index.html` 中 `<script src="app.js">` 路径是否拼写正确。

**Q：测试脚本报错 `ModuleNotFoundError: No module named 'bs4'`？**  
A：安装依赖：`pip install beautifulsoup4`

**Q：能否导出/导入任务？**  
A：本版本不支持。所有数据仅保存于当前浏览器的 `localStorage`，换设备或清空缓存即丢失。如需跨设备同步，请参考 `DELIVERY.md` 中的扩展建议。

---

> ✨ 交付物来源：本 README 严格依据需求规格 `REQ-7` 编写，配套产物见 `DELIVERY.md`。