"""11항목 문서의 내용·출처·구형 호환과 일정 중복 없는 내보내기를 검사한다."""
import json
import re
import unittest
from copy import deepcopy
from unittest.mock import patch

from test_draft import document,SOURCE
import test_exports as export_support
from backend.agent.draft import build,build_selected,DraftError
from backend import exports


class DocumentTests(unittest.TestCase):
    def test_all_eleven_numbered_sections_and_planning_content(self):
        result=build_selected(json.dumps(document()),[SOURCE],None)
        self.assertEqual(re.findall(r'^## (\d+)\.',result['markdown'],re.M),[str(i) for i in range(1,12)])
        for text in ['목적 — 제안','기대효과 — 가설','확인 방법','선정 이유 — 가설','가치 — 제안','WBS 미생성']:
            self.assertIn(text,result['markdown'])

    def test_missing_planning_remains_readable_but_new_generation_is_rejected(self):
        old=document();old.pop('planning')
        self.assertIn('기대효과·확인 방법 미작성',build(json.dumps(old),[SOURCE])['markdown'])
        with self.assertRaises(DraftError) as error:build_selected(json.dumps(old),[SOURCE],None)
        self.assertEqual(error.exception.code,'DRAFT_PLANNING_ERROR')

    def test_invented_source_in_review_is_rejected(self):
        value=document();value['planning']['source_reviews'][0]['source_id']='invented:X'
        with self.assertRaises(DraftError):build_selected(json.dumps(value),[SOURCE],None)

    def test_duplicate_idea_comparison_is_rejected(self):
        value=document();value['planning']['idea_comparisons'][2]['idea_id']='I01'
        with self.assertRaises(DraftError):build_selected(json.dumps(value),[SOURCE],None)

    def test_expected_effect_secret_or_unverified_link_rejected(self):
        for text in ['PRIVATE_EFFECT_KEY','https://invented.invalid']:
            value=document();value['planning']['expected_effects'][0]['effect_hypothesis']=text
            with patch.dict('os.environ',{'GMS_API_KEY':'PRIVATE_EFFECT_KEY'}),self.assertRaises(DraftError):
                build_selected(json.dumps(value),[SOURCE],None)

    def test_unused_model_commentary_is_not_saved_or_executed(self):
        value=document();value['planning_outline']='모델이 덧붙인 설명';value['fixed_fields']={'command':'untrusted'}
        result=build_selected(json.dumps(value),[SOURCE],None)
        self.assertEqual(result['ignored_model_field_count'],2)
        self.assertNotIn('planning_outline',result['document'])
        self.assertNotIn('untrusted',result['markdown'])


class SavedDocumentTests(unittest.TestCase):
    setUp=export_support.ExportTests.setUp
    tearDown=export_support.ExportTests.tearDown
    call=export_support.ExportTests.call
    create_project=export_support.ExportTests.create_project
    payload=export_support.ExportTests.payload
    saved=export_support.ExportTests.saved

    def test_saved_wbs_is_inside_section_nine_without_appendix_duplication(self):
        plan=self.saved(True)
        value=exports.markdown(plan).decode('utf-8')
        self.assertEqual(re.findall(r'^## (\d+)\.',value,re.M),[str(i) for i in range(1,12)])
        self.assertEqual(value.count('예상 작업시간 합계: 60분'),1)
        self.assertIn('2026-11-19 11:00',value)
