"""확인값·가설·제안을 구분하는 교육용 11항목 Markdown 문서."""
from datetime import datetime, timedelta, timezone
from .comparison import markdown as comparison_markdown

PROVIDERS={'statistics':'KOSIS','public_services':'정부24','research':'KCI'}


def render(document,sources,text,*,with_schedule=False,selection=None,wbs=None):
    lines=['# '+text(document.title),'',
        '> 교육용 기획 초안 · AI 제안 · 사용자 미확정 · '+('저장된 WBS 첨부' if with_schedule else 'WBS 미생성'),
        '> 교육용 11항목 구조이며 공식 서식 적합성·문장 사실성 검토는 별도입니다.','']
    def heading(number,title):lines.extend(['',f'## {number}. {title}',''])
    def bullet(value):lines.append('- '+text(value))
    planning=document.planning
    heading(1,'사업 개요')
    lines.append(text(document.overview))
    if planning:
        lines.extend(['','목적 — 제안: '+text(planning.purpose_proposal)])
        for goal in planning.goals:bullet('목표 — 제안: '+goal)
    else:lines.append('목적·목표 세부 항목 미작성: 새 초안을 생성해 검토하세요.')
    heading(2,'추진 배경 및 필요성 — 가설')
    lines.extend([text(document.problem_hypothesis),'','> 출처 연결은 가설의 입증이나 인과관계 확인을 뜻하지 않습니다.'])
    heading(3,'대상 사용자 및 페르소나 — 가설')
    lines.append(text(document.target_hypothesis))
    if document.persona:
        chosen=document.persona;p=chosen.persona
        lines.extend(['','### 선택한 페르소나 — 조사 전 가설','',text(p.persona_id)+' · '+text(p.label),
            '상황: '+text(p.situation),'목표: '+text(p.goal),'어려움: '+text(p.pain_point),'선택 사유: '+text(chosen.reason)])
        for item in p.assumptions:bullet('확인할 가설: '+item)
        lines.extend(['','> 선택은 실사용자 조사나 지원 자격 확인을 뜻하지 않습니다.'])
    else:lines.append('페르소나 미선택: 대상 가설 문장만 있는 상태입니다.')
    heading(4,'현황 및 조사자료 분석')
    reviews={item.source_id:item for item in planning.source_reviews} if planning else {}
    for source in sources:
        lines.extend(['### '+text(source['title']),'',text(source['source_id'])+' · '+PROVIDERS.get(source.get('kind'),'제공처 미확인')])
        review=reviews.get(source['source_id'])
        lines.append('선정 이유 — 가설: '+text(review.selection_reason_hypothesis) if review else '선정 이유 미작성·적합성 검토 필요')
        lines.append('한계: '+text(review.limitation) if review else '제목·날짜 등 메타데이터이며 내용의 의미 적합성은 미확인입니다.')
    parts=comparison_markdown(document.analysis,text)
    split=next((i for i,line in enumerate(parts) if line.startswith('## AS-IS')),len(parts))
    heading(5,'기존 공공서비스 비교')
    lines.extend(parts[1:split])
    heading(6,'서비스 아이디어 3종 비교 및 선택')
    comparisons={item.idea_id:item for item in planning.idea_comparisons} if planning else {}
    for idea in document.ideas:
        lines.extend(['### '+idea.idea_id+' '+text(idea.title),'',text(idea.description),
            '참고 출처ID: '+', '.join(text(value) for value in idea.source_ids)])
        item=comparisons.get(idea.idea_id)
        if item:
            lines.extend(['가치 — 제안: '+text(item.value_proposal),'한계·절충 — 가설: '+text(item.tradeoff),
                          '확인 질문: '+text(item.verification_question)])
        else:lines.append('가치·한계·비교 질문 미작성')
    lines.extend(['',('초안 작성 기준: ' if selection else '선택 제안: ')+document.selected_idea_id+' — '+text(document.selection_reason)])
    if selection:
        lines.extend(['사용자 선택 확정: '+selection['selected_idea_id']+' — '+text(selection['reason']),
            '> 아이디어만 선택했으며 문서 전체 승인과 다릅니다.'])
        if selection['selected_idea_id']!=document.selected_idea_id:
            lines.append('> 선택안 변경으로 아래 요구사항은 이전 안의 초안입니다. 일정 생성 전에 재생성하세요.')
    heading(7,'AS-IS / TO-BE 개선 방향')
    lines.extend(parts[split+1:] if split<len(parts) else ['전환 분석 미생성: 현황 가설과 개선 제안을 추가로 검토하세요.'])
    heading(8,'목표 서비스 및 요구사항 정의 — 제안')
    for req in document.requirements:
        lines.extend(['### '+text(req.requirement_id)+' · '+req.priority,'',text(req.description),
            '검증 기준 — 제안: '+text(req.acceptance),'참고 출처ID: '+', '.join(text(value) for value in req.source_ids),''])
    heading(9,'사전기획 WBS')
    if wbs:
        lines.extend(['> 예상 작업시간입니다. 개발 공수 견적이나 확정 소요시간이 아닙니다.','',
            '| 작업 ID | 단계 | 작업 | 시작(KST) | 종료(KST) | 예상 분 | 선행 작업 | 산출물 | 상태 |',
            '|---|---|---|---|---|---:|---|---|---|'])
        def kst(value):return datetime.fromisoformat(value).astimezone(timezone(timedelta(hours=9))).strftime('%Y-%m-%d %H:%M')
        for row in wbs:
            values=[row['task_id'],row['phase'],row['task_name'],kst(row['start_at']),kst(row['end_at']),
                    row['estimated_minutes'],', '.join(row['dependency']),row['deliverable'],row['status']]
            lines.append('| '+' | '.join(text(value) for value in values)+' |')
        lines.extend(['',f"예상 작업시간 합계: {sum(row['estimated_minutes'] for row in wbs)}분"])
    else:lines.append('WBS 미생성: 초안과 가용 시간 검토 후 별도 일정 요청으로 생성하세요.')
    heading(10,'기대효과·미확인 사항 및 후속 검토')
    if planning:
        for item in planning.expected_effects:
            bullet('기대효과 — 가설: '+item.effect_hypothesis)
            bullet('확인 방법: '+item.verification_method)
    else:lines.append('기대효과·확인 방법 미작성: 확정 성과로 간주하지 마세요.')
    bullet('실제 통계 수치·연구 결론·인과관계·현재 신청 가능·개인 자격은 확인하지 않았습니다.')
    bullet('예산·개인정보·접근성·기술 타당성·최신 공식 작성 지침은 추가 검토가 필요합니다.')
    for item in document.follow_up:bullet(item)
    heading(11,'출처 목록')
    for source in sources:
        period=source.get('publication_date') or source.get('updated_at') or source.get('period_end') or '미제공'
        lines.extend(['- '+text(source['source_id'])+' · '+text(source['title'])+' · '+PROVIDERS.get(source.get('kind'),'제공처 미확인'),
            '  자료 시점(제공 정밀도 유지): '+text(period)+' · 조회: '+text(source.get('retrieved_at') or '미기록'),
            '  <'+source['source_url']+'>'])
    return '\n'.join(lines).rstrip()+'\n'
