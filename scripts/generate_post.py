
import os
import re
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path

from openai import OpenAI

# 기본 설정
JST = ZoneInfo("Asia/Tokyo")
TODAY = datetime.now(JST).date()
POST_DIR = Path("_posts")

MODEL = os.getenv("OPENAI_MODEL", "gpt-6.3-astra")

TOPICS = [
    "サッカー中継・無料ライブ配信の視聴方法",
    "プレミアリーグ・海外サッカーの視聴ガイド",
    "NBAの視聴方法・配信サービス比較",
    "日本プロ野球の試合日程・視聴方法",
    "MLB・メジャーリーグの視聴方法",
    "スポーツ配信サービスの選び方と比較",
    "サッカー・バスケットボールの初心者向け解説",
]

def main():
    api_key = os.environ.get("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("OPENAI_API_KEY が設定されていません")

    POST_DIR.mkdir(parents=True, exist_ok=True)

    # 毎日異なるテーマを選択
    topic = TOPICS[TODAY.toordinal() % len(TOPICS)]

    # 同じ日付の記事を重複生成しない
    existing = list(POST_DIR.glob(f"{TODAY}-*.md"))
    if existing:
        print(f"本日の記事はすでに存在します: {existing[0]}")
        return

    client = OpenAI(api_key=api_key)

    prompt = f"""
あなたは日本のスポーツ情報に詳しいプロのSEOライターです。

今日の日付: {TODAY}
記事テーマ: {topic}

以下の条件で日本語の情報記事を作成してください。

【執筆条件】
- 日本語100%
- SEO・GEO・CTRを意識したタイトルと構成
- 検索ユーザーの疑問に直接答える
- 独自性のある詳しい情報を提供する
- H2、H3見出しを適切に使用
- 約2500〜3500文字を目安にする
- 初心者にも分かりやすく説明する
- 関連キーワードを自然に含める
- 読みやすいMarkdown形式にする

【情報の正確性】
- Web検索を利用して最新情報を確認する
- 配信サービスの料金・対応試合・放送予定は
  公式情報を優先する
- 無料視聴の可否を誤解させない
- 未確認の情報や架空のURLを作らない
- 情報源として利用した公式ページへのリンクを記載する
- 確認できない情報は断定しない

【記事構成】
1. 導入文
2. 最新情報と基本知識
3. 視聴方法・サービスの比較
4. 選び方と注意点
5. よくある質問（FAQ）
6. まとめ

本文だけを出力してください。
タイトルやFront Matterは出力しないでください。
"""

    response = client.responses.create(
        model=MODEL,
        tools=[{"type": "web_search"}],
        input=prompt,
    )

    article = response.output_text.strip()

    if len(article) < 1000:
        raise RuntimeError("生成された記事が短すぎます")

    # Markdownコード 블록 제거
    article = re.sub(r"^```(?:markdown)?\s*", "", article)
    article = re.sub(r"\s*```$", "", article)

    # タイトルを別途生成
    title_response = client.responses.create(
        model=MODEL,
        input=(
            "次の記事に合う自然でクリック率の高い日本語SEOタイトルを"
            "1つだけ作成してください。記号や説明は不要です。\n\n"
            + article[:3000]
        ),
    )
    title = title_response.output_text.strip().strip('"「」')

    # ファイル名
    slug = f"sports-guide-{TODAY.strftime('%Y%m%d')}"
    filename = POST_DIR / f"{TODAY}-{slug}.md"

    # Chirpy用Front Matter
    front_matter = f"""---
title: "{title.replace(chr(34), chr(39))}"
date: {TODAY.isoformat()} 09:00:00 +0900
categories: [スポーツ]
tags: [スポーツ中継, ライブ配信, 視聴方法]
description: "{title.replace(chr(34), chr(39))}"
lang: ja
---

"""

    filename.write_text(
        front_matter + article + "\n",
        encoding="utf-8"
    )

    print(f"記事を作成しました: {filename}")
    print(f"タイトル: {title}")


if __name__ == "__main__":
    main()

