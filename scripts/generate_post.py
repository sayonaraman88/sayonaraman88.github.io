
import os
import re
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path

from openai import OpenAI

# =====================================
# 기본 설정
# =====================================

BASE_DIR = Path(__file__).resolve().parent.parent

JST = ZoneInfo("Asia/Tokyo")
TODAY = datetime.now(JST).date()

POST_DIR = BASE_DIR / "_posts"
KEYWORDS_FILE = BASE_DIR / "keywords.json"
PUBLISHED_FILE = BASE_DIR / "published_keywords.json"
PROMPT_FILE = BASE_DIR / "prompts" / "seo_geo_master.txt"

MODEL = os.getenv("OPENAI_MODEL", "gpt-6.3-astra")


# =====================================
# 파일 읽기 및 저장
# =====================================

def load_keywords():
    with open(KEYWORDS_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def load_published():
    if not PUBLISHED_FILE.exists():
        return []

    with open(PUBLISHED_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def save_published(data):
    with open(PUBLISHED_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def load_master_prompt():
    return PROMPT_FILE.read_text(encoding="utf-8")


# =====================================
# 키워드 선택
# =====================================

def select_keyword(keywords, published):
    for item in keywords:
        slug = item["slug"]

        if slug not in published:
            return item

    return None


# =====================================
# AI 글 생성
# =====================================

def generate_article(client, master_prompt, keyword):

    request = f"""
{master_prompt}

========================================
이번 게시글 작성 요청
========================================

주제: {keyword['keyword']}
메인 키워드: {keyword['keyword']}
카테고리: {keyword['category']}
콘텐츠 대상 국가: 일본
작성 언어: 일본어
검색 대상: Google Japan
정보 기준일: {TODAY.isoformat()}

본문 분량은 공백 포함 5,000~7,000자를 목표로 작성하세요.
단, 분량을 억지로 맞추기 위해 불필요한 내용을 추가하지 마세요.

웹 검색으로 최신 정보를 조사하고 공식 자료를 우선 활용하세요.
실제로 확인하지 않은 경험, 통계, 가격, URL을 만들지 마세요.

아래 JSON 형식으로 결과를 작성하세요.

{{
  "seo_titles": [
    "SEOタイトル案1",
    "SEOタイトル案2",
    "SEOタイトル案3"
  ],
  "recommended_title": "最終推薦タイトル",
  "meta_description": "メタディスクリプション",
  "body_markdown": "Markdown形式の本文",
  "verification_markdown": "情報確認と検証結果"
}}

작성 주의사항:
- 일본어로 작성
- 본문에 H1은 하나만 사용
- FAQ 4~6개 포함
- 공식 출처 링크 포함
- 검색 의도에 맞는 독창적인 정보 제공
- 사실 확인이 어려운 내용은 단정하지 않기
- SEO 메타데이터와 본문을 구분
- JSON 이외의 설명은 출력하지 않기
"""

    response = client.responses.create(
        model=MODEL,
        tools=[{"type": "web_search"}],
        text={"format": {"type": "json_object"}},
        input=request,
    )

    output = response.output_text.strip()

    # JSON 결과 파싱
    output = re.sub(r"^```(?:json)?\s*", "", output)
    output = re.sub(r"\s*```$", "", output)

    try:
        result = json.loads(output)

    except json.JSONDecodeError:
        # JSON 형식이 아닌 결과가 나오면 일반 글로 활용
        print("JSON 파싱 실패: 일반 Markdown 결과로 처리합니다.")

        title_response = client.responses.create(
            model=MODEL,
            input=(
                "次の記事に合う自然な日本語SEOタイトルを"
                "1つだけ作成してください。\n\n" + output[:4000]
            ),
        )

        return {
            "recommended_title": title_response.output_text.strip().strip('"「」'),
            "seo_titles": [],
            "meta_description": keyword["keyword"],
            "body_markdown": output,
            "verification_markdown": "生成された本文を使用しています。公開前に情報をご確認ください。",
        }

    # 누락된 항목에 대한 기본값
    body = result.get("body_markdown", "").strip()

    if not body:
        raise RuntimeError("본문 생성에 실패했습니다.")

    title = result.get("recommended_title", "").strip()

    if not title:
        title_response = client.responses.create(
            model=MODEL,
            input=(
                "次の記事に合う自然な日本語SEOタイトルを"
                "1つだけ作成してください。\n\n" + body[:4000]
            ),
        )
        title = title_response.output_text.strip().strip('"「」')

    result["recommended_title"] = title
    result["seo_titles"] = result.get("seo_titles", [])
    result["meta_description"] = result.get(
        "meta_description", keyword["keyword"]
    )
    result["verification_markdown"] = result.get(
        "verification_markdown", ""
    )
    result["body_markdown"] = body

    return result


# =====================================
# 게시글 저장
# =====================================

def save_article(result, keyword):

    POST_DIR.mkdir(parents=True, exist_ok=True)

    slug = keyword["slug"]
    filename = POST_DIR / f"{TODAY}-{slug}.md"

    title = result["recommended_title"].replace('"', "'")
    description = result["meta_description"].replace('"', "'")

    body = result["body_markdown"].strip()

    # 본문에 H1이 없으면 제목 추가
    if not re.search(r"^# ", body, flags=re.MULTILINE):
        body = f"# {title}\n\n" + body

    front_matter = f"""---
title: {json.dumps(title, ensure_ascii=False)}
date: {TODAY.isoformat()} 09:00:00 +0900
categories: [{json.dumps(keyword["category"], ensure_ascii=False)}]
tags: [スポーツ中継, ライブ配信, 視聴方法]
description: {json.dumps(description, ensure_ascii=False)}
lang: ja
---

"""

    content = (
        front_matter
        + body
        + "\n\n## SEOタイトル案\n\n"
        + "\n".join(
            f"- {t}" for t in result.get("seo_titles", [])
        )
        + "\n\n## 情報の確認・検証結果\n\n"
        + result.get("verification_markdown", "")
        + "\n"
    )

    filename.write_text(content, encoding="utf-8")

    print(f"記事を保存しました: {filename}")
    print(f"タイトル: {title}")
    print(f"本文文字数: {len(body)}")

    return filename


# =====================================
# 메인 실행
# =====================================

def main():

    api_key = os.environ.get("OPENAI_API_KEY")

    if not api_key:
        raise RuntimeError("OPENAI_API_KEY が設定されていません")

    POST_DIR.mkdir(parents=True, exist_ok=True)

    keywords = load_keywords()
    published = load_published()

    keyword = select_keyword(keywords, published)

    if keyword is None:
        print("すべてのキーワードを公開済みです。")
        return

    # 동일 slug 게시글 중복 확인
    existing = list(POST_DIR.glob(f"*-{keyword['slug']}.md"))

    if existing:
        print(f"既存の記事があります: {existing[0]}")
        if keyword["slug"] not in published:
            published.append(keyword["slug"])
            save_published(published)
        return

    print(f"今回のキーワード: {keyword['keyword']}")

    master_prompt = load_master_prompt()

    client = OpenAI(api_key=api_key)

    result = generate_article(
        client,
        master_prompt,
        keyword
    )

    filename = save_article(result, keyword)

    # 게시글 저장 성공 후 발행 기록 업데이트
    if filename.exists():
        published.append(keyword["slug"])
        save_published(published)

    print("記事の生成と保存が完了しました。")


if __name__ == "__main__":
    main()
