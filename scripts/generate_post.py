
import os
import re
import json
import base64
from datetime import datetime
from zoneinfo import ZoneInfo
from pathlib import Path

from openai import OpenAI
from PIL import Image, ImageDraw, ImageFont


# ==========================================
# 기본 경로 및 설정
# ==========================================

BASE_DIR = Path(__file__).resolve().parents[1]

JST = ZoneInfo("Asia/Tokyo")
TODAY = datetime.now(JST).date()

POST_DIR = BASE_DIR / "_posts"
IMAGE_DIR = BASE_DIR / "assets" / "img" / "posts"

KEYWORDS_FILE = BASE_DIR / "keywords.json"
PUBLISHED_FILE = BASE_DIR / "published_keywords.json"
PROMPT_FILE = BASE_DIR / "prompts" / "seo_geo_master.txt"

MODEL = os.getenv("OPENAI_MODEL", "gpt-6.2-sol")
IMAGE_MODEL = os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-2.5-flare")

IMAGE_WIDTH = 1200
IMAGE_HEIGHT = 675


# ==========================================
# 파일 및 키워드 관리
# ==========================================

def load_keywords():
    if not KEYWORDS_FILE.exists():
        raise FileNotFoundError("keywords.json 파일을 찾을 수 없습니다.")

    data = json.loads(KEYWORDS_FILE.read_text(encoding="utf-8"))

    if not isinstance(data, list):
        raise ValueError("keywords.json은 배열 형식이어야 합니다.")

    return data


