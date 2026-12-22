# 跨组产物契约

两组之间只通过这里约定的文件对接，字段没定下来之前不要互相读对方代码。

## 作业 1 → 作业 2：设计规格

- 文件位置：`assignment-1/outputs/design-spec.json`
- 作业 2 独立演示时的样例：`assignment-2/samples/design-specs/`

### 字段（先按这个搭，缺的字段在组内商量后补到这里）

```json
{
  "spec_id": "规格编号",
  "title": "项目名称",
  "goal": "要做成什么，一句话",
  "requirements": [
    {
      "id": "需求编号",
      "text": "需求正文（EARS）",
      "priority": "must | should | may",
      "acceptance": ["GIVEN ... WHEN ... THEN ..."]
    }
  ],
  "tasks": [
    {
      "task_id": "任务编号",
      "name": "任务名",
      "depends_on": ["依赖的任务编号"],
      "description": "这个任务要做什么"
    }
  ],
  "acceptance": ["验收标准"]
}
```

> **`requirements` 的口径（2026-12-19 变更，作业2 S1 模板）**：从「字符串数组」改成
> **对象数组**，每条带 `id / text / priority / acceptance`，需求编号沿用 `requirement-spec.json` 的编号。
> 这么改是因为作业2 要靠 `id` 把设计任务回指到需求，靠 `acceptance` 判断这条需求能不能判定。
>
> **历史产物仍是字符串数组**（2026-12-19 之前跑的那份就是）。消费方（作业2 的 S1 校验、
> 作业3 的 `handoff.py`）**两种都要收**，否则旧运行记录会从列表里凭空消失——
> 这类"校验口径漂移"不抛异常，只让产物消失，最难查。

## 作业 1 → 作业 3：前端样式与提示词结构（可选产物，不改上面的 6 字段契约）

作业1 新增三个**可选**产物。它们是「多给的东西」，不接也不影响作业2、作业3 的既有流程；
但接了就能解决「不同实现者、不同电脑、不同次数跑出来，界面长得不一样」的问题。

- 文件位置：`assignment-1/outputs/`（或 `runs/web/<run_id>/`）
- **不改动 `design-spec.json`**：顶层仍然严格是 `spec_id / title / goal / requirements / tasks / acceptance` 六个字段，
  作业2 的 S1 校验与作业3 的 handoff 校验都不受影响。

| 文件 | 给谁看 | 关键内容 |
|---|---|---|
| `frontend-spec.json` | 作业3 的前端输入 | `id` `name` `version` `asset` `asset_sha256` `fingerprint` `principles` `tokens{light,dark}` `components[]` `layout` `rules[]` `a11y[]` |
| `frontend-style.css` | 作业3 直接引用 | 一份写死的样式表，贴进实现即可，不改一个字 |
| `prompt-spec.json` | 作业3 展示「想法怎么被理解的」 | `brief_id` `intent` `actors` `scenarios` `capabilities[]` `constraints` `out_of_scope` `ambiguities` `questions` `structured_prompt` |

三条使用约定：

1. **样式是固定的不是生成的**：`frontend-spec.json` 的 `fingerprint` 是这份契约的指纹，同一份设计系统永远是同一个指纹；
   两次运行的产物可以逐字比对。下游只允许引用里面的 token 与组件配方，**不许自己发明色值、圆角与阴影**。
2. **照抄 `frontend-style.css`**：不要重新生成一份「差不多的」样式，那正是成果随机的原因。
3. **可选**：作业3 不读这三个文件也能照常工作；读了就能把前端样式对齐到同一副样子。

### 作业3 读前端契约的约定

- `frontend-style.css` 与 `assignment-1/assets/design-system.css` **是同一份内容、同一份字节**，
  `frontend-spec.json` 的 `asset_sha256` 就是它的 sha256（`6d2198a3…`）——作业3 可以直接比对，不用问作业1 要。
  两份文件统一用 **LF 行尾**，所以哈希对原始字节成立，不存在「换行符不同导致哈希对不上」的问题。
- `design-spec.trace.json` 里也带一份 `frontend` 段（同一份契约，嵌在设计规格内部），
  作业3 只想读一个文件时从那里取即可。
- 指纹算法：作业1 的 `src/frontend_spec.py` 从 token 与硬性规则算出 sha256，
  作业3 **不要自己重算**，直接读 `fingerprint` 字段做比对。

## 运行记录（供作业 3 展示）

- 事件流：每条记录一行 JSON，放到对应组的 `outputs/` 下，文件名组内定。
- 至少记录：时间、阶段、任务/智能体、动作、结果、是否调用了模型。
- 字段名以规范文档 7.2 为准：`ts / stage / actor / action / result / model_called / model / mode`；可另加 `run_id`、`seq` 等不冲突字段。
- `stage` 取值（2026-12-10 增补）：
  - 规范 7.2 已列：`solution-gen | convergence | review | decompose | orchestrate | execute | integrate | test`
  - **作业1 新增两个内部阶段**：`requirement`（需求规格）、`design`（设计规格）。
    作业3 只认原有取值时忽略这两类即可，不影响展示主流程；要完整回放作业1 请一并接收。
  - 事件流由产生方追加写，消费方只读。

## 约定

- 文件名用小写英文加连字符，不出现中文和空格。
- 产物里不写绝对路径，引用别的组只用相对路径。
- 字段有改动，先改这份契约，再通知对接组。
