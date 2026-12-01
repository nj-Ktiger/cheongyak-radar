#!/usr/bin/env python3
"""
수집된 청약·임대·실거래가 백데이터(data/listings.json)를 바탕으로
상위 부동산/재테크 블로그 스타일(두괄식 결론 우선 + 친근한 구어체 + 팩트 백데이터)의
일일 브리핑 포스트를 자동 생성합니다.

환경변수:
  GEMINI_API_KEY: Google AI Studio 무료 API 키 (미설정 시 데이터 기반 템플릿으로 생성)
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

KST = timezone(timedelta(hours=9))
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT_DIR / "data" / "listings.json"
POSTS_DIR = ROOT_DIR / "posts"
LATEST_POST_FILE = ROOT_DIR / "data" / "latest_post.json"

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent"


def format_manwon(manwon: int | None) -> str:
    if not manwon:
        return "-"
    eok = manwon // 10000
    rem = manwon % 10000
    if eok > 0 and rem > 0:
        return f"{eok}억 {rem:,}만 원"
    if eok > 0:
        return f"{eok}억 원"
    return f"{rem:,}만 원"


def select_featured(listings: list[dict[str, Any]], today_str: str, limit: int = 4) -> list[dict[str, Any]]:
    active = [x for x in listings if not x.get("endDate") or x["endDate"] >= today_str]
    if not active:
        active = listings[:]
    # 무순위/임의공급 우선, 그다음 마감 임박순
    active.sort(
        key=lambda x: (
            0 if x.get("category") == "무순위" else (1 if x.get("category") == "기타" else 2),
            x.get("endDate") or "9999-99-99",
        )
    )
    return active[:limit]


def build_prompt(featured: list[dict[str, Any]], today_str: str) -> str:
    backdata = json.dumps(featured, ensure_ascii=False, indent=2)
    return f"""당신은 네이버 블로그에서 검색 상위 노출을 꾸준히 유지하는 실전 부동산·청약 전문 블로거입니다.
오늘 날짜는 {today_str}입니다. 아래 [오늘의 공고 백데이터]만을 근거로, 독자가 네이버 블로그에서 읽기 편하고 신뢰할 수 있는 정보성 포스팅을 작성해 주세요.

[작성 원칙 — 매우 중요]
1. **말투 & 가독성**:
   - 딱딱한 보고서체("~입니다", "~함") 금지. 친근하고 차분하며 신뢰감 있는 구어체("~해요", "~더라고요", "~체크해 두시면 좋아요")를 사용하세요.
   - 모바일에서 읽기 좋게 2~3문장마다 줄바꿈을 하고, 핵심 숫자와 결론은 **굵게** 강조하세요.
   - "무조건 대박", "인생 역전" 같은 자극적 낚시 표현은 피하고, 팩트와 숫자로 담백하게 설득하세요.
2. **글의 구조 (상위 블로그 표준 두괄식)**:
   - **제목 후보 3개**: 클릭률이 높은 구체적 제목 (지역명·단지명·핵심 숫자·마감일 포함)
   - **핵심 결론 3줄 요약 (맨 앞)**: 바쁜 분들을 위해 "오늘 주목할 공고 / 가격·입지 메리트 / 마감 일정"을 글 시작 직후 바로 정리
   - **오늘의 주요 공고 상세 분석** (각 공고별로 소제목 구분):
     * **기본 스펙 표** (위치, 총 단지 규모 vs 이번 공급 세대수, 분양가/임대조건, 접수기간)
     * **주변 아파트 실거래가 비교 & 가격 메리트**: 제공된 `nearbyTrades` 실거래가 숫자를 직접 인용해 시세 대비 어떤지 설명
     * **단지 규모 & 입지(초등학교/생활권) 체크포인트**: 1,000세대 이상 대단지일수록 관리비·커뮤니티·초등학교 신설/배정 및 환금성이 유리하다는 점을 짚어주되, **백데이터에 없는 구체적인 초등학교 이름이나 미확인 사실은 절대 지어내지 말고** "모집공고문 내 배정 초등학교·통학 거리 확인 필수"처럼 체크포인트로 안내하세요.
   - **신청 전 최종 체크리스트 & 한줄 총평**
