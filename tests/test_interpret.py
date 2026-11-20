"""자연어 명시 조건·원문 근거·Memory·확인 질문을 검증한다."""
import json
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import test_projects as support
import test_memory as memory_support
from backend.agent.interpret import parse, merge, AnalysisError
from backend.agent.memory import load


def reply(value):
    return {'role':'assistant','content':json.dumps(value,ensure_ascii=False)}


COUNT={'changes':{'minimum_counts':{'statistics':2}},'evidence':{'minimum_counts.statistics':'통계표 2개'}}
DONE={'role':'assistant','content':'확인한 자료를 안내합니다.'}
CALL={'role':'assistant','content':None,'tool_calls':[{'id':'statistics-call','type':'function',
      'function':{'name':'search_statistics','arguments':json.dumps({'query':'청년 고용','limit':2})}}]}
ITEM={'org_id':'101','table_id':'T1','title':'청년 고용률','source_url':'https://kosis.kr/t1'}
OK={'ok':True,'data':[ITEM,{**ITEM,'table_id':'T2','source_url':'https://kosis.kr/t2'}],'error':None,'meta':{}}


class InterpretationRules(unittest.TestCase):
    def parse(self,value,message):
        return parse(json.dumps(value),message,date(2026,11,19))

    def test_count_change_and_nested_preservation(self):
        result=self.parse(COUNT,'청년 고용 통계표 2개를 찾아줘')
        combined=merge({'minimum_counts':{'statistics':1,'research':3},'date_from':'2024-01-01'},result['extracted_changes'])
        self.assertEqual(combined['minimum_counts'],{'statistics':2,'research':3})
        self.assertEqual(combined['date_from'],'2024-01-01')

    def test_number_must_match_and_ordinal_is_not_a_count(self):
        for span in ['통계표 3개','통계표 두 번째']:
            with self.subTest(span=span),self.assertRaises(AnalysisError):
                self.parse({'changes':{'minimum_counts':{'statistics':2}},'evidence':{'minimum_counts.statistics':span}},span)

    def test_quote_must_exist_and_unmentioned_changes_fail(self):
        with self.assertRaises(AnalysisError):self.parse(COUNT,'안녕')
        with self.assertRaises(AnalysisError):self.parse({'changes':{'required_terms':[]}},'반가워')

    def test_relative_years_and_leap_day_are_calculated_by_code(self):
        value={'relative_years':3,'evidence':{'relative_years':'최근 3년'}}
        result=self.parse(value,'최근 3년 논문을 찾아줘')
        self.assertEqual(result['extracted_changes'],{'date_from':'2023-11-19','date_to':'2026-11-19'})
        leap=parse(json.dumps({'relative_years':1,'evidence':{'relative_years':'최근 1년'}}),'최근 1년',date(2024,2,29))
        self.assertEqual(leap['extracted_changes']['date_from'],'2023-02-28')

    def test_relative_number_and_absolute_date_cannot_be_invented(self):
        values=[({'relative_years':3,'evidence':{'relative_years':'최근 2년'}},'최근 2년'),
                ({'changes':{'date_from':'2026-01-01'},'evidence':{'date_from':'최신 자료'}},'최신 자료')]
        for value,message in values:
            with self.subTest(value=value),self.assertRaises(AnalysisError):self.parse(value,message)

    def test_explicit_clear_and_unsupported_conditions_are_grounded(self):
        cleared=self.parse({'clear_fields':['date_range'],'evidence':{'clear.date_range':'기간 제한 없애줘'}},'기간 제한 없애줘')
        self.assertEqual(cleared['extracted_changes'],{'date_from':None,'date_to':None})
        unknown=self.parse({'unverified':[{'kind':'region','span':'광주 거주자만','reason':'지역 자격 검증 미지원'}]},'광주 거주자만 찾아줘')
        self.assertEqual(unknown['unverified'][0]['kind'],'region')

    def test_invalid_schema_and_conflicting_clear_fail_closed(self):
        for value in [{'changes':{'minimum_counts':{'statistics':True}}},
                      {'changes':{'date_from':'2026-01-01'},'clear_fields':['date_range'],
                       'evidence':{'date_from':'2026-01-01','clear.date_range':'기간 제한 없애줘'}}]:
            with self.subTest(value=value),self.assertRaises(AnalysisError):self.parse(value,'2026-01-01 기간 제한 없애줘')

    def test_invalid_calendar_date_and_secrets_are_rejected(self):
        with self.assertRaises(AnalysisError):
            self.parse({'changes':{'date_from':'2026-02-30'},'evidence':{'date_from':'2026-02-30'}},'2026-02-30부터 찾아줘')
        with patch.dict('os.environ',{'GMS_API_KEY':'PRIVATE_ANALYSIS_KEY'}),self.assertRaises(AnalysisError) as error:
            self.parse({'questions':['PRIVATE_ANALYSIS_KEY']},'안녕')
        self.assertEqual(error.exception.code,'REQUEST_ANALYSIS_SECRET')

    def test_null_containers_do_not_clear_existing_constraints(self):
        value={'changes':None,'clear_fields':None,'unverified':None,'cleared_unverified':None,'questions':None,'evidence':None}
        result=self.parse(value,'안녕')
        base={'date_from':'2024-01-01','minimum_counts':{'statistics':2}}
        self.assertEqual(merge(base,result['extracted_changes']),base)
        self.assertEqual(result['questions'],[])

    def test_count_evidence_normalizes_particles_minimum_and_numerals(self):
        result=self.parse(COUNT,'통계표를 최소 두 개 찾아줘')
        self.assertEqual(result['extracted_changes']['minimum_counts']['statistics'],2)
        with self.assertRaises(AnalysisError):self.parse(COUNT,'통계표를 최소 세 개 찾아줘')

    def test_relative_evidence_can_only_be_completed_from_one_matching_original_span(self):
        result=self.parse({'relative_years':3},'최근 3년 논문')
        self.assertEqual(result['evidence']['relative_years'],'최근 3년')
        for message in ['최근 2년 논문','최근 3년 말고 최근 1년','최근 3년 말고 1년']:
            with self.subTest(message=message),self.assertRaises(AnalysisError):self.parse({'relative_years':3},message)
        with self.assertRaises(AnalysisError):
            self.parse({'relative_years':3,'evidence':{'relative_years':'3년'}},'3년짜리 교육 과정을 기획해줘')


