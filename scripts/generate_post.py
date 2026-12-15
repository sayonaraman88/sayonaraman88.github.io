
import os
import re
import json
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path

from openai import OpenAI

# 기본 경로 및 설정
BASE_DIR = Path(__file__).resolve().parent.parent
JST = ZoneInfo("Asia/Tokyo")
TODAY = datetime.now(JST).date()

POST_DIR = BASE_DIR / "_posts"
KEYWORDS_FILE = BASE_DIR / "keywords.json"
PROMPT_FILE = BASE_DIR / "prompts" / "seo_geo_master.txt"

MODEL = os.getenv("OPENAI_MODEL", "gpt-6.3-astra")


def load_keywords():
    if not KEYWORDS_FILE.exists():
        raise FileNotFoundError("keywords.json 파일이 없습니다.")

    data = json.loads(KEYWORDS_FILE.read_text(encoding="utf-8"))

    if "keywords" not in data:
        raise ValueError("keywords.json에 keywords 배열이 없습니다.")

    return data


def load_master_prompt():
    if not PROMPT_FILE.exists():
        raise FileNotFoundError("seo_geo_master.txt 파일이 없습니다.")

    return PROMPT_FILE.read_text(encoding="utf-8")


def select_keyword(data):
    for item in data["keywords"]:
        if item.get("status") == "pending":
            return item

    return None


def generate_article(client, master_prompt, keyword):
    request = f"""
{master_prompt}

--------------------------------------------------
今回の投稿作成依頼
--------------------------------------------------

- 주제: {keyword["topic"]}
- メインキーワード: {keyword["keyword"]}
- カテゴリー: {keyword["category"]}
- コンテンツ対象国: 日本
- 執筆言語: 日本語
- 検索対象: Google Japan
- 情報基準日: {TODAY.isoformat()}
- 本文: 空白を含めて5,000〜7,000文字以内

重要:
必ずWeb検索を実行し、最新の公式情報を確認してください。
公式情報と信頼できる外部情報を優先してください。
実際に確認していない経験や統計を作らないでください。
情報源のURLを明記してください。

以下のJSON形式だけで出力してください。
Markdownコードブロックや前置きは不要です。

{{
  "seo_titles": [
    "SEOタイトル案1",
    "SEOタイトル案2",
    "SEOタイトル案3"
  ],
  "recommended_title": "最終推薦タイトル",
  "meta_description": "検索結果向けのメタ説明",
  "main_keyword": "{keyword["keyword"]}",
  "sub_keywords": ["関連キーワード"],
  "longtail_keywords": ["ロングテールキーワード"],
  "search_intent": "検索意図の説明",
  "body_markdown": "H1を1つ含むMarkdown本文",
  "verification_markdown": "公式情報の確認状況、差別化した情報、情報基準日、追加更新が必要な内容"
}}

本文の条件:
- body_markdownは5,000〜7,000文字以内
- SEOタイトル案は3つ
- 本文にはH1を1つだけ使用
- FAQは4〜6問
- 公式情報へのリンクを本文中に掲載
- 本文と検証結果を重複させない
- 事実を確認できない場合は断定しない
"""

    response = client.responses.create(
        model=MODEL,
        tools=[{"type": "web_search"}],
        text={"format": {"type": "json_object"}},
        input=request,
    )

    result_text = response.output_text.strip()

    result_text = re.sub(
        r"^```(?:json)?\s*|\s*```$",
        "",
        result_text
    )

    result = json.loads(result_text)

    required = [
        "seo_titles",
        "recommended_title",
        "meta_description",
        "main_keyword",
        "sub_keywords",
        "longtail_keywords",
        "search_intent",
        "body_markdown",
        "verification_markdown",
    ]

    for field in required:
        if field not in result:
            raise ValueError(f"生成結果に必要な項目がありません: {field}")

    body = result["body_markdown"].strip()
    body_length = len(body)

    if not 5000 <= body_length <= 7000:
        raise ValueError(
            f"本文の文字数が条件外です: {body_length}文字。"
            "記事を保存せず、次回実行時に再生成してください。"
        )

    if len(re.findall(r"^# ", body, flags=re.MULTILINE)) != 1:
        raise ValueError("本文のH1は1つにしてください。")

    if len(result["seo_titles"]) != 3:
        raise ValueError("SEOタイトルは3つ必要です。")

    return result


def save_article(result, keyword):
    POST_DIR.mkdir(parents=True, exist_ok=True)

    slug = f"sports-guide-{TODAY.strftime('%Y%m%d')}"
    filename = POST_DIR / f"{TODAY}-{slug}.md"

    if filename.exists():
        print(f"本日の記事はすでに存在します: {filename}")
        return False

    title = result["recommended_title"].strip()
    description = result["meta_description"].strip()

    # YAMLで安全に扱えるようJSON形式で文字列化
    front_matter = f"""---
title: {json.dumps(title, ensure_ascii=False)}
date: {TODAY.isoformat()} 09:00:00 +0900
categories: [{json.dumps(keyword["category"], ensure_ascii=False)}]
tags: [スポーツ中継, ライブ配信, 視聴方法]
description: {json.dumps(description, ensure_ascii=False)}
lang: ja
seo_titles: {json.dumps(result["seo_titles"], ensure_ascii=False)}
main_keyword: {json.dumps(result["main_keyword"], ensure_ascii=False)}
sub_keywords: {json.dumps(result["sub_keywords"], ensure_ascii=False)}
longtail_keywords: {json.dumps(result["longtail_keywords"], ensure_ascii=False)}
search_intent: {json.dumps(result["search_intent"], ensure_ascii=False)}
---

"""

    content = (
        front_matter
        + result["body_markdown"].strip()
        + "\n\n## 情報の確認・検証結果\n\n"
        + result["verification_markdown"].strip()
        + "\n"
    )

    filename.write_text(content, encoding="utf-8")

    print(f"記事を作成しました: {filename}")
    print(f"タイトル: {title}")
    print(f"本文文字数: {len(result['body_markdown'])}")

    return True


def mark_keyword_published(data, keyword):
    for item in data["keywords"]:
        if (
            item.get("keyword") == keyword["keyword"]
            and item.get("status") == "pending"
        ):
            item["status"] = "published"
            item["published_at"] = TODAY.isoformat()
            break
    else:
        raise RuntimeError("対象キーワードの状態を更新できません。")

    KEYWORDS_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(f"キーワードをpublishedに変更しました: {keyword['keyword']}")


def main():
    api_key = os.environ.get("OPENAI_API_KEY")

    if not api_key:
        raise RuntimeError("OPENAI_API_KEY が設定されていません。")

    data = load_keywords()
    keyword = select_keyword(data)

    if keyword is None:
        print("未使用のpendingキーワードはありません。")
        return

    POST_DIR.mkdir(parents=True, exist_ok=True)

    existing = list(POST_DIR.glob(f"{TODAY}-*.md"))

    if existing:
        print(f"本日の記事はすでに存在します: {existing[0]}")
        return

    master_prompt = load_master_prompt()
    client = OpenAI(api_key=api_key)

    print(f"記事テーマ: {keyword['topic']}")
    print(f"メインキーワード: {keyword['keyword']}")

    result = generate_article(client, master_prompt, keyword)

    created = save_article(result, keyword)

    if created:
        mark_keyword_published(data, keyword)

    print("自動記事生成処理が完了しました。")


if __name__ == "__main__":
    main()
