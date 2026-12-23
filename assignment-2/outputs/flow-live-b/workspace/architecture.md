# 架构设计：网页版待办清单（静态三件套）

## 文件职责划分

| 文件名       | 职责                                                                 | 依赖关系         |
|--------------|----------------------------------------------------------------------|--------------------|
| `index.html` | 声明页面结构：任务输入表单、`<ul id="task-list">`容器、计数区、脚本引用 | 无（入口 HTML）    |
| `styles.css` | 定义视觉样式：布局流、任务项 `.task-item`、完成态 `.completed`、响应式断点 | 仅被 `index.html` 引用 |
| `app.js`     | 实现全部交互逻辑与持久化：监听表单提交/点击事件，读写 `localStorage` 中的 `todos` JSON 数组 | 依赖 `index.html` DOM 结构 |

## 数据结构（localStorage）

- **键名**：`"todos"`
- **值类型**：`Array<TodoItem>`
- **TodoItem 结构**：
  ```json
  {
    "id": "string (UUID v4)",
    "text": "string (non-empty, trimmed)",
    "completed": "boolean",
    "createdAt": "ISO 8601 string (e.g. \"2024-05-20T10:30:00Z\")"
  }
  ```

## 接口约定

### DOM 元素 ID（`app.js` 依赖的稳定锚点）
- `#new-task-input`: `<input>` 元素，用于获取新任务文本  
- `#add-task-form`: `<form>` 元素，监听 `submit` 事件  
- `#task-list`: `<ul>` 元素，动态插入/更新 `<li class="task-item">`  
- `#task-count`: `<span>` 元素，显示“剩余 X 项”  
- `#clear-completed-btn`: `<button>` 元素，监听 `click` 事件  

### `app.js` 导出函数（供测试/调试调用）
- `loadTodos(): TodoItem[]` —— 从 `localStorage` 解析并返回数组，失败时返回 `[]`  
- `saveTodos(todos: TodoItem[]): void` —— 序列化并存入 `localStorage`，忽略非对象项  
- `addTodo(text: string): boolean` —— 验证非空后添加，成功返回 `true`  
- `toggleTodo(id: string): boolean` —— 切换指定 `id` 任务的 `completed` 状态  
- `deleteTodo(id: string): boolean` —— 删除指定 `id` 任务  
- `clearCompleted(): number` —— 删除所有 `completed: true` 项，返回删除数量  

## 异常与边界处理

- 所有 `localStorage` 操作包裹 `try/catch`：若不可用（如隐私模式），降级为内存存储并记录 `console.warn`  
- 输入文本自动 `trim()`；空字符串或全空白字符视为无效，不添加任务  
- `toggleTodo` / `deleteTodo` 传入不存在 `id` 时静默失败（返回 `false`），不抛异常  
- 页面加载时立即调用 `render()`，确保 DOM 与 `localStorage` 状态一致  
- 无任何网络请求、无后端依赖，纯前端运行，打开 `index.html` 即可使用。