def load_published():
    if not PUBLISHED_FILE.exists():
        PUBLISHED_FILE.write_text("[]", encoding="utf-8")
        return []

    try:
        data = json.loads(PUBLISHED_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except json.JSONDecodeError:
        return []


def select_keyword():
    keywords = load_keywords()
    published = load_published()

    for item in keywords:
        if not isinstance(item, dict):
            continue

        slug = item.get("slug")
        keyword = item.get("keyword")

        if not slug or not keyword:
            continue

        if slug not in published:
            return item

    return None


# ==========================================
# 게시글 작성
# ==========================================

def clean_markdown(text):
    text = text.strip()
    text = re.sub(r"^```(?:markdown)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    return text.strip()

def print_token_usage(label, response):
    usage = getattr(response, "usage", None)
    if not usage:
        print(f"[사용량] {label}: 토큰 정보를 받지 못했습니다.")
        return

    input_tokens = getattr(usage, "input_tokens", 0) or 0
    output_tokens = getattr(usage, "output_tokens", 0) or 0
    total_tokens = getattr(usage, "total_tokens", 0) or 0

    print(f"[사용량] {label}")
    print(f"  입력 토큰: {input_tokens:,}")
    print(f"  출력 토큰: {output_tokens:,}")
    print(f"  합계 토큰: {total_tokens:,}")

    input_details = getattr(usage, "input_tokens_details", None)
    cached_tokens = getattr(input_details, "cached_tokens", 0) if input_details else 0
    if cached_tokens:
        print(f"  캐시 입력 토큰: {cached_tokens:,}")


def generate_article(client, keyword, category):
    if not PROMPT_FILE.exists():
        raise FileNotFoundError(
            "prompts/seo_geo_master.txt 파일을 찾을 수 없습니다."
        )

    master_prompt = PROMPT_FILE.read_text(encoding="utf-8")

    request = f"""
{master_prompt}

【今回の記事の指定】

対象キーワード: {keyword}
記事カテゴリー: {category}
情報確認日: {TODAY}

【最終出力ルール】

- 上記マスタープロンプトのSEO・GEO・E-E-A-T方針を守ること。
- 日本語で記事を作成すること。
- 記事本文の最初に、推奨タイトルをH1で1つだけ記載すること。
- H1の形式は「# 記事タイトル」とすること。
- タイトル候補や執筆者向けの説明は本文に含めないこと。
- Markdown形式で出力すること。
- Web検索で最新情報を確認し、公式情報を優先すること。
- 確認できない料金・配信予定・統計・URLを作らないこと。
- 実在しない体験談や独自調査結果を捏造しないこと。
- 記事本文だけを出力すること。
- JSON形式にはしないこと。
- コードブロックで囲まないこと。
"""

    response = client.responses.create(
        model=MODEL,
        tools=[{"type": "web_search", "search_context_size": "low"}],
        max_tool_calls=5,
        input=request,
    )

    print_token_usage("게시글 생성・공식 자료 조사", response)
    article = clean_markdown(response.output_text)

    if len(article) < 500:
        raise RuntimeError("生成された記事が短すぎます。")

    return article


def revalidate_article(client, article, keyword, category):
    """발행 직전 변동 정보와 공식 출처 링크를 다시 확인한다."""
    request = f"""
あなたは公開直前のファクトチェッカーです。
以下の記事を情報確認日 {datetime.now(JST).date()} 時点で、必ずWeb検索して再検証してください。

対象キーワード: {keyword}
カテゴリー: {category}

特に試合日程・開始時刻・延期中止、放送局・配信サービス・放映権・視聴地域、料金・無料体験・契約条件、サービス提供状況・公式URLを再確認してください。

必須ルール:
1. 公式サイト・公式発表・公式料金ページを最優先し、重要情報を可能な限り異なる公式情報源2〜3件で照合する。
2. 記事末尾に「## 参考・公式情報」を設け、実際に確認できた公式ページへのMarkdownリンクを2〜3件掲載する。運営主体と確認した内容も短く記す。
3. 実在を確認できないURL・出典・料金・日程・権利情報を絶対に作らない。公式出典が2件未満なら、確認できたものだけ掲載し、不足を明記する。
4. 既存リンクのリンク先・内容を確認し、誤リンクや古い情報を修正する。
5. 変更・終了・未確認の情報は削除するか、未確認・公式発表待ちと明記し、推測で補わない。
6. 日付と時刻は日本時間（JST）を基本とし、対象シーズン・大会・地域を明記する。
7. 独自比較・分析は維持する。ただし根拠のない調査・体験談・数値・評価は削除または限定する。
8. 「情報確認日：YYYY年MM月DD日」を記事末尾に記載する。
9. H1・Markdown構造・自然な日本語を維持し、記事本文だけを返す。検証レポートやコードブロックは出力しない。

【検証対象記事】
{article}
"""
    response = client.responses.create(
        model=MODEL,
        tools=[{"type": "web_search", "search_context_size": "low"}],
        max_tool_calls=3,
        input=request,
    )
    print_token_usage("발행 직전 최신 정보 재검증", response)
    revised_article = clean_markdown(response.output_text)

    if len(revised_article) < 500:
        raise RuntimeError("발행 직전 검증 결과가 올바른 기사 형식이 아닙니다. 게시를 중단합니다.")
    if not re.search(r"(?m)^##\\s+参考・公式情報", revised_article):
        raise RuntimeError("공식 출처 섹션이 없어 게시를 중단합니다.")
    if not re.search(r"https?://", revised_article):
        raise RuntimeError("검증된 출처 링크가 없어 게시를 중단합니다.")

    print("[검증] 발행 직전 최신 정보 재확인 완료")
    return revised_article


# ==========================================
# 記事タイトル・説明文の取得
# ==========================================

def extract_title(client, article):
    match = re.search(r"(?m)^#\s+(.+?)\s*$", article)

    if match:
        return match.group(1).strip()

    response = client.responses.create(
        model=MODEL,
        input=(
            "次の記事に最も適した自然な日本語SEOタイトルを"
            "1つだけ作成してください。説明や記号は不要です。\n\n"
            + article[:4000]
        ),
    )

    print_token_usage("제목 생성", response)
    title = response.output_text.strip()
    title = title.strip('"「」『』')

    return title or "スポーツ最新情報と視聴ガイド"


def make_description(article):
    text = re.sub(r"(?m)^#+\s*", "", article)
    text = re.sub(r"!\[.*?\]\(.*?\)", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[*_`>#|]", "", text)
    text = re.sub(r"\s+", " ", text).strip()

    return text[:150]


# ==========================================
# 日本語タイトルの画像合成
# ==========================================

def find_japanese_font():
    font_paths = [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ]

    for path in font_paths:
        if Path(path).exists():
            return path

    raise FileNotFoundError(
        "日本語フォントがありません。GitHub Actionsの"
        "fonts-noto-cjkインストール設定を確認してください。"
    )


def wrap_japanese_text(draw, text, font, max_width):
    lines = []
    current = ""

    for char in text:
        candidate = current + char

        if current and draw.textlength(candidate, font=font) > max_width:
            lines.append(current)
            current = char
        else:
            current = candidate

    if current:
        lines.append(current)

    return lines


def add_title_to_image(image_path, title, category):
    image = Image.open(image_path).convert("RGB")

    # 16:9 비율로 정확하게 맞춤
    image = image.resize(
        (IMAGE_WIDTH, IMAGE_HEIGHT),
        Image.Resampling.LANCZOS
    )

    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    overlay_draw = ImageDraw.Draw(overlay)

    # 하단으로 갈수록 어두워지는 그라데이션
    for y in range(300, IMAGE_HEIGHT):
        alpha = int(190 * (y - 300) / (IMAGE_HEIGHT - 300))
        overlay_draw.line(
            (0, y, IMAGE_WIDTH, y),
            fill=(0, 0, 0, alpha)
        )

    image = Image.alpha_composite(
        image.convert("RGBA"),
        overlay
    )

    draw = ImageDraw.Draw(image)
    font_path = find_japanese_font()

    # 카테고리 표시
    category_font = ImageFont.truetype(font_path, 27)

    draw.rounded_rectangle(
        (65, 385, 65 + 12, 425),
        radius=5,
        fill=(255, 195, 45, 255)
    )

    draw.text(
        (92, 385),
        category,
        font=category_font,
        fill=(255, 220, 120, 255)
    )

    # 제목 길이에 맞춰 글자 크기 조절
    selected_font = None
    selected_lines = []

    for size in range(62, 29, -2):
        font = ImageFont.truetype(font_path, size)
        lines = wrap_japanese_text(
            draw,
            title,
            font,
            1060
        )

        if len(lines) <= 3:
            selected_font = font
            selected_lines = lines
            break

    if selected_font is None:
        selected_font = ImageFont.truetype(font_path, 30)
        selected_lines = wrap_japanese_text(
            draw,
            title,
            selected_font,
            1060
        )

    # 제목을 이미지에 정확하게 합성
    draw.multiline_text(
        (65, 450),
        "\n".join(selected_lines),
        font=selected_font,
        fill=(255, 255, 255, 255),
        spacing=12,
        stroke_width=2,
        stroke_fill=(0, 0, 0, 180)
    )

    image.convert("RGB").save(
        image_path,
        format="JPEG",
        quality=92,
        optimize=True
    )


# ==========================================
# AI 대표 이미지 생성
# ==========================================

def generate_featured_image(
    client,
    title,
    keyword,
    category,
    image_path
):
    image_prompt = f"""
Create a premium editorial-style sports blog cover image.

Article title: {title}
Main keyword: {keyword}
Category: {category}

Visual direction:
- Professional Japanese sports information magazine design.
- Visually relevant to the article title and keyword.
- Dramatic but realistic sports photography.
- High-quality lighting and composition.
- Strong visual focal point.
- Suitable for a professional Japanese sports blog.
- Clean composition with enough darker space near the bottom
  for a title overlay.
- Make the scene visually specific to the sports topic.
- No real team logos, no trademarks, no watermarks.
- Do not draw any text, letters, numbers or typography.
- The Japanese title will be added separately.

Landscape 16:9 composition.
High quality, professional editorial photography.
"""

    result = client.images.generate(
        model=IMAGE_MODEL,
        prompt=image_prompt,
        size="1536x864",
        quality="medium",
        output_format="jpeg",
    )

    if not result.data or not result.data[0].b64_json:
        raise RuntimeError("이미지 생성 결과를 받지 못했습니다.")

    image_bytes = base64.b64decode(
        result.data[0].b64_json
    )

    image_path.parent.mkdir(parents=True, exist_ok=True)
    image_path.write_bytes(image_bytes)

    # 이미지 위에 일본어 제목을 정확하게 삽입
    add_title_to_image(
        image_path,
        title,
        category
    )

    print(f"대표 이미지 생성 완료: {image_path}")


# ==========================================
# 게시글 및 발행 기록 저장
# ==========================================

def save_post(
    title,
    description,
    article,
    category,
    slug,
    image_filename
):
    POST_DIR.mkdir(parents=True, exist_ok=True)

    post_filename = POST_DIR / (
        f"{TODAY}-sports-guide-{slug}.md"
    )

    image_url = f"/assets/img/posts/{image_filename}"

    # 기존 H1이 있다면 그대로 사용
    if not re.search(r"(?m)^#\s+", article):
        article = f"# {title}\n\n" + article

    front_matter = f"""---
title: {json.dumps(title, ensure_ascii=False)}
slug: {json.dumps(slug, ensure_ascii=False)}
date: {datetime.now(JST).strftime('%Y-%m-%d %H:%M:%S %z')}
categories: [{json.dumps(category, ensure_ascii=False)}]
tags: [スポーツ中継, ライブ配信, 視聴方法]
description: {json.dumps(description, ensure_ascii=False)}
lang: ja
published: true
pin: false
toc: true
comments: false
image:
  path: {image_url}
  alt: {json.dumps(title, ensure_ascii=False)}
---

"""

    image_markdown = f"![{title}]({image_url})"

    post_filename.write_text(
        front_matter + image_markdown + article + "\n",
        encoding="utf-8"
    )

    print(f"게시글 저장 완료: {post_filename}")

    return post_filename


def mark_as_published(slug):
    published = load_published()

    if slug not in published:
        published.append(slug)

    PUBLISHED_FILE.write_text(
        json.dumps(
            published,
            ensure_ascii=False,
            indent=2
        ),
        encoding="utf-8"
    )

    print(f"발행 기록 저장 완료: {slug}")


# ==========================================
# 메인 실행
# ==========================================

def main():
    api_key = os.environ.get("OPENAI_API_KEY")

    if not api_key:
        raise RuntimeError("OPENAI_API_KEY가 설정되지 않았습니다.")

    POST_DIR.mkdir(parents=True, exist_ok=True)
    IMAGE_DIR.mkdir(parents=True, exist_ok=True)


    # 미발행 키워드 선택
    item = select_keyword()

    if not item:
        print("발행할 미사용 키워드가 없습니다.")
        return

    keyword = item["keyword"]
    slug = item["slug"]
    category = item.get("category", "スポーツ")

    print(f"이번 키워드: {keyword}")
    print(f"카테고리: {category}")

    client = OpenAI(api_key=api_key)

    # 1. 게시글 작성
    article = generate_article(
        client,
        keyword,
        category
    )

    # 2. 발행 직전 변동 정보 및 공식 출처 재검증
    article = revalidate_article(
        client,
        article,
        keyword,
        category
    )

    # 3. 제목 및 설명 추출
    title = extract_title(client, article)
    description = make_description(article)

    print(f"게시글 제목: {title}")

    # 4. 대표 이미지 생성
    image_filename = (
        f"{TODAY}-sports-guide-{slug}.jpg"
    )

    image_path = IMAGE_DIR / image_filename

    generate_featured_image(
        client,
        title,
        keyword,
        category,
        image_path
    )

    # 5. 게시글 저장
    save_post(
        title,
        description,
        article,
        category,
        slug,
        image_filename
    )

    # 6. 발행 완료 기록
    mark_as_published(slug)

    print("자동 게시글 및 대표 이미지 생성 완료!")


if __name__ == "__main__":
    main()
