from pathlib import Path
import concurrent.futures,json,time,urllib.request
BASE='http://127.0.0.1:8880'
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(__file__).resolve().parents[1]/'runs'
OUT.mkdir(exist_ok=True)
def request(route,body=None,timeout=1800):
 data=json.dumps(body,ensure_ascii=False).encode('utf8') if body is not None else None
 req=urllib.request.Request(BASE+route,data=data,headers={'Content-Type':'application/json','Origin':BASE})
 with urllib.request.urlopen(req,timeout=timeout) as r:return json.load(r)
def a1():
 sample=request('/assignment-1/api/sample')
 result=request('/assignment-1/api/run',{'title':sample['config']['title'],'ideas':sample['ideas'],'mode':'live','threshold':.6,'candidate_count':3,'max_rounds':4,'review_score':7})
 (OUT/'online-assignment1.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
 print('A1_RESULT '+json.dumps(result['summary'],ensure_ascii=False),flush=True)
 return result
with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
 f=pool.submit(a1)
 spec=json.loads((ROOT/'demo-workbench/backend/assignment-2/samples/design-specs/todo-cli.json').read_text(encoding='utf8'))
 job=request('/assignment-2/api/run',{'spec_json':spec,'mode':'live','pace_seconds':0,'gates':''})
 (OUT/'online-assignment2-id.json').write_text(json.dumps(job,ensure_ascii=False,indent=2),encoding='utf8')
 print('A2_STARTED '+json.dumps(job,ensure_ascii=False),flush=True)
 last=''
 while True:
  a=request('/assignment-1/api/status');b=request('/assignment-2/api/run/'+job['id']);msg=json.dumps({'a1':{'running':a['running'],'calls':a['model_calls'],'message':a['message']},'a2':{'status':b['status'],'events':len(b.get('events',[])),'latest':b.get('events',[])[-1:] }},ensure_ascii=False)
  if msg!=last:print('PROGRESS '+msg,flush=True);last=msg
  if b['status'] not in ('starting','running'):
   (OUT/'online-assignment2.json').write_text(json.dumps(b,ensure_ascii=False,indent=2),encoding='utf8')
   print('A2_RESULT '+json.dumps({'id':b['id'],'status':b['status'],'mode':b['mode'],'exit_code':b.get('exit_code'),'test':b.get('test'),'sources':{k:{'source':v.get('source'),'model_called':v.get('model_called'),'source_detail':v.get('source_detail'),'file_sources':v.get('file_sources')} for k,v in b.get('task_results',{}).items()}},ensure_ascii=False),flush=True)
   break
  time.sleep(3)
 f.result()
