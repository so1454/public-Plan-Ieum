"""저장 계획을 읽기 전용으로 Markdown/CSV로 만든다. 모델 호출은 없다."""
import csv
import io
import json
import os
import re
from datetime import datetime
from urllib.parse import urlsplit

from pydantic import ValidationError

from .schemas import PlanOut
from .projects import KST
from .agent.draft import DraftDocument, DraftError, build, render_markdown, text


class ExportError(Exception):
    def __init__(self, message):
        self.safe_message=message
        super().__init__(message)


def validate(plan):
    try:
        return PlanOut.model_validate(plan).model_dump(mode='json')
    except ValidationError:
        raise ExportError('저장된 계획의 형식을 확인해 주세요.') from None


def check_secrets(value):
    if any(os.getenv(key,'').strip() and os.getenv(key,'').strip() in value
           for key in ('GMS_API_KEY','GOV24_API_KEY','KOSIS_API_KEY','KCI_API_KEY')):
        raise ExportError('출력에 인증정보가 포함되어 내려받기를 중단했습니다. 저장 내용을 확인하세요.')


def display_time(value):
    return datetime.fromisoformat(value).astimezone(KST).strftime('%Y-%m-%d %H:%M')


def markdown(plan):
    plan=validate(plan)
    document=plan['document']
    structured=False
    if isinstance(document.get('edited_markdown'),str):
        body=document['edited_markdown']
        mode='사용자가 직접 수정한 문서'
    elif 'ideas' in document or 'requirements' in document:
        try:
            content={key:value for key,value in document.items() if key in DraftDocument.model_fields}
            checked=build(json.dumps(content,ensure_ascii=False),plan['sources'],document.get('idea_selection'))
            body=render_markdown(DraftDocument.model_validate(checked['document']),plan['sources'],with_schedule=True,
                                 selection=checked['selection'],wbs=plan['wbs'])
            structured=True
        except (DraftError,ValidationError):
            raise ExportError('초안의 필수 항목이나 출처 연결을 확인할 수 없습니다. 문서를 검토해 주세요.') from None
        mode='교육용 부분 초안 · AI 제안 · 사용자 검토 필요'
    else:
        lines=['# '+text(plan['title']),'','> 사용자 저장 내용 · 근거와 사실성은 별도 확인']
        for key,value in document.items():
            lines += ['## '+text(key),text(value if isinstance(value,str) else json.dumps(value,ensure_ascii=False))]
        body='\n\n'.join(lines)
        mode='사용자 저장 내용'
    lines=[body.rstrip(),'','---','','## 저장 정보',
        '- 계획: '+text(plan['title']),'- 문서 상태: '+mode,
        '- 저장 시각(KST): '+display_time(plan['updated_at']),
        '- 계획 범위(KST): '+display_time(plan['start_at'])+' ~ '+display_time(plan['end_at'])]
    if not structured:
        lines += ['', '## 저장된 사전기획 WBS',
        '> 예상 작업시간입니다. 개발 공수 견적이나 확정 소요시간이 아닙니다.',
        '', '| 작업 ID | 단계 | 작업 | 시작(KST) | 종료(KST) | 예상 분 | 선행 작업 | 산출물 | 상태 |',
        '|---|---|---|---|---|---:|---|---|---|']
    for task in ([] if structured else plan['wbs']):
        cells=[task['task_id'],task['phase'],task['task_name'],display_time(task['start_at']),display_time(task['end_at']),
               task['estimated_minutes'],', '.join(task['dependency']),task['deliverable'],task['status']]
        lines.append('| '+' | '.join(text(value) for value in cells)+' |')
    if not structured:
        lines += ['',f"예상 작업시간 합계: {sum(task['estimated_minutes'] for task in plan['wbs'])}분",'', '## 저장된 출처 목록']
    known=set()
    for source in plan['sources']:
        url=source.get('source_url')
        if not isinstance(url,str) or not re.match(r'^https?://[^\s<>"\']+$',url):
            raise ExportError('저장된 출처 링크를 안전하게 표시할 수 없습니다.')
        try:
            parsed=urlsplit(url)
            if not parsed.hostname or parsed.username or parsed.password:
                raise ValueError
        except ValueError:
            raise ExportError('저장된 출처 링크의 형식을 확인해 주세요.') from None
        known.add(url)
        if not structured:
            lines.append('- '+text(source.get('source_id','식별자 미확인'))+' · '+text(source.get('title','제목 미확인'))+' · <'+url+'>')
    if not known:lines.append('등록된 출처가 없습니다. 사실·근거를 확인한 문서로 간주하지 마세요.')
    value='\n'.join(lines).rstrip()+'\n'
    if any(url not in known and url.rstrip('.,;') not in known for url in re.findall(r'https?://[^\s<>\]\)"\']+',value)):
        raise ExportError('문서의 링크가 저장된 출처와 연결되지 않습니다. 출처를 검토해 주세요.')
    check_secrets(value)
    return value.encode('utf-8')


def cell(value):
    value='' if value is None else str(value)
    if value.lstrip('\ufeff \t\r\n').startswith(('=','+','-','@')) or value.startswith(('\t','\r','\n')):
        value="'"+value
    return value


def csv_bytes(plan):
    plan=validate(plan)
    output=io.StringIO(newline='')
    writer=csv.writer(output,quoting=csv.QUOTE_ALL,lineterminator='\r\n')
    writer.writerow(['작업 ID','단계','작업명','시작 시각(KST)','종료 시각(KST)','예상 분','선행 작업','산출물','상태'])
    for task in plan['wbs']:
        values=[task['task_id'],task['phase'],task['task_name'],display_time(task['start_at']),display_time(task['end_at']),
                task['estimated_minutes'],', '.join(task['dependency']),task['deliverable'],task['status']]
        writer.writerow([cell(value) for value in values])
    value=output.getvalue()
    check_secrets(value)
    return value.encode('utf-8-sig')
