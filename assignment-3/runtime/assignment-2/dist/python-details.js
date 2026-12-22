/* Index the saved text for display and editing. Never import or run project code. */
const pythonDetails=(()=>{
  const labels={
    TaskValidationError:'字段错误',TaskNotFoundError:'任务不存在',TaskConflictError:'编号冲突',
    RuleNotConfirmedError:'规则未确认',require_confirmed_rule:'确认业务规则',_text:'文本校验',
    Task:'任务字段',TaskStore:'内存仓库',__init__:'初始化仓库',__post_init__:'初始化校验',
    validate:'校验任务',to_dict:'转换为字典',copy:'复制任务',create:'创建任务',_find:'按编号查找',
    get:'读取任务',list_tasks:'任务列表',update:'修改任务',_validated_names:'校验负责人',
    set_assignees:'设置负责人',add_assignees:'批量增加',remove_assignees:'批量移除',
    add_assignee:'增加负责人',remove_assignee:'移除负责人',replace_assignee:'更换负责人',
    mark_completed:'标记完成',_require_progress_rules:'检查统计规则',calculate_progress:'计算进度',
    render_progress:'展示进度',collect_reminders:'收集提醒',render_priority:'重要程度配色',
    render_task:'展示单项任务',render_tasks:'展示全部任务',_require_storage_contract:'检查存储条件',
    save_tasks:'保存任务',load_tasks:'恢复任务',build_parser:'解析命令参数',_render_tasks:'格式化任务列表',
    execute_command:'执行命令',main:'程序入口'
  };
  const commandDescriptions={
    build_parser:'注册创建、查看、修改、调整负责人、完成、进度和提醒命令。',
    _render_tasks:'把任务列表转换为 JSON 文本。',
    execute_command:'按命令选择业务操作，返回待显示的结果。',
    main:'启动时加载任务，按需保存。遇到未确认的规则会返回退出码 3。'
  };
  function section(path,content){
    const lines=content.split(/\r?\n/),rows=[];
    function add(index,end,group,name,what,entry,extra={}){
      const ref=lines.slice(index,end).map((s,i)=>`${index+i+1}  ${s}`).join('\n').trimEnd();
      rows.push({group,name,what,result:`第 ${index+1} 行`,line:index+1,ref,entry,...extra});
    }
    let doc='';
    for(let i=0;i<lines.length;i++){
      const line=lines[i],trim=line.trim();
      if(doc){if(trim.includes(doc))doc='';continue}
      if(!trim||trim.startsWith('#'))continue;
      const quote=trim.match(/^(?:[rubf]*)(["']{3})/i)?.[1];
      if(quote){
        if(!trim.slice(trim.indexOf(quote)+3).includes(quote))doc=quote;
        continue;
      }
      const match=trim.match(/^(?:async\s+)?(def|class)\s+([\p{L}_][\p{L}\p{N}_]*)\s*[(\[:]/u);
      if(match){
        const [,kind,symbol]=match,indent=line.search(/\S/);
        let body=i+1;
        while(body<lines.length&&!/:\s*(?:#.*)?$/.test(lines[body-1])&&(lines[body].search(/\S/)>indent||/^\s*\)/.test(lines[body])))body++;
        let end=body;
        while(end<lines.length&&(!lines[end].trim()||lines[end].search(/\S/)>indent))end++;
        const first=lines[body]?.trim()||'';
        const docstring=first.match(/^(?:[ru]*)("""|''')(.*)/i)?.[2]?.replace(/("""|''').*$/,'').trim();
        const name=Object.hasOwn(labels,symbol)?labels[symbol]:symbol.replace(/^test_/,'').replaceAll('_',' ');
        const signature=lines.slice(i,body).map(l=>l.trim()).join(' ');
        const group=kind==='class'?'类型定义':symbol.startsWith('test_')?'测试方法':indent?'类方法':symbol.startsWith('_')?'内部函数':'公开接口';
        const directBlock=kind==='def'&&lines.slice(body,end).some(s=>/^\s*(?:raise RuleNotConfirmedError|_require_(?:storage_contract|progress_rules)\()/.test(s));
        const hint=directBlock?'涉及未确认规则，存在阻塞检查。':'';
        const command=path.split('/').pop()==='group_tasks.py'&&Object.hasOwn(commandDescriptions,symbol);
        const description=command?commandDescriptions[symbol]:docstring;
        const what=hint+(description?`${description} · ${symbol}`:signature);
        add(i,end,group,name,what,symbol,{symbol,kind,docstring});
      }else if(/^_PENDING_RULES\s*=/.test(trim)){
        let end=i+1;
        while(end<lines.length&&lines[end].trim()&&!/^\)/.test(lines[end]))end++;
        const rules=lines.slice(i+1,end).map(s=>s.trim().replace(/^["']|["']$/g,'')).join('');
        add(i,end+1,'配置','待确认规则',rules||trim,'_PENDING_RULES');
      }else if(/^now\s*:.*datetime/.test(trim)){
        add(i,i+1,'时间参数','传入当前时间',trim.replace(/,$/,'')+'，供调用方指定时间。','now');
      }else if(/^raise RuleNotConfirmedError\b/.test(trim)){
        add(i,i+1,'异常处理','阻止未确认操作','抛出 RuleNotConfirmedError，停止当前操作。','raise RuleNotConfirmedError');
      }
    }
    if(!rows.length&&content.trim())add(0,lines.length,'模块','文件内容',lines.find(s=>s.trim()).trim(),path);
    return {id:'source',label:'源码明细',file:path,rows,desc:`${path} · 展开查看原始代码，点击修改定位到对应行。`,
      headers:['分类','条目','实现内容','源文件位置']};
  }
  return {section};
})();
