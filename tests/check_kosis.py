import os
from pathlib import Path

import requests
from dotenv import load_dotenv

from urllib.parse import quote, quote_plus

load_dotenv(Path(__file__).resolve().parents[1] / '.env')


def search_statistics(query: str):
    api_key = os.getenv("KOSIS_API_KEY")
    if not api_key:
        print("중단: KOSIS_API_KEY가 없습니다.")
        return

    params = {
        "method": "getList",
        "apiKey": api_key,
        "searchNm": query,
        "format": "json",
        "content": "json",
        "jsonVD": "Y",
        "startCount": 1,
        "resultCount": 3,
    }

    try:
        response = requests.get(
            "https://kosis.kr/openapi/statisticsSearch.do",
            params=params,
            timeout=10,
        )
        print("HTTP 상태:", response.status_code)
        response.raise_for_status()
        data = response.json()
    except requests.exceptions.JSONDecodeError as error:
        print("JSON 오류:", error.msg)
        print("오류 위치:", error.pos)

        safe_text = response.text.replace(api_key, "[KEY]")
        safe_text = safe_text.replace(quote(api_key, safe=""), "[KEY]")
        print("본문 앞부분:", repr(safe_text[:300]))
        return
    except requests.RequestException as error:
        print("호출 실패:", type(error).__name__)
        return

    if not isinstance(data, list):
        print("미통과: 예상한 목록 응답이 아닙니다.")
        if isinstance(data, dict):
            print("응답 필드:", list(data.keys()))
        return

    results = []

    for item in data:
        results.append({
            "org_id": item.get("ORG_ID"),
            "table_id": item.get("TBL_ID"),
            "title": item.get("TBL_NM"),
            "period_end": item.get("END_PRD_DE"),
            "source_url": item.get("LINK_URL"),
        })

    return results



if __name__ == "__main__":
    result = search_statistics("청년 고용")

    if result is not None:
        print("받은 결과 수:", len(result))
        for item in result:
            print(item)