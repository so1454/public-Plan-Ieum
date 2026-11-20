"""슬롯·분할·선후관계·부족분 및 생성→기존 계획 저장 API 연결을 검증한다."""
import json
import sys
import unittest
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import test_projects as support
import test_memory as memory_support
from test_draft import document
from backend.agent.memory import load
from backend.agent.schedule import pack, PHASES
from backend.agent.llm import ModelError
from backend.schemas import ScheduleIn

SLOTS = [{'start_at':'2026-11-20T11:00:00+09:00','end_at':'2026-11-20T12:20:00+09:00'},
         {'start_at':'2026-11-20T13:30:00+09:00','end_at':'2026-11-20T14:40:00+09:00'}]


def task(identifier='W01', minutes=120, dependency=None, phase='문제 정의'):
    return {'task_id':identifier,'phase':phase,'task_name':'기획 작업','estimated_minutes':minutes,
            'dependency':dependency or [],'deliverable':'검토 기록'}


def work():
    return {'tasks':[task(f'W{i:02d}',20,[f'W{i-1:02d}'] if i>1 else [],phase)
                     for i,phase in enumerate(PHASES,1)]}


class ScheduleRules(unittest.TestCase):
    def preview(self, tasks, slots=None):
        request = ScheduleIn.model_validate({'available_slots':slots or SLOTS,'tasks':tasks})
        return pack(request,request.tasks,{'project_id':'P1'},document(),[],'user')

    def test_split_at_lunch_and_exact_estimated_duration(self):
        result = self.preview([task()])
        self.assertEqual(result['status'],'ready')
        self.assertEqual(result['required_minutes'],120)
        self.assertEqual(result['available_minutes'],150)
        self.assertEqual(result['unused_minutes'],30)
        first, second = result['wbs']
        self.assertEqual(first['estimated_minutes'],80)
        self.assertEqual(second['estimated_minutes'],40)
        self.assertEqual(second['start_at'],SLOTS[1]['start_at'])
        self.assertEqual(second['end_at'],'2026-11-20T14:10:00+09:00')
        self.assertEqual(second['dependency'],[first['task_id']])
        for row in result['wbs']:
            duration = datetime.fromisoformat(row['end_at'])-datetime.fromisoformat(row['start_at'])
            self.assertEqual(duration.total_seconds()/60,row['estimated_minutes'])

    def test_not_enough_time_has_shortage_without_partial_plan(self):
        result = self.preview([task(minutes=180)])
        self.assertEqual(result['status'],'insufficient_time')
        self.assertEqual(result['shortage_minutes'],30)
        self.assertEqual(result['wbs'],[])
        self.assertIsNone(result['plan_payload'])

    def test_exact_capacity_has_no_extra_or_zero_length_rows(self):
        result = self.preview([task(minutes=150)])
        self.assertEqual(sum(row['estimated_minutes'] for row in result['wbs']),150)
        self.assertEqual(result['wbs'][-1]['end_at'],SLOTS[-1]['end_at'])
        self.assertTrue(all(row['estimated_minutes']>0 for row in result['wbs']))

    def test_reverse_input_respects_dependency_and_split_ids(self):
        result = self.preview([task('B',30,['A']),task('A',100)])
        rows = result['wbs']
        self.assertEqual(rows[-1]['dependency'],[rows[-2]['task_id']])
        self.assertTrue(rows[-1]['task_id'].startswith('B'))
        self.assertEqual(len({row['task_id'] for row in rows}),len(rows))
        by_id = {row['task_id']:row for row in rows}
        for row in rows:
            self.assertTrue(all(by_id[dependency]['end_at']<=row['start_at'] for dependency in row['dependency']))

    def test_overnight_gap_is_not_work_and_slots_are_sorted(self):
        slots = [{'start_at':'2026-11-21T11:00:00+09:00','end_at':'2026-11-21T12:00:00+09:00'},SLOTS[0]]
        result = self.preview([task(minutes=100)],slots)
        self.assertEqual(result['wbs'][0]['start_at'],SLOTS[0]['start_at'])
        self.assertEqual(result['wbs'][1]['estimated_minutes'],20)
        self.assertEqual(result['wbs'][1]['start_at'],slots[0]['start_at'])

    def test_invalid_slots_and_dependencies_are_rejected(self):
        bad = [
            {'available_slots':[SLOTS[0],SLOTS[0]]},
            {'available_slots':[{'start_at':'2026-11-20T11:00:00+09:00','end_at':'2026-11-21T11:30:00+09:00'}]},
            {'available_slots':[{'start_at':'2026-11-20T11:00:10+09:00','end_at':'2026-11-20T12:00:00+09:00'}]},
            {'available_slots':SLOTS,'daily_limit_minutes':120},
            {'available_slots':SLOTS,'tasks':[task('A',10,['B']),task('B',10,['A'])]},
            {'available_slots':SLOTS,'tasks':[task('A',10,['missing'])]},
            {'available_slots':SLOTS,'tasks':[task('A'),task('A')]},
            {'available_slots':SLOTS,'tasks':[task(minutes=True)]},
        ]
        for value in bad:
            with self.subTest(value=value),self.assertRaises(ValidationError):
                ScheduleIn.model_validate(value)

    def test_utc_slots_are_normalized_to_kst(self):
        result = self.preview([task(minutes=30)],[{'start_at':'2026-11-20T02:00:00Z','end_at':'2026-11-20T03:00:00Z'}])
        self.assertEqual(result['wbs'][0]['start_at'],'2026-11-20T11:00:00+09:00')

    def test_daily_limit_can_be_explicitly_changed(self):
        request = ScheduleIn.model_validate({'available_slots':[
            {'start_at':'2026-11-20T13:30:00+09:00','end_at':'2026-11-20T17:30:00+09:00'}],
            'daily_limit_minutes':240,'tasks':[task(minutes=240)]})
        result = pack(request,request.tasks,{'project_id':'P1'},document(),[],'user')
        self.assertEqual(result['status'],'ready')
        self.assertEqual(result['daily_limit_minutes'],240)