3. **금지 사항**:
   - 제공된 백데이터에 없는 분양가, 세대수, 실거래가, 학교명을 임의로 창작하지 마세요. 없는 정보는 "공고문 확인 필요"로 표기하세요.

[오늘의 공고 백데이터]
{backdata}
"""


def call_gemini(api_key: str, prompt: str) -> str:
    payload = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.45, "maxOutputTokens": 4096},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{GEMINI_URL}?key={api_key}",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    candidates = data.get("candidates") or []
    if not candidates:
        raise RuntimeError(f"Gemini 응답이 비어 있습니다: {data}")
    parts = candidates[0].get("content", {}).get("parts", [])
    return "\n".join(p.get("text", "") for p in parts).strip()


def build_fallback_markdown(featured: list[dict[str, Any]], today_str: str) -> str:
    """GEMINI_API_KEY가 없을 때도 상위 블로그 두괄식 구조·말투·백데이터로 깔끔하게 생성."""
    top = featured[0] if featured else {}
    top_title = top.get("title", "오늘의 무순위·임대 청약")
    top_region = top.get("region", "수도권")

    lines = [
        f"# {today_str} 오늘의 무순위 줍줍 & LH 임대 핵심 브리핑",
        "",
        "## 📌 제목 후보 (네이버 업로드용)",
        f"1. [{today_str}] {top_region} 무순위 줍줍 정리! {top_title} 분양가·주변 시세 비교",
        f"2. 놓치면 아까운 오늘 청약·임대 요약 ({top_region} 외 {max(len(featured) - 1, 0)}건, 마감일 체크)",
        f"3. 청약통장 없이 노려볼 만한 무순위·임대 공고 총정리 ({today_str})",
        "",
        "---",
        "",
        "## ⚡ 바쁜 분들을 위한 핵심 결론 3줄 요약",
        "",
        f"- **오늘 가장 눈에 띄는 공고**: **{top_title}** ({top.get('subCategory') or top.get('category')}) — {top.get('endDate') or '일정 확인'} 마감이에요.",
        "- **핵심 포인트**: 무순위(줍줍)는 **주변 실거래가 대비 분양가 메리트**와 **1,000세대 이상 대단지 여부**를 같이 봐야 안전마진을 가늠하기 좋아요.",
        "- **체크사항**: 단지 규모가 클수록 초등학교 배정이나 생활 인프라 형성에 유리하지만, 정확한 배정 학교와 신청 자격은 아래 링크의 **모집공고문 원문**에서 꼭 한 번 더 확인해 보세요.",
        "",
        "---",
        "",
        "## 🏢 오늘 주목할 공고 상세 분석",
        "",
    ]

    for idx, item in enumerate(featured, start=1):
        total_hh = item.get("totalHouseholds")
        scale_note = (
            f"총 **{total_hh:,}세대** 대단지 (학군·인프라·환금성 유리)"
            if total_hh and total_hh >= 1000
            else (f"총 {total_hh:,}세대 규모" if total_hh else "공고문 내 총 세대수 확인 필요")
        )
        units_text = f"{item['units']:,}세대" if item.get("units") else "공고문 확인"
        price_text = item.get("supplyPrice") or "공고문 내 분양가/임대조건 확인"

        lines.extend(
            [
                f"### {idx}. {item.get('title')}",
                "",
                "| 항목 | 내용 |",
                "| :--- | :--- |",
                f"| 출처 / 유형 | {item.get('source')} · {item.get('subCategory') or item.get('category')} |",
                f"| 위치 | {item.get('location') or item.get('region')} |",
                f"| 단지 규모 | {scale_note} |",
                f"| 이번 공급 세대 | **{units_text}** |",
                f"| 분양가 / 조건 | **{price_text}** |",
                f"| 접수 일정 | {item.get('startDate') or '-'} ~ **{item.get('endDate') or '-'}** |",
                "",
            ]
        )

        trades = item.get("nearbyTrades") or []
        if trades:
            lines.append("**📊 주변 아파트 최근 실거래가 백데이터**")
            lines.append("")
            for t in trades:
                lines.append(
                    f"- {t.get('aptName')} ({t.get('dong')}, 전용 {t.get('area')}㎡, {t.get('floor')}층): **{format_manwon(t.get('priceManwon'))}**"
                )
            lines.append("")
            lines.append(
                "👉 위 실거래 흐름과 이번 공급 금액을 나란히 비교해 보면 가격 메리트가 어느 정도인지 감이 잡히실 거예요. 다만 층·향·옵션(발코니 확장비 등)에 따라 체감가는 달라질 수 있으니 유의해 주세요."
            )
            lines.append("")
        else:
            lines.append(
                "👉 임대 공고나 실거래 매칭 전 공고는 보증금·월 임대료 조건과 주변 전월세 시세를 꼭 비교해 보시는 걸 추천해요."
            )
            lines.append("")

        lines.append(
            f"- **입지·학군 체크**: {scale_note} 조건에 해당하며, 실제 자녀 통학을 고려하신다면 공고문에 명시된 **배정 초등학교 및 통학 거리**를 꼭 확인해 보세요."
        )
        lines.append(f"- **원문 공고 바로가기**: {item.get('url')}")
        lines.append("")

    lines.extend(
        [
            "---",
            "",
            "## ✅ 신청 전 최종 체크리스트",
            "1. **거주지·무주택 요건**: 전국 누구나 가능한 사후접수인지, 해당 지역 거주 무주택 세대주 제한이 있는지 확인하세요.",
            "2. **자금 계획**: 무순위는 일반 분양보다 계약금·잔금 일정이 짧은 경우가 많아 현금 흐름을 미리 맞춰두셔야 해요.",
            "3. **마감 시간**: 청약홈 기준 보통 **오후 5시 30분(17:30)** 마감인 경우가 많으니 오전 중에 접수하시는 편이 안전합니다.",
            "",
            "> 오늘 정리해 드린 공고 중 조건에 맞는 곳이 있다면 마감 전에 꼭 일정 체크해 두시길 바랄게요!",
        ]
    )
    return "\n".join(lines)


def markdown_to_naver_plain(md: str) -> str:
    """네이버 스마트에디터에 붙여넣기 깔끔하도록 마크다운 기호만 살짝 정리."""
    text = re.sub(r"^#{1,3}\s*", "", md, flags=re.MULTILINE)
    text = text.replace("**", "")
    text = re.sub(r"^>\s*", "💡 ", text, flags=re.MULTILINE)
    return text.strip()


def main() -> int:
    if not DATA_FILE.exists():
        print("data/listings.json이 없습니다. fetch_data.py를 먼저 실행하세요.", file=sys.stderr)
        return 1

    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    listings = data.get("listings") or []
    now_kst = datetime.now(KST)
    today_str = now_kst.strftime("%Y-%m-%d")

    featured = select_featured(listings, today_str, limit=4)
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()

    gen_mode = "template"
    if gemini_key and featured:
        try:
            prompt = build_prompt(featured, today_str)
            markdown = call_gemini(gemini_key, prompt)
            gen_mode = "gemini"
        except (urllib.error.URLError, TimeoutError, RuntimeError, json.JSONDecodeError) as exc:
            print(f"Warning: Gemini 호출 실패로 템플릿 모드로 대체합니다: {exc}", file=sys.stderr)
            markdown = build_fallback_markdown(featured, today_str)
            gen_mode = "template-fallback"
    else:
        markdown = build_fallback_markdown(featured, today_str)

    POSTS_DIR.mkdir(parents=True, exist_ok=True)
    post_path = POSTS_DIR / f"{today_str}.md"
    post_path.write_text(markdown + "\n", encoding="utf-8")

    latest_payload = {
        "date": today_str,
        "generatedAt": now_kst.isoformat(timespec="seconds"),
        "mode": gen_mode,
        "featuredCount": len(featured),
        "markdown": markdown,
        "naverText": markdown_to_naver_plain(markdown),
    }
    LATEST_POST_FILE.write_text(json.dumps(latest_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Generated daily post ({gen_mode}) -> {post_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
