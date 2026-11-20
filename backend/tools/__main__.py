"""명세 보기와 단일 Tool 실습용 CLI. --list는 API를 호출하지 않는다."""
import argparse
import json

from .registry import catalog, run_tool

parser = argparse.ArgumentParser(description="기획이음 Tool 실습")
parser.add_argument("name", nargs="?")
parser.add_argument("--list", action="store_true", help="등록 명세 출력. API 호출 없음")
parser.add_argument("--query", default=None)
parser.add_argument("--limit", type=int, default=None)
parser.add_argument("--max-pages", type=int, default=None, help="정부24 페이지 상한(1~5)")
parser.add_argument("--article-id", default=None, help="KCI 검색 결과의 실제 논문 ID")
args = parser.parse_args()

if args.list:
    result = catalog()
elif args.name:
    arguments = {key:value for key,value in {
        "query":args.query, "limit":args.limit, "max_pages":args.max_pages,
        "article_id":args.article_id,
    }.items() if value is not None}
    result = run_tool(args.name, arguments)
else:
    parser.error("--list 또는 Tool 이름을 지정하세요.")
print(json.dumps(result, ensure_ascii=False, indent=2))
