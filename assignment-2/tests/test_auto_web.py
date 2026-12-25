"""Offline integration tests for the browser gate. Requires Node, Playwright Core and Edge."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
import auto_web
import acceptance_matrix


class BrowserRepairTest(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out=Path(tmp.name)
        self.work=self.out/'workspace'
        self.work.mkdir()
        self.spec={'title':'随手记','requirements':['R1 保存便签'],'acceptance':['提交后重新载入，显示所写的便签'],'product_kind':'web'}
        self.ctx={'output_dir':self.out,'workspace':self.work,'spec':self.spec,
                  'event_log':SimpleNamespace(emit=lambda *a,**k:None)}
        auto_web.write(self.out/'input-spec.json', self.spec)
        (self.work/'index.html').write_text('<!doctype html><html><body><input id="memo"><button id="save">保存</button><p id="saved"></p><script src="app.js"></script></body></html>',encoding='utf8')
        (self.work/'styles.css').write_text('body {margin:0}')
        self.broken="document.getElementById('save').onclick=()=>{document.getElementById('saved').textContent='not saved'};"
        (self.work/'app.js').write_text(self.broken)
        self.fixed="""const output=document.getElementById('saved');
output.textContent=localStorage.getItem('memo');
document.getElementById('save').addEventListener('click',()=>{
  output.textContent=document.getElementById('memo').value;
  localStorage.setItem('memo',output.textContent);
});"""
        self.cases={'cases':[{'steps':[['fill','#memo','读书'],['click','#save'],['reload']],
                              'checks':[['text','#saved','读书']]}]}
    def exercise(self,code):
        def reply(*args,**kwargs):
            return SimpleNamespace(called=True,model='fixture',text=json.dumps(self.cases) if kwargs.get('json_mode') else code)
        with patch('agents.registry._execution_client',return_value=SimpleNamespace(call=reply)):
            return auto_web.run(self.ctx,lambda *_: {'passed':True,'summary':'static checks passed'})
    def test_repair_and_bind(self):
        self.assertNotIn('旅行',auto_web.guidance(self.spec))
        report=self.exercise(self.fixed)
        self.assertTrue(report['passed'],report)
        browser=json.loads((self.out/'browser-report.json').read_text(encoding='utf8'))
        self.assertEqual(browser['attempt'],1)
        import shutil
        shutil.copytree(self.work,self.out/'final-project')
        auto_web.write(self.out/'delivery-report.json',{'passed':True})
        matrix=acceptance_matrix.build_acceptance_matrix(self.spec,self.out)
        self.assertEqual(matrix['assertions'][0]['evidence']['source'],'browser-report.json')
        (self.out/'final-project/app.js').write_text(self.broken)
        matrix=acceptance_matrix.build_acceptance_matrix(self.spec,self.out)
        self.assertNotEqual(matrix['assertions'][0]['evidence']['source'],'browser-report.json')
    def test_exhausted(self):
        self.assertFalse(self.exercise(self.broken)['passed'])
        self.assertEqual(len(list(self.out.glob('auto-repair/*/*/diagnosis.json'))),3)
    def test_wrong_number_of_cases(self):
        self.cases['cases']=[]
        with self.assertRaises(ValueError):
            auto_web.plan(self.spec,self.work,SimpleNamespace(call=lambda *a,**k:SimpleNamespace(text=json.dumps(self.cases))))
    def test_travel_integration(self):
        spec={'title':'旅行手册','requirements':['目的地、出发地、景点、住宿、拍照']*7,'acceptance':['旅行手册']*6}
        self.assertTrue(auto_web.travel(spec))
        self.assertFalse(auto_web.travel(self.spec))
        data={c:dict(season='春秋季节适合散步',transport='乘公交',area='地铁站',food='小吃',
                     packing='带伞',photo='浅色系衣服',spots=[['园林','参观园林游览']]*4) for c in ['北京','成都','杭州']}
        model=SimpleNamespace(call=lambda *a,**k:SimpleNamespace(text=json.dumps(data)))
        script=auto_web.repair_travel(model,spec,'','')[1]
        html=('<meta charset="utf-8"><select id="destination"></select><button id="random-city"></button>'
              '<button id="generate"></button>'+''.join('<input id="'+i+'">' for i in 'origin custom-city days people budget'.split())
              +''.join('<input type="checkbox" id="'+i+'">' for i in 'luxury local-food photo'.split())
              +'<section id="guide">'+''.join('<div id="'+i+'"></div>' for i in 'stay food packing photo-tips season itinerary transport'.split())
              +'</section><div id="live-travel"></div><script src="app.js"></script>')
        (self.work/'index.html').write_text(html,encoding='utf8')
        (self.work/'app.js').write_text(script+'\n'+(auto_web.HERE/'travel_live.js').read_text(encoding='utf8'),encoding='utf8')
        auto_web.write(self.out/'plan.json',{'travel':True})
        result=auto_web.probe(self.work,self.out/'plan.json')
        self.assertTrue(result['passed'],result)
        data['杭州']['spots']=[]
        with self.assertRaises(ValueError):
            auto_web.repair_travel(model,spec,'','')
    def test_trace_keeps_attempts_separate(self):
        from traces import to_eval_cases
        from evaluators import _judge_input
        actions=[('自动诊断','点击超时'),('返修','app.js'),('复验','4 项通过')]
        steps=[dict(seq=i,stage='test',action=a,result=r) for i,(a,r) in enumerate(actions,1)]
        history=[dict(seq=s['seq'],role='assistant',content=s['action']+' → '+s['result']) for s in steps]
        case=to_eval_cases({'selected':[{'trace':dict(trace_id='stage:test',steps=steps,history=history)}]})[0]
        self.assertEqual(case['answer'].splitlines(),['#1 [test] 自动诊断 → 点击超时','#2 [test] 返修 → app.js','#3 [test] 复验 → 4 项通过'])
        self.assertNotIn('app.js 4 项通过',case['answer'])
        self.assertEqual(_judge_input(case)['answer'],case['answer'])
        self.assertEqual(len(history),3)
if __name__=='__main__':
    unittest.main()