class ScheduleApiTests(unittest.TestCase):
    setUp = support.ProjectTests.setUp
    tearDown = support.ProjectTests.tearDown
    call = support.ProjectTests.call
    create_project = support.ProjectTests.create
    chat = memory_support.MemoryTests.chat
    seed = memory_support.MemoryTests.seed

    def seed_draft(self, project):
        self.seed(project)
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':json.dumps(document())}):
            self.chat(project,intent='draft')

    def request_schedule(self, project, tasks=None, **extra):
        schedule = {'available_slots':SLOTS}
        if tasks is not None:
            schedule['tasks'] = tasks
        return self.chat(project,'사전기획 일정을 제안해줘',intent='schedule',schedule=schedule,**extra)

    def test_explicit_estimates_use_no_model_and_can_be_saved(self):
        _, project = self.create_project()
        self.seed_draft(project)
        with patch('backend.agent.runtime.complete') as model,patch('backend.agent.runtime.run_tool') as tool:
            status, result = self.request_schedule(project,[task()])
        self.assertEqual(status,200)
        self.assertEqual(result['schedule']['estimate_origin'],'user')
        self.assertEqual(result['schedule']['status'],'ready')
        model.assert_not_called()
        tool.assert_not_called()
        self.assertEqual(self.call('GET','/plans')[1],[])
        payload = result['schedule']['plan_payload']
        saved_status, saved = self.call('POST','/plans',payload)
        self.assertEqual(saved_status,201)
        self.assertEqual(saved['plan']['wbs'],payload['wbs'])
        duplicate_status, duplicate = self.call('POST','/plans',payload)
        self.assertEqual(duplicate_status,201)
        self.assertTrue(duplicate['overlap_warnings'])
        events = self.call('GET','/logs/'+result['run_id'])[1]['events']
        self.assertTrue(any(event['event_type']=='SCHEDULE_GENERATED' for event in events))

    def test_model_proposes_tasks_and_code_schedules_them(self):
        _, project = self.create_project()
        self.seed_draft(project)
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':json.dumps(work())}) as model:
            result = self.request_schedule(project)[1]
        self.assertEqual(result['schedule']['estimate_origin'],'model')
        self.assertEqual(result['schedule']['required_minutes'],100)
        self.assertEqual(len(result['schedule']['task_estimates']),5)
        self.assertEqual(model.call_count,1)

    def test_shortage_is_diagnosed_in_log_without_saving_plan(self):
        _, project = self.create_project()
        self.seed_draft(project)
        result = self.request_schedule(project,[task(minutes=180)])[1]
        self.assertEqual(result['status'],'partial')
        self.assertEqual(result['schedule']['shortage_minutes'],30)
        self.assertEqual(self.call('GET','/plans')[1],[])
        detail = self.call('GET','/logs/'+result['run_id'])[1]
        self.assertTrue(any(item['error_code']=='WBS_TIME_SHORTAGE' for item in detail['problems']))

    def test_missing_draft_or_changed_source_conditions_stop_before_model(self):
        _, project = self.create_project()
        with patch('backend.agent.runtime.complete') as model:
            result = self.request_schedule(project)[1]
            self.assertEqual(result['errors'][-1]['code'],'WBS_DRAFT_MISSING')
            model.assert_not_called()
        self.seed_draft(project)
        with patch('backend.agent.runtime.complete') as model:
            result = self.request_schedule(project,constraints={'date_to':'2025-12-31'})[1]
            self.assertEqual(result['errors'][-1]['code'],'WBS_DRAFT_NEEDS_REVIEW')
            model.assert_not_called()

    def test_invalid_model_output_and_model_failure_preserve_draft(self):
        _, project = self.create_project()
        self.seed_draft(project)
        before = load(project['project_id'],project['session_id'])[0]['latest_draft']
        with patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':'not-json'}):
            result = self.request_schedule(project)[1]
        self.assertEqual(result['errors'][-1]['code'],'WBS_FORMAT_ERROR')
        self.assertEqual(load(project['project_id'],project['session_id'])[0]['latest_draft'],before)
        _, token = load(project['project_id'],project['session_id'])
        with patch('backend.agent.runtime.complete',side_effect=ModelError('GMS_TIMEOUT','시간 초과')):
            result = self.request_schedule(project)[1]
        self.assertFalse(result['memory']['saved'])
        self.assertEqual(load(project['project_id'],project['session_id'])[1],token)

    def test_schedule_input_is_required_and_not_ignored_in_other_modes(self):
        _, project = self.create_project()
        self.assertEqual(self.chat(project,intent='schedule')[0],422)
        self.assertEqual(self.chat(project,schedule={'available_slots':SLOTS})[0],422)

    def test_generated_links_and_configured_secrets_are_rejected(self):
        _, project = self.create_project()
        self.seed_draft(project)
        for value, code in [('https://invented.invalid','WBS_LINK_ERROR'),('SECRET_SCHEDULE_KEY','WBS_SECRET')]:
            generated = work()
            generated['tasks'][0]['deliverable'] = value
            with self.subTest(value=value),patch.dict('os.environ',{'GMS_API_KEY':'SECRET_SCHEDULE_KEY'}), \
                 patch('backend.agent.runtime.complete',return_value={'role':'assistant','content':json.dumps(generated)}):
                result = self.request_schedule(project)[1]
            self.assertEqual(result['errors'][-1]['code'],code)
            self.assertIsNone(result['schedule'])

    def test_plan_save_revalidates_edited_dependencies(self):
        _, project = self.create_project()
        self.seed_draft(project)
        result = self.request_schedule(project,[task()])[1]
        original = result['schedule']['plan_payload']
        for dependency in ('missing',original['wbs'][1]['task_id']):
            payload = deepcopy(original)
            payload['wbs'][0]['dependency'] = [dependency]
            with self.subTest(dependency=dependency):
                self.assertEqual(self.call('POST','/plans',payload)[0],422)
        self.assertEqual(self.call('GET','/plans')[1],[])


if __name__ == '__main__':
    unittest.main(verbosity=2)
