import os
from pathlib import Path
import xml.etree.ElementTree as ET

import requests
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / '.env')


def main():
    api_key = os.getenv("KCI_API_KEY")
    if not api_key:
        print("중단: KCI_API_KEY가 없습니다.")
        return

    params = {
        "key": api_key,
        "apiCode": "articleSearch",
        "title": "청년",
        "page": 1,
        "displayCount": 3,
    }

    try:
        response = requests.get(
            "https://open.kci.go.kr/po/openapi/openApiSearch.kci",
            params=params,
            timeout=10,
        )
        print("HTTP 상태:", response.status_code)
        response.raise_for_status()
        root = ET.fromstring(response.content)
    except requests.RequestException as error:
        print("호출 실패:", type(error).__name__)
        return
    except ET.ParseError:
        print("응답 실패: XML로 읽을 수 없습니다.")
        print("응답 형식:", response.headers.get("Content-Type"))
        return

    print("XML 최상위 태그:", root.tag)
    print("검색 총건수:", root.findtext(".//result/total"))
    records = root.findall(".//record")
    print("받은 논문 수:", len(records))

    for record in records:
        article = record.find("articleInfo")
        if article is None:
            print("미확인: articleInfo가 없습니다.")
            continue
        print({
            "article_id": article.get("article-id"),
            "title": article.findtext("title-group/article-title"),
            "url": article.findtext("url"),
        })
        
    # =========================================== 
    # 검색 결과에서 첫 번째 논문의 ID를 가져온다.
    if not records:
        print("상세 조회 중단: 검색된 논문이 없습니다.")
        return

    first_article = records[0].find("articleInfo")
    article_id = (
        first_article.get("article-id")
        if first_article is not None
        else None
    )
    if not article_id:
        print("상세 조회 중단: 논문 ID가 없습니다.")
        return

    detail_params = {
        "key": api_key,
        "apiCode": "articleDetail",
        "id": article_id,
    }

    try:
        detail_response = requests.get(
            "https://open.kci.go.kr/po/openapi/openApiSearch.kci",
            params=detail_params,
            timeout=10,
        )
        print("상세 HTTP 상태:", detail_response.status_code)
        detail_response.raise_for_status()
        detail_root = ET.fromstring(detail_response.content)
    except requests.RequestException as error:
        print("상세 호출 실패:", type(error).__name__)
        return
    except ET.ParseError:
        print("상세 응답 실패: XML로 읽을 수 없습니다.")
        return

    detail = detail_root.find(".//record/articleInfo")
    if detail is None:
        print("미통과: 상세 응답에 논문 정보가 없습니다.")
        return

    print("요청한 논문 ID:", article_id)
    print("응답한 논문 ID:", detail.get("article-id"))
    print("상세 제목:", detail.findtext("title-group/article-title"))
    print("상세 출처:", detail.findtext("url"))
    print("DOI:", detail.findtext("doi"))

    # 초록은 중간 그룹 태그 아래에도 있으므로 하위 전체에서 찾는다.
    abstracts = detail.findall(".//abstract[@lang='original']")
    abstract = next(("".join(node.itertext()).strip() for node in abstracts
                     if "".join(node.itertext()).strip()), None)
    print("원어 초록 존재:", bool(abstract))


if __name__ == "__main__":
    main()
