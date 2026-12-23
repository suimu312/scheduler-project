/* ============================================================
   占位数据模块（PLACEHOLDER DATA）
   ------------------------------------------------------------
   这里是骨架里全部"内容"的唯一来源，全部为示例占位，不接任何真实业务。
   后续需求来了：只改这个文件的数据，或新增同结构的数据块，
   index.html 的布局与 styles.css 的样式都不需要动。
   ------------------------------------------------------------
   约定：每个区域一个字段；字段结构见下方注释。
   ============================================================ */
window.FRAMEWORK_DATA = {
  brand: { name: "工作台", sub: "轻量工具 · 框架骨架" },
  avatar: "框",

  // 左侧导航：{ label, icon, count?, active? }
  nav: [
    { label: "全部事项", icon: "i-grid", count: 6, active: true },
    { label: "进行中", icon: "i-clock", count: 2 },
    { label: "已完成", icon: "i-check", count: 1 },
    { label: "已加星", icon: "i-star", count: 2 },
  ],

  // 标题区：{ title, subtitle, action }
  hero: {
    title: "工作台",
    subtitle: "一眼看清要做什么、做到哪了。当前为占位内容，功能待后续逐项填充。",
    action: "新建事项",
  },

  // 统计块：{ label, value, hint?, kind? }
  stats: [
    { label: "事项总数", value: "6", hint: "本清单累计" },
    { label: "进行中", value: "2", hint: "正在推进" },
    { label: "已完成", value: "1", hint: "本周完成", kind: "ok" },
    { label: "完成率", value: "17%", hint: "进度", progress: true },
  ],

  // 内容区标题行
  boardHead: { title: "全部事项", subtitle: "示例占位卡片，用于确认样式与间距" },

  // 卡片：{ title, desc?, pill:{text,tone}, time?, done?, star? }
  cards: [
    { title: "整理季度开支", desc: "把三个月的票据归类，核对总额", pill: { text: "个人", tone: "blue" }, time: "2 小时前", star: true },
    { title: "回复合作邮件", desc: "确认对方给的时间表与交付范围", pill: { text: "工作", tone: "amber" }, time: "5 小时前" },
    { title: "读完《设计心理学》第三章", desc: "做一页读书笔记", pill: { text: "学习", tone: "green" }, time: "昨天" },
    { title: "预约体检", desc: "确认套餐与可预约时段", pill: { text: "个人", tone: "blue" }, time: "昨天", done: true },
    { title: "整理相册", desc: "按月份归档并去重", pill: { text: "生活", tone: "gray" }, time: "3 天前" },
    { title: "更新简历", desc: "补充最近一段项目经历", pill: { text: "工作", tone: "red" }, time: "3 天前", star: true },
  ],

  // 详情面板（占位）
  detail: {
    title: "整理季度开支",
    subtitle: "示例详情 · 用于确认右侧面板样式",
    fields: [
      { label: "标题", value: "整理季度开支" },
      { label: "分类", value: "个人" },
    ],
    logs: [
      { text: "创建事项", time: "2 小时前" },
      { text: "添加备注", time: "1 小时前" },
    ],
  },

  // 底部
  footer: { storage: "本地存储 · 后端待接入", version: "框架骨架 v1" },

  // 组件基线区：只展示样式，不产生任何业务动作
  baseline: {
    buttons: true, pills: ["blue", "green", "amber", "gray", "red"],
    empty: true, dialog: true,
  },
};
