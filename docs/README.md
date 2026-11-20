# 문서 안내

앱 실행 코드는 `backend/`, `frontend/`에 있습니다. 이 폴더는 사용 안내, 검증 근거, 이미지와 개발 과정 자료를 보관합니다.

## 먼저 볼 문서

- [제출용 통합 README](../README.md): 요구사항, Agent·Tool·API 설계, 구현 내용과 검증 결과
- [포트폴리오 README](../README.portfolio.md): 서비스 기획과 설계·개발 역량
- [최종 사용 안내](최종_사용안내.md)
- [요구사항 대조표](요구사항_대조표.md)
- [검증 체크리스트](검증_체크리스트.md)
- [개발·문제 해결 기록](개발_검증기록.md)

## 검증 근거

아래 JSON은 당시 실행한 결과의 스냅샷입니다. 기록에 남은 과거 파일 경로·촬영 상태·완료율은 현재 정리된 폴더나 최신 화면 상태와 다를 수 있습니다. 파일 정리는 기능 검증을 다시 실행한 것으로 간주하지 않습니다.

- [chat_verification_results.json](chat_verification_results.json)
- [comparison_verification_results.json](comparison_verification_results.json)
- [draft_verification_results.json](draft_verification_results.json)
- [export_verification_results.json](export_verification_results.json)
- [final_delivery_status.json](final_delivery_status.json)
- [final_smoke_results.json](final_smoke_results.json)
- [graph_verification_results.json](graph_verification_results.json)
- [interface_verification_results.json](interface_verification_results.json)
- [interpret_verification_results.json](interpret_verification_results.json)
- [logging_replan_sample.json](logging_replan_sample.json)
- [logging_verification_results.json](logging_verification_results.json)
- [memory_verification_results.json](memory_verification_results.json)
- [persona_verification_results.json](persona_verification_results.json)
- [portfolio_verification.json](portfolio_verification.json)
- [schedule_verification_results.json](schedule_verification_results.json)
- [selection_verification_results.json](selection_verification_results.json)
- [submission_verification.json](submission_verification.json)
- [tool_verification_results.json](tool_verification_results.json)
- [ui_verification_results.json](ui_verification_results.json)
- [verification_results.json](verification_results.json)

## 이미지

[images/](images/)에 서비스 화면과 기술 배지를 모았습니다. 두 README가 공통 이미지를 사용하며, 동일한 이미지의 중복 사본은 제거했습니다.

## 과거 기획·학습 자료

- [AI코어프로젝트_3회차_요구사항정의서.pdf](archive/AI코어프로젝트_3회차_요구사항정의서.pdf)
- [기획이음_개발인계서.md](archive/기획이음_개발인계서.md)
- [온보딩_UI_기획.md](archive/온보딩_UI_기획.md)
- [기획서_구조_검토.md](archive/기획서_구조_검토.md)
- [기획이음_API연결_학습교안.pdf](archive/기획이음_API연결_학습교안.pdf)
- [이어하기_메모.md](archive/이어하기_메모.md)
- [진행상태.md](archive/진행상태.md)
- [plan_request.json](archive/plan_request.json)

원본 기획 의도와 학습·인계 과정을 보존하기 위한 자료입니다. 과거 실행 명령은 당시 폴더 구조를 기준으로 작성됐으므로, 현재 실행 방법은 루트 README를 따릅니다.

## 정리 범위

- 임시 패키지·제작 스크립트·접근 가능한 실험 파일을 삭제했습니다. 삭제 권한이 제한된 테스트 폴더 7개는 Windows 임시 폴더로 분리하여 프로젝트 밖에 보관했습니다.
- 백엔드와 테스트의 Python 캐시 파일을 제거했습니다. 권한으로 삭제되지 않는 빈 캐시 폴더는 남아 있으며, 캐시는 실행 시 다시 만들어질 수 있습니다.
- 촬영 작업용 `capture-plan.json`을 제거했습니다.
- 앱 코드, 환경 설정, 실제 DB, 데모 복원 데이터와 테스트 소스는 유지했습니다.