class InterpretationApi(unittest.TestCase):
    setUp=support.ProjectTests.setUp
    tearDown=support.ProjectTests.tearDown
    call=support.ProjectTests.call
    create_project=support.ProjectTests.create
    chat=memory_support.MemoryTests.chat
    seed=memory_support.MemoryTests.seed

    def test_interpret_then_tool_and_final_answer_share_budget(self):
        _,project=self.create_project()
        with patch('backend.agent.runtime.complete',side_effect=[reply(COUNT),CALL,DONE]) as model, \
             patch('backend.agent.runtime.run_tool',return_value=OK) as tool:
            status,result=self.chat(project,'청년 고용 통계표 2개를 찾아줘',auto_conditions=True)
        self.assertEqual(status,200)
        self.assertEqual(result['status'],'completed')
        self.assertEqual(result['constraints']['minimum_counts']['statistics'],2)
        self.assertTrue(result['checks']['passed'])
        self.assertEqual(result['execution_budget']['model_calls'],3)
        self.assertEqual(model.call_count,3)
        self.assertEqual(tool.call_count,1)
        logs=self.call('GET','/logs/'+result['run_id'])[1]
        event=next(item for item in logs['events'] if item['event_type']=='INTENT_ANALYZED')
        self.assertNotIn('evidence',event['output_summary']['request_analysis'])

    def test_explicit_form_has_priority_over_extracted_count(self):
        _,project=self.create_project()
        with patch('backend.agent.runtime.complete',side_effect=[reply(COUNT),DONE]):
            result=self.chat(project,'통계표 2개로 바꿔줘',auto_conditions=True,
                constraints={'minimum_counts':{'statistics':0}})[1]
        self.assertEqual(result['constraints']['minimum_counts']['statistics'],0)

    def test_ambiguous_request_asks_before_tool_execution(self):
        _,project=self.create_project()
        parsed={'questions':['최신 자료의 날짜 범위를 알려주세요.']}
        with patch('backend.agent.runtime.complete',return_value=reply(parsed)) as model,patch('backend.agent.runtime.run_tool') as tool:
            result=self.chat(project,'최신 자료만 찾아줘',auto_conditions=True)[1]
        self.assertEqual(result['status'],'partial')
        self.assertEqual(result['execution_budget']['stop_reason'],'needs_clarification')
        self.assertEqual(model.call_count,1)
        tool.assert_not_called()
        self.assertIn('날짜 범위',result['response'])

    def test_invalid_interpretation_keeps_memory(self):
        _,project=self.create_project();self.seed(project)
        _,token=load(project['project_id'],project['session_id'])
        with patch('backend.agent.runtime.complete',return_value=reply(COUNT)),patch('backend.agent.runtime.run_tool') as tool:
            result=self.chat(project,'두 번째 자료를 알려줘',auto_conditions=True)[1]
        self.assertEqual(result['status'],'failed')
        tool.assert_not_called()
        self.assertEqual(load(project['project_id'],project['session_id'])[1],token)

    def test_unverified_region_persists_and_explicit_clear_removes_it(self):
        _,project=self.create_project();self.seed(project)
        unknown={'unverified':[{'kind':'region','span':'광주 거주자만','reason':'지역 자격 검증 미지원'}]}
        with patch('backend.agent.runtime.complete',side_effect=[reply(unknown),DONE]):
            result=self.chat(project,'광주 거주자만 확인해줘',auto_conditions=True)[1]
        self.assertEqual(result['status'],'partial')
        with patch('backend.agent.runtime.complete',return_value=DONE):
            followup=self.chat(project,'이전 자료를 다시 보여줘')[1]
        self.assertEqual(followup['status'],'partial')
        self.assertIn('광주 거주자만',followup['response'])
        cleared={'cleared_unverified':['region'],'evidence':{'clear_unverified.region':'지역 제한 없애줘'}}
        with patch('backend.agent.runtime.complete',side_effect=[reply(cleared),DONE]):
            result=self.chat(project,'지역 제한 없애줘',auto_conditions=True)[1]
        self.assertEqual(result['status'],'completed')
        self.assertEqual(load(project['project_id'],project['session_id'])[0]['unverified_conditions'],[])

    def test_auto_mode_is_opt_in_and_excludes_schedule(self):
        _,project=self.create_project()
        self.assertEqual(self.chat(project,intent='draft',auto_conditions=True)[0],422)


if __name__=='__main__':unittest.main()
