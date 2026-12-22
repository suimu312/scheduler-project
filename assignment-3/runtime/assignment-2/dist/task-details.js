/* Task-specific views of the actual plan, source files and run reports.
   A line reference locates an implementation. Only a recorded check has a verdict. */
const taskDetails=(()=>{
  const list=v=>Array.isArray(v)?v:[];
  const text=v=>typeof v==='string'?v:v?.text||v?.description||v?.name||'';
  const verdict=passed=>passed===true?'通过':passed===false?'未通过':'未记录';
  const row=(group,name,what,result,ref,preview)=>({group,name,what,result,ref,preview});
  const sectionsByFile={
    html:['页面区域',[
      ['导航','新增入口','id="new-task"','打开任务编辑器'],
      ['导航','导出数据','id="export-btn"','下载任务数据'],
      ['导航','导入数据','id="import-file"','选择本地数据文件'],
      ['工具栏','关键词搜索','id="search"','输入关键词检索任务'],
      ['工具栏','主题切换','id="theme-toggle"','切换明暗主题'],
      ['概览','统计卡片','id="stat-total"','显示任务总数'],
      ['概览','进度条','id="progress-bar"','展示完成进度'],
      ['任务区','优先级筛选','id="filter-priority"','选择任务优先级'],
      ['任务区','看板视图','id="board"','按列显示任务'],
      ['任务区','列表视图','id="list"','按列表显示任务'],
      ['任务区','空状态','id="empty"','没有任务时显示提示'],
      ['编辑区','编辑表单','id="editor-form"','填写和提交任务信息'],
      ['编辑区','标题输入','id="f-title"','设置标题的必填项与长度限制']
    ]],
    css:['样式规则',[
      ['主题','基础变量',/^:root\s*\{/,'颜色、间距和卡片底色'],
      ['主题','深色模式',/^\[data-theme=["']dark["']\]\s*\{/,'深色主题变量'],
      ['布局','主界面',/^\.app\s*\{/,'侧栏与工作区的排列'],
      ['布局','统计区域',/^\.stats\s*\{/,'统计卡片的列数与间距'],
      ['布局','看板分栏',/^\.board\s*\{/,'看板各列的宽度与间距'],
      ['组件','任务卡片',/^\.card\s*\{/,'卡片背景、边框和圆角'],
      ['组件','操作按钮',/^\.btn\s*\{/,'按钮外观和尺寸'],
      ['组件','搜索框',/^\.search\s*\{/,'搜索区域与输入框布局'],
      ['组件','编辑弹窗',/^\.editor\s*\{/,'编辑器的尺寸和外观'],
      ['交互反馈','键盘焦点',/^:focus-visible\s*\{/,'键盘操作时的焦点轮廓'],
      ['交互反馈','消息提示',/^\.toast\s*\{/,'操作提示的位置和外观']
    ]],
    js:['交互行为',[
      ['任务操作','新增与编辑',"$('#editor-form').addEventListener('submit'",'提交任务表单，按编辑状态处理数据',11],
      ['任务操作','卡片操作','function actOnCard(','处理完成、加星和删除操作',9],
      ['任务操作','拖动换列',"addEventListener('drop'",'在看板列中接收拖动的任务',6],
      ['查询筛选','筛选条件','function matches(','根据当前视图、优先级和搜索词筛选任务',10],
      ['视图切换','看板与列表',"$$('.seg[data-layout]')",'切换任务展示方式',7],
      ['视图切换','明暗主题','function toggleTheme(','切换并保存主题',6],
      ['本地存储','读取任务','localStorage.getItem(KEY)','从浏览器本地存储恢复任务'],
      ['本地存储','保存任务','localStorage.setItem(KEY','将任务写入浏览器本地存储'],
      ['数据迁移','导出数据',"$('#export-btn').addEventListener(",'生成可下载的数据文件',5],
      ['数据迁移','导入数据',"$('#import-file').addEventListener(",'读取本地文件并解析内容',14],
      ['键盘操作','快捷键',"document.addEventListener('keydown'",'处理搜索、新建与退出编辑的按键',5]
    ]]
  };
  function sourceFile(t){
    return list(t?.outputs).find(path=>/\.(html?|css|js|py)$|(?:^|\/)readme\.md$/i.test(path));
  }
  function sourceSection(path,content){
    const extension=path.split('.').pop().toLowerCase().replace(/^htm$/,'html');
    if(extension==='py')return pythonDetails.section(path,content);
    const config=sectionsByFile[extension];
    if(!config)return;
    const [label,patterns]=config;
    const lines=content.split(/\r?\n/);
    const rows=[];
    for(const [group,name,match,what,length] of patterns){
      const idx=lines.findIndex(line=>typeof match==='string'?line.includes(match):match.test(line.trim()));
      if(idx<0)continue;
      let end=idx+(length||1);
      if(extension==='css'){
        while(end<lines.length&&end-idx<28&&!lines[end-1].includes('}'))end++;
      }
      const ref=lines.slice(idx,end).map((s,i)=>`${idx+i+1}  ${s}`).join('\n').slice(0,2400);
      rows.push({...row(group,name,what,`第 ${idx+1} 行`,ref),line:idx+1});
    }
    rows.sort((a,b)=>a.line-b.line);
    return {id:'source',label,rows,file:path,desc:`从 ${path} 中定位到以下内容，展开条目查看源码。`,headers:['分类','内容','用途','源文件位置']};
  }
  function guide(r,path,content){
    const files=list(r.final_files);
    const ids=new Set(list(r.integration?.interface_checks).filter(c=>c.passed).map(c=>c.name));
    const steps=[];
    if(files.includes('index.html'))steps.push(row('打开','进入网页','在成果交付中打开网页，或解压交付包后双击 index.html。','index.html'));
    if(ids.has('dom-id:new-task')&&ids.has('dom-id:editor-form'))steps.push(row('操作','新增任务','点击新增按钮，填写任务标题并提交表单。','新增表单'));
    if(ids.has('dom-id:search'))steps.push(row('操作','查找任务','在搜索框中输入关键词，清空搜索词后恢复列表。','搜索框'));
    if(ids.has('dom-id:filter-priority'))steps.push(row('操作','筛选任务','在优先级菜单中选择筛选条件。','筛选菜单'));
    if(ids.has('dom-id:export-btn')&&ids.has('dom-id:import-file'))steps.push(row('数据','备份与恢复','通过导出保存数据文件，通过导入从文件恢复。','导入导出'));
    if(files.includes('test_web.py'))steps.push(row('复验','运行测试','在解压目录中运行 python -m unittest test_web.py。','test_web.py'));
    const headings=content.split(/\r?\n/).flatMap((s,i)=>/^##\s+/.test(s)?[i+1]:[]);
    const parts=content.split(/^##\s+/m).slice(1).map((part,i)=>{
      const [name,...body]=part.trim().split(/\r?\n/);
      const summary=body.filter(line=>!line.startsWith('```')).join(' ').replace(/`+/g,'').replace(/^- /,'').trim();
      const missing=body.join('\n').match(/\bpython(?:3)?\s+([\w.-]+\.py)\b/)?.[1];
      const absent=missing&&files.length&&!files.includes(missing);
      return {...row('文档章节',name,absent?`命令引用了交付包中没有的 ${missing}，请核对使用说明。`:summary.slice(0,150),
        absent?'需核对':'第 '+headings[i]+' 行',body.join('\n').trim()),line:headings[i]};
    });
    return [
      {id:'guide',label:'操作指引',rows:steps,desc:'根据当前交付文件和页面控件整理。',headers:['环节','操作','使用方法','对应入口']},
      {id:'readme',label:'文档章节',rows:parts,desc:`${path} 的实际章节，展开查看原文。`,file:path}
    ];
  }
  function sections(r,t,source){
    const info=taskInfo(t),spec=r.spec_data||{},out=[];
    const incoming=list(t.depends_on),next=r.tasks.filter(child=>list(child.depends_on).includes(t.task_id));
    const interfaces=list(r.integration?.interface_checks);
    const files=list(r.final_files);
    const taskRows=(tasks,relation)=>tasks.map(item=>row(relation,item.task_id+' · '+taskCardTitle(item),
      taskName(item),statusLabels[taskInfo(item).status]||'未记录',list(item.outputs).join('、')));
    const add=(id,label,rows,desc,headers)=>out.push({id,label,rows,desc,headers});
    const checks=(id,label,items)=>add(id,label,items.map(c=>row(c.name?.startsWith('dom-id:')?'页面元素':'资源引用',
      String(c.name||'').split(':').slice(1).join(':'),c.detail||c.error||(c.name?.startsWith('dom-id:')?'核对脚本引用的元素是否在页面中定义。':'核对页面引用的文件是否存在。'),
      verdict(c.passed),c.name)),'来自集成报告的接口检查。');
    if(t.role==='analyst'){
      const app=spec.web_app||{},scope=[];
      if(spec.goal)scope.push(row('目标','产品目标',spec.goal,'项目规格'));
      if(app.new_button)scope.push(row('功能','新建入口','用户通过「'+app.new_button+'」创建记录。','交互要求'));
      for(const [key,area,name] of [['views','功能','内容筛选'],['columns','流程','看板状态'],
        ['priorities','数据','优先级'],['stats','反馈','统计指标']]){
        const labels=list(app[key]).map(v=>v.label).filter(Boolean);
        if(labels.length)scope.push(row(area,name,labels.join('、'),labels.length+' 项'));
      }
      if(app.empty_title)scope.push(row('反馈','空状态',[app.empty_title,app.empty_sub].filter(Boolean).join('。'),'提示文案'));
      if(app.storage_key)scope.push(row('数据','本地存储','浏览器中的数据存储键为 '+app.storage_key+'。','存储约定'));
      if(scope.length>1)add('scope','需求拆解',scope,'从项目目标和网页规格中提取的功能与数据要求。',
        ['维度','需求项','具体要求','说明']);
      add('requirements',scope.length>1?'规格映射':'需求拆解',list(spec.requirements).map((req,i)=>{
        const id=req.id||req.req_id||'REQ-'+(i+1);
        const owner=r.tasks.find(x=>x.spec_ref===id);
        return row(id,owner?taskCardTitle(owner):req.title||'需求条目',text(req),owner?.task_id||'未关联',
          list(req.acceptance).map(text).join('\n'));
      }),'按设计规格列出需求和对应任务，展开查看验收条件。',['需求编号','任务内容','规格要求','关联任务']);
      add('criteria','验收条件',list(spec.acceptance).map((c,i)=>row('验收条件',c.id||'AC-'+(i+1),text(c),'规格要求')),
        '来自输入规格的项目验收条件。');
    }
    if(t.role==='architect'){
      add('components','模块分工',next.flatMap(item=>list(item.outputs).map(file=>row(item.task_id,taskCardTitle(item),
        taskName(item),file,list(item.acceptance).map(text).join('\n')))),
        '按编排计划查看直接依赖本任务的模块及产物。',['任务','模块','职责','文件']);
      checks('interfaces','资源引用',interfaces.filter(c=>c.name?.startsWith('resource:')));
    }
    if(source?.content){
      const code=sourceSection(source.path,source.content);
      if(code)out.push(code);
      else out.push(...guide(r,source.path,source.content));
    }
    if(list(t.outputs).some(p=>/\.html?$/i.test(p)))checks('elements','元素核对',interfaces.filter(c=>c.name?.startsWith('dom-id:')));
    if(t.role==='delivery'){
      add('files','交付文件',files.map(file=>{
        const owner=r.tasks.find(x=>list(x.outputs).includes(file));
        return row(owner?.task_id||'交付文件',file,owner?taskCardTitle(owner)+' · '+taskSourceLabel(owner):'交付目录中的文件',
          '已收录','',artifactFile(r,file)?file:null);
      }),'来自当前运行的最终文件目录，点击文件名查看内容。',['任务','文件名','用途与来源','操作']);
      add('recheck','封存复验',list(r.delivery?.checks).map(c=>row('独立复验',quality.checkLabel(c),c.cmd||c.detail,
        verdict(c.passed??(c.exit_code==null?null:c.exit_code===0)),[c.stdout,c.stderr].filter(Boolean).join('\n'))),
        '封存后在干净目录中的复验记录。');
      add('evidence','验收证据',list(r.acceptance?.assertions).map(c=>row('验收断言',c.id,c.text,
        c.status==='passed'?'通过':c.status==='failed'?'未通过':'无法验证',c.evidence?.evidence||c.evidence?.source)),
        r.acceptance?.verdict==='hold'?'本次暂缓上线，缺少证据的条目仍需核实。':'来自本次验收断言矩阵。');
    }
    const subtasks=list(t.subtasks).map((s,i)=>row('子步骤',s?.title||'步骤 '+(i+1),text(s),statusLabels[s?.status]||'计划项'));
    const criteria=list(t.acceptance).map((s,i)=>row('验收标准','标准 '+(i+1),text(s),'任务要求'));
    const verified=list(info.verify?.checks).map(c=>row('执行记录','产物校验',c.name||c.detail,verdict(c.passed),c.detail));
    const requirements=list(spec.requirements).filter(req=>t.spec_ref&&
      (req.id||req.req_id||text(req).split(/\s/)[0])===t.spec_ref)
      .map(req=>row(t.spec_ref,taskCardTitle(t),text(req),'规格要求'));
    const confirmations=list(t.inputs?.required_confirmations).map(item=>row('规则','需确认内容',text(item),'计划要求'));
    const basis=[...requirements,...confirmations,...subtasks,...criteria,...verified];
    if(!basis.length)basis.push(row('任务说明',taskCardTitle(t),taskName(t),statusLabels[info.status]||'未记录'));
    add('basis','任务要求',basis,'任务计划列出要求，执行记录列出已完成的检查。');
    add('relations','前后依赖',[...taskRows(r.tasks.filter(x=>incoming.includes(x.task_id)),'前置任务'),...taskRows(next,'后续任务')],
      '仅列出与当前任务直接相连的节点，展开查看产物名称。',['关系','任务','工作内容','状态']);
    return out.filter(s=>s.rows.length);
  }
  function sourceLine(path,content,entry){
    // A saved copy may have gained or lost lines since the original was archived.
    if(/\.md$/i.test(path))return guide({},path,content)[1].rows.find(item=>item.name===entry)?.line;
    return sourceSection(path,content)?.rows.find(item=>(item.entry||item.name)===entry)?.line;
  }
  return {sections,sourceFile,sourceLine};
})();

