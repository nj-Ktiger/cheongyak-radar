#!/usr/bin/env python3
"""
수집된 청약·임대·실거래가 백데이터(data/listings.json)를 바탕으로
네이버 블로그 체류시간 및 상위 노출(DIA+)에 최적화된 2가지 버전의 글을 자동 생성합니다 (v2.0):

  1) deepDive:     오늘의 1순위 핵심 단지 '단독 심층 분석글' (단지명 검색 유입 + 체류시간 극대화)
  2) dailyRoundup: 오늘 주목할 공고 '종합 비교 브리핑' (한눈에 보는 요약표 + 문단 변주 적용)

또한 마크다운 표가 네이버 스마트에디터에서 깨지지 않도록 인라인 스타일이 적용된 Rich HTML을 함께 생성합니다.
"""

from __future__ import annotations

import html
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

GEMINI_MODELS = ("gemini-3.8-flash", "gemini-3.7-flash")


def format_manwon(manwon: int | None) -> str:
    if not manwon:
        return "-"
    sign = "-" if manwon < 0 else ""
    val = abs(int(manwon))
    eok = val // 10000
    rem = val % 10000
    if eok > 0 and rem > 0:
        return f"{sign}{eok}억 {rem:,}만 원"
    if eok > 0:
        return f"{sign}{eok}억 원"
    return f"{sign}{rem:,}만 원"


def clean_sample_prefix(title: str) -> str:
    return re.sub(r"^\[샘플\]\s*", "", title or "").strip()


def select_featured(listings: list[dict[str, Any]], today_str: str, limit: int = 4) -> list[dict[str, Any]]:
    active = [x for x in listings if not x.get("endDate") or x["endDate"] >= today_str]
    if not active:
        active = listings[:]
    # 주변 실거래가와 분양가가 모두 있는 무순위 단지를 최우선 대장 단지로 선정
    active.sort(
        key=lambda x: (
            0 if (x.get("category") == "무순위" and x.get("nearbyTrades") and x.get("representativePriceManwon")) else (
                1 if x.get("category") == "무순위" else 2
            ),
            x.get("endDate") or "9999-99-99",
        )
    )
    return active[:limit]


def calc_margin_info(item: dict[str, Any]) -> dict[str, Any]:
    rep_price = item.get("representativePriceManwon")
    trades = item.get("nearbyTrades") or []
    trade_prices = [t["priceManwon"] for t in trades if t.get("priceManwon")]
    avg_trade = round(sum(trade_prices) / len(trade_prices)) if trade_prices else None
    gap = (avg_trade - rep_price) if (avg_trade and rep_price) else None
    dep10 = round(rep_price * 0.1) if rep_price else None
    dep20 = round(rep_price * 0.2) if rep_price else None
    return {
        "repPrice": rep_price,
        "avgTrade": avg_trade,
        "gap": gap,
        "deposit10": dep10,
        "deposit20": dep20,
    }


def build_deep_dive_markdown(item: dict[str, Any], today_str: str) -> str:
    """단일 대장 단지 심층 분석글 — 검색 상위노출 & 체류시간(3분+) 최적화 7단계 구성."""
    raw_title = item.get("title") or "무순위 청약"
    clean_name = clean_sample_prefix(raw_title)
    region = item.get("region") or "수도권"
    sub_cat = item.get("subCategory") or item.get("category") or "무순위"
    m = calc_margin_info(item)

    gap_headline = f"시세차익 약 {format_manwon(m['gap'])}?" if (m["gap"] and m["gap"] > 0) else "분양가·주변 시세 전격 비교"
    total_hh = item.get("totalHouseholds")
    units = item.get("units")

    if total_hh and total_hh >= 3000:
        scale_desc = f"총 **{total_hh:,}세대** 미니신도시급 초대형 단지로, 단지 내 커뮤니티·상권·학군 형성 면에서 지역 내 대장급 환금성을 기대할 수 있는 규모예요."
    elif total_hh and total_hh >= 1000:
        scale_desc = f"총 **{total_hh:,}세대** 대단지 프리미엄을 갖춘 곳이에요. 보통 1,000세대가 넘어가면 공용 관리비 절감은 물론 국공립 어린이집이나 초등학교 배정 여건, 추후 매매 시 환금성까지 훨씬 유리해지죠."
    elif total_hh:
        scale_desc = f"총 **{total_hh:,}세대** 규모의 단지로, 주변 기축 인프라와 생활권을 함께 공유하는 입지인지 꼼꼼히 따져보시는 게 좋아요."
    else:
        scale_desc = "모집공고문 원문에서 전체 단지 세대수와 동 배치도를 함께 확인해 보시는 걸 권장해요."

    lines = [
        f"# {raw_title} 심층 분석 ({today_str})",
        "",
        "## 📌 추천 블로그 제목 후보 3선",
        f"1. {clean_name} 분양가·안전마진 총정리 ({gap_headline}, 마감일·자격 체크)",
        f"2. [{region} 줍줍] {clean_name} 신청 전 필독! 필요 현금·주변 실거래가 완벽 비교",
        f"3. 청약통장 없이 가능할까? {clean_name} 일정·계약금·입지 장단점 분석",
        "",
        "---",
        "",
        "## ⚡ 바쁜 분들을 위한 핵심 결론 3줄 요약",
        "",
    ]

    if m["gap"] and m["gap"] > 0:
        lines.append(
            f"- **예상 안전마진**: 인근 단지 최근 실거래 평균({format_manwon(m['avgTrade'])})과 대표 분양가({format_manwon(m['repPrice'])})를 단순 비교하면 **약 {format_manwon(m['gap'])} 수준의 격차**가 보여요."
        )
    else:
        lines.append(
            f"- **가격 경쟁력**: 공급 조건은 **{item.get('supplyPrice') or '공고문 확인'}** 수준으로, 인근 최근 전월세·매매 호가와 나란히 비교해 판단하셔야 해요."
        )

    if m["deposit10"]:
        lines.append(
            f"- **최소 준비 자금**: 당첨 시 계약금(통상 10~20%)이 바로 필요하므로 최소 **{format_manwon(m['deposit10'])} ~ {format_manwon(m['deposit20'])}** 가량의 단기 가용 현금을 먼저 점검해 두셔야 안전해요."
        )
    else:
        lines.append(
            "- **자금 체크**: 당첨 후 계약 체결일까지 일정이 짧기 때문에 보증금·계약금 일정을 먼저 확인해 두시는 게 좋아요."
        )

    lines.append(
        f"- **핵심 일정**: 청약 접수는 **{item.get('startDate') or '-'} ~ {item.get('endDate') or '-'}** 진행되며, 당첨자 발표일은 **{item.get('winnerDate') or '공고문 확인'}**이에요."
    )

    contract_str = (
        f"{item.get('contractStart')} ~ {item.get('contractEnd')}"
        if item.get("contractStart")
        else "공고문 확인"
    )

    lines.extend(
        [
            "",
            "---",
            "",
            "## 1. 단지 개요 및 청약 일정 타임라인",
            "",
            f"요즘 {region} 쪽에서 눈여겨볼 만한 **{sub_cat}** 공고가 올라와 핵심 백데이터를 싹 정리해 봤어요. 무순위나 잔여세대 공고는 일반 분양과 달리 접수 기간이 하루이틀로 짧게 지나가는 경우가 많아서 일정을 먼저 캘린더에 체크해 두시는 게 중요하더라고요.",
            "",
            "| 구분 | 상세 내용 |",
            "| :--- | :--- |",
            f"| 단지명 | **{raw_title}** |",
            f"| 공급 위치 | {item.get('location') or region} |",
            f"| 시공사 / 사업주체 | {item.get('builder') or '모집공고문 참조'} |",
            f"| 총 단지 규모 | {f'{total_hh:,}세대' if total_hh else '공고문 참조'} |",
            f"| 금회 공급 물량 | **{f'{units:,}세대' if units else '공고문 참조'}** |",
            f"| 모집공고일 | {item.get('announceDate') or '-'} |",
            f"| 청약 접수일 | **{item.get('startDate') or '-'} ~ {item.get('endDate') or '-'}** |",
            f"| 당첨자 발표일 | **{item.get('winnerDate') or '공고문 확인'}** |",
            f"| 계약 체결 기간 | {contract_str} |",
            f"| 입주 예정 시기 | **{item.get('moveInYm') or '공고문 확인'}** |",
            "",
        ]
    )

    # 2. 타입별 분양가 & 계약금 시뮬레이션
    models = item.get("models") or []
    lines.append("## 2. 타입별 분양가 및 필요 현금(계약금) 시뮬레이션")
    lines.append("")
    if models:
        lines.append(
            "막상 당첨되고 나서 자금 일정이 꼬여 계약을 포기하면 아깝잖아요. 아래 표에 타입별 최고 분양가 기준 **계약금 10% 및 20% 가정 시 당장 필요한 현금**을 미리 계산해 두었으니 본인 자금 여력과 비교해 보세요."
        )
        lines.append("")
        lines.append("| 주택형(타입) | 공급 세대수 | 분양가(최고가 기준) | 계약금 10% 가정 | 계약금 20% 가정 |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for mod in models:
            pmw = mod.get("priceManwon")
            d10 = format_manwon(round(pmw * 0.1)) if pmw else "-"
            d20 = format_manwon(round(pmw * 0.2)) if pmw else "-"
            lines.append(
                f"| {mod.get('type')} | {mod.get('units') or '-'}세대 | **{format_manwon(pmw)}** | {d10} | {d20} |"
            )
        lines.append("")
        lines.append(
            "> 💡 **자금 계획 팁**: 이미 준공이 완료되었거나 입주가 임박한 단지는 계약금 납부 후 **잔금(80~90%) 납부 기한이 1~2개월 내외**로 매우 짧을 수 있어요. 전세 세입자를 맞출 수 있는지(실거주 의무 유무), 주택담보대출(DSR·LTV) 한도가 얼마나 나오는지도 함께 따져보셔야 해요."
        )
        lines.append("")
    else:
        lines.append(
            f"이번 공고의 공급 금액 조건은 **{item.get('supplyPrice') or '모집공고문 내 별도 표기'}** 기준이에요. 동·호수 및 발코니 확장·유상옵션 선택 여부에 따라 실제 납부 금액이 달라지니 원문 공고표를 꼭 대조해 보세요."
        )
        lines.append("")

    # 3. 주변 아파트 실거래가 비교
    trades = item.get("nearbyTrades") or []
    lines.append("## 3. 주변 아파트 실거래가 비교 & 안전마진 분석")
    lines.append("")
    if trades:
        lines.append(
            "청약 넣기 전에 제일 궁금한 게 결국 **'그래서 주변 시세보다 얼마나 싼데?'** 하는 부분이죠. 국토교통부 실거래가 공개시스템 기준 인근 주요 단지의 최근 거래 내역을 가져와 봤어요."
        )
        lines.append("")
        lines.append("| 인근 비교 단지명 | 법정동 | 전용면적 | 거래 층 | 최근 실거래가 |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for t in trades:
            lines.append(
                f"| {t.get('aptName')} | {t.get('dong')} | {t.get('area')}㎡ | {t.get('floor')}층 | **{format_manwon(t.get('priceManwon'))}** |"
            )
        lines.append("")
        if m["gap"] and m["gap"] > 0:
            lines.append(
                f"표본 실거래 평균가(**{format_manwon(m['avgTrade'])}**)와 이번 대표 분양가(**{format_manwon(m['repPrice'])}**)를 비교하면 단순 수치상 **약 {format_manwon(m['gap'])} 안팎의 시세 차이**가 계산돼요. 물론 발코니 확장비·옵션비·취득세와 비교 단지의 연식·역세권 거리 차이를 감안해 보수적으로 **3,000만~5,000만 원 정도 비용을 차감하고 보더라도** 충분히 눈길을 끄는 가격대라고 볼 수 있어요."
            )
        else:
            lines.append(
                "인근 실거래 가격대와 큰 차이가 없거나 단지별 연식·입지 편차가 있는 구간이므로, 단기 시세차익 목적보다는 실거주 만족도와 신축 메리트 관점에서 신중하게 접근하시는 편이 좋아요."
            )
        lines.append("")
    else:
        lines.append(
            "현재 동일 법정동 내 최근 직전월 아파트 매매 표본이 적거나 임대형 공고에 해당해요. 이 경우 네이버 부동산 호가와 인근 전세 실거래가를 함께 비교해 전세가율과 실거주 가성비를 점검해 보시는 걸 추천해요."
        )
        lines.append("")

    # 4. 대단지·입지·학군 체크포인트
    lines.extend(
        [
            "## 4. 단지 규모(대단지 프리미엄) & 초등학교·입지 체크포인트",
            "",
            f"- **단지 규모 및 브랜드**: {scale_desc}",
            "- **초등학교 배정 및 통학 여건**: 실거주와 추후 매도 가격을 결정짓는 핵심 요소가 바로 **'초품아(초등학교를 품은 아파트)' 여부와 안전한 도보 통학권**인데요. 대단지일수록 인근 초등학교 신설이나 근거리 배정 확률이 높지만, 입주 시점 학령인구에 따라 배정 학교가 조정되는 사례도 종종 있어요. 따라서 청약 전 **입주자모집공고문 내 '교육환경 안내' 항목의 실제 배정 예정 초등학교명과 큰길 횡단 여부**를 지도에서 꼭 찍어보시길 권해드려요.",
            f"- **원문 모집공고 바로가기**: {item.get('url')}",
            "",
            "---",
            "",
            "## 5. 신청 전 자주 묻는 질문 (Q&A)",
            "",
            "**Q1. 무순위(사후접수/임의공급)는 청약통장이 꼭 있어야 하나요?**",
            "A. 일반적으로 무순위 사후접수나 임의공급은 **청약통장 가입 여부나 예치금과 무관하게** 신청 가능한 경우가 대부분이에요. 다만 **'계약취소주택 재공급'**은 해당 지역 거주 무주택 세대주 등 까다로운 요건이 붙으니 공고 유형을 꼭 구분하셔야 해요.",
            "",
            "**Q2. 이번에 나오는 잔여 세대는 저층이나 비선호 동호수 아닌가요?**",
            "A. 부적격 당첨 취소분이나 계약 포기분으로 나오는 물량이다 보니 **로열층이 섞여 나오는 경우도 꽤 있어요.** 모집공고문 첨부파일에 정확한 **공급 동·호수**가 공개되는 경우가 많으니 접수 전에 확인해 보세요.",
            "",
            "**Q3. 당첨됐다가 계약을 안 하면 불이익이 있나요?**",
            "A. 비규제 무순위/임의공급은 청약통장을 쓰지 않지만, **재당첨 제한(투기과열지구 등 규제 여부 및 공급 유형에 따라 상이)**이 걸리는 공고도 있어요. '일단 넣고 보자' 하기 전에 공고문 첫 페이지의 재당첨 제한 문구만은 꼭 체크하세요!",
            "",
            "---",
            "",
        ]
    )
    tag_name = re.sub(r"[^가-힣a-zA-Z0-9]", "", clean_name)[:18]
    lines.extend(
        [
            "## 🏷️ 추천 블로그 태그 (복사용)",
            f"#{tag_name} #{region}무순위청약 #줍줍청약 #청약홈무순위 #아파트분양가 #실거래가비교 #안전마진 #내집마련 #청약일정 #부동산브리핑",
        ]
    )
    return "\n".join(lines)


def build_roundup_markdown(featured: list[dict[str, Any]], today_str: str) -> str:
    """오늘의 전체 공고 종합 비교 브리핑 — 한눈에 보는 비교표 + 단지별 비반복 코멘트."""
    lines = [
        f"# {today_str} 놓치면 아쉬운 무순위 줍줍 & LH 임대 핵심 비교 브리핑",
        "",
        "## 📌 추천 제목 후보",
        f"1. [{today_str}] 오늘 접수·마감 임박 무순위 줍줍 & LH 임대 한눈에 비교 ({len(featured)}곳 핵심 요약)",
        f"2. 청약통장 없이 노려볼 곳은? 오늘의 무순위 분양가·주변 시세 요약표 ({today_str})",
        "",
        "## ⚡ 한눈에 보는 오늘의 공고 비교표",
        "",
        "여러 공고를 일일이 클릭해 보기 번거로우신 분들을 위해, 오늘 기준 가장 주목할 공고들의 **규모·가격·마감일**을 한 표로 먼저 묶어봤어요.",
        "",
        "| 단지/공고명 | 지역·유형 | 단지규모 (금회공급) | 분양가 / 조건 | 마감일 |",
        "| :--- | :--- | :--- | :--- | :--- |",
    ]

    for item in featured:
        thh = f"{item['totalHouseholds']:,}세대" if item.get("totalHouseholds") else "-"
        un = f"{item['units']:,}세대" if item.get("units") else "공고확인"
        lines.append(
            f"| **{item.get('title')}** | {item.get('region')} · {item.get('subCategory') or item.get('category')} | {thh} ({un}) | {item.get('supplyPrice') or '공고확인'} | **{item.get('endDate') or '-'}** |"
        )

    lines.extend(["", "---", "", "## 🔍 공고별 핵심 체크포인트", ""])

    comment_templates = [
        "시세 대비 분양가 격차가 뚜렷한 편이라 자금 여력이 되신다면 가장 먼저 일정을 챙겨볼 만한 현장입니다.",
        "초기 자금 부담과 거주지 제한 요건이 핵심 변수예요. 신청 자격에 해당하시는지부터 먼저 점검해 보세요.",
        "대단지 인프라 이점이 있는 곳으로, 실거주 관점에서 배정 초등학교와 교통 동선을 함께 따져보시길 권해요.",
        "주거비 부담을 낮추고 싶은 청년·신혼부부·무주택자분들이 징검다리 주거지로 활용하기 좋은 공고예요.",
    ]

    for idx, item in enumerate(featured):
        m = calc_margin_info(item)
        tail_comment = comment_templates[idx % len(comment_templates)]
        lines.append(f"### {idx + 1}. {item.get('title')}")
        lines.append(f"- **위치 및 일정**: {item.get('location') or item.get('region')} / 접수 마감 **{item.get('endDate') or '확인필요'}**")
        if m["gap"] and m["gap"] > 0:
            lines.append(
                f"- **가격 & 주변 시세**: 대표 분양가 **{format_manwon(m['repPrice'])}** vs 인근 최근 실거래 평균 **{format_manwon(m['avgTrade'])}** (단순 시세 차이 약 **{format_manwon(m['gap'])}**)"
            )
        else:
            lines.append(f"- **공급 조건**: {item.get('supplyPrice') or item.get('summary') or '원문 공고 참조'}")
        lines.append(f"- **한줄 코멘트**: {tail_comment}")
        lines.append(f"- **원문 보기**: {item.get('url')}")
        lines.append("")

    lines.extend(
        [
            "---",
            "💡 **마무리 팁**: 청약홈 무순위 접수는 보통 마감일 **오후 5시 30분**에 칼같이 닫히니, 관심 있는 단지는 점심시간 전에 미리 접수해 두시는 걸 추천해요!",
        ]
    )
    return "\n".join(lines)


def inline_md_to_html(text: str) -> str:
    escaped = html.escape(text)
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(
        r"(https?://[^\s<]+)",
        r'<a href="\1" target="_blank" rel="noopener noreferrer" style="color:#2563eb;text-decoration:underline;">\1</a>',
        escaped,
    )
    return escaped


def format_table_as_blocks(headers: list[str], rows: list[list[str]]) -> list[str]:
    """네이버 스마트에디터가 <table> 붙여넣기를 차단할 때 내용이 누락되지 않도록 깔끔한 리스트 블록으로 변환."""
    blocks: list[str] = []
    if len(headers) == 2:
        for r in rows:
            k = r[0] if len(r) > 0 else ""
            v = r[1] if len(r) > 1 else ""
            blocks.append(f"• **{k}** : {v}")
    else:
        for r in rows:
            pairs = [f"{headers[idx]} {r[idx]}" for idx in range(min(len(headers), len(r))) if idx > 0]
            lead = r[0] if r else "-"
            blocks.append(f"• **{lead}** — " + " / ".join(pairs))
    return blocks


def markdown_to_naver_html(md: str, for_copy: bool = False) -> str:
    """네이버 스마트에디터(SE ONE) 호환 HTML 생성. for_copy=True면 <table> 대신 깨지지 않는 리스트 카드로 변환."""
    lines = md.splitlines()
    out: list[str] = [
        '<div style="font-family:\'Pretendard\',\'Malgun Gothic\',sans-serif;font-size:16px;line-height:1.8;color:#222;">'
    ]
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i].rstrip()

        if not line.strip():
            i += 1
            continue

        # 수평선
        if re.match(r"^---+$", line.strip()):
            out.append('<hr style="border:0;border-top:1px solid #e5e7eb;margin:28px 0;" />')
            i += 1
            continue

        # 마크다운 표 파싱
        if line.strip().startswith("|"):
            if i + 1 < n and set(lines[i + 1].strip().replace("|", "").replace(":", "").replace("-", "").strip()) == set():
                headers = [c.strip() for c in line.strip().strip("|").split("|")]
                i += 2
                rows: list[list[str]] = []
                while i < n and lines[i].strip().startswith("|"):
                    rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                    i += 1
                if for_copy:
                    out.append('<div style="margin:14px 0;padding:12px 14px;background:#f8fafc;border-left:3px solid #2563eb;">')
                    for blk in format_table_as_blocks(headers, rows):
                        out.append(f'<p style="margin:0 0 6px;">{inline_md_to_html(blk)}</p>')
                    out.append("</div>")
                else:
                    out.append(
                        '<table style="width:100%;border-collapse:collapse;margin:18px 0;font-size:14.5px;border:1px solid #d1d5db;">'
                    )
                    out.append("<thead><tr>")
                    for h in headers:
                        out.append(
                            f'<th style="background:#f3f4f6;border:1px solid #d1d5db;padding:10px 12px;text-align:left;font-weight:700;color:#111827;">{inline_md_to_html(h)}</th>'
                        )
                    out.append("</tr></thead><tbody>")
                    for r_idx, r in enumerate(rows):
                        bg = "#ffffff" if r_idx % 2 == 0 else "#f9fafb"
                        out.append("<tr>")
                        for c in r:
                            out.append(
                                f'<td style="background:{bg};border:1px solid #e5e7eb;padding:10px 12px;color:#1f2937;">{inline_md_to_html(c)}</td>'
                            )
                        out.append("</tr>")
                    out.append("</tbody></table>")
                continue

        # 제목
        if line.startswith("# "):
            out.append(
                f'<h1 style="font-size:24px;font-weight:800;margin:28px 0 14px;color:#111827;">{inline_md_to_html(line[2:])}</h1>'
            )
        elif line.startswith("## "):
            out.append(
                f'<h2 style="font-size:19px;font-weight:800;margin:28px 0 12px;padding-left:10px;border-left:4px solid #2563eb;color:#111827;">{inline_md_to_html(line[3:])}</h2>'
            )
        elif line.startswith("### "):
            out.append(
                f'<h3 style="font-size:17px;font-weight:700;margin:22px 0 8px;color:#1d4ed8;">{inline_md_to_html(line[4:])}</h3>'
            )
        elif line.startswith("> "):
            out.append(
                f'<blockquote style="margin:16px 0;padding:14px 16px;background:#eff6ff;border-left:4px solid #2563eb;border-radius:6px;color:#1e3a8a;">{inline_md_to_html(line[2:])}</blockquote>'
            )
        elif line.startswith("- "):
            items: list[str] = []
            while i < n and lines[i].rstrip().startswith("- "):
                items.append(lines[i].rstrip()[2:])
                i += 1
            out.append('<ul style="margin:10px 0 16px;padding-left:20px;">')
            for it in items:
                out.append(f'<li style="margin-bottom:6px;">{inline_md_to_html(it)}</li>')
            out.append("</ul>")
            continue
        else:
            out.append(f'<p style="margin:0 0 14px;">{inline_md_to_html(line)}</p>')

        i += 1

    out.append("</div>")
    return "\n".join(out)


def markdown_to_plain(md: str) -> str:
    """표 기호(|)를 제거하고 네이버 에디터 붙여넣기용 깔끔한 불릿 리스트로 변환."""
    lines = md.splitlines()
    out: list[str] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i].rstrip()
        if line.strip().startswith("|") and i + 1 < n and set(lines[i + 1].strip().replace("|", "").replace(":", "").replace("-", "").strip()) == set():
            headers = [c.strip() for c in line.strip().strip("|").split("|")]
            i += 2
            rows: list[list[str]] = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            for blk in format_table_as_blocks(headers, rows):
                out.append(blk.replace("**", ""))
            continue
        out.append(line)
        i += 1

    text = "\n".join(out)
    text = re.sub(r"^#{1,3}\s*", "", text, flags=re.MULTILINE)
    text = text.replace("**", "")
    text = re.sub(r"^>\s*", "💡 ", text, flags=re.MULTILINE)
    return text.strip()


def build_gemini_prompt(top_item: dict[str, Any], today_str: str) -> str:
    m = calc_margin_info(top_item)
    payload = json.dumps({"item": top_item, "calculated": m}, ensure_ascii=False, indent=2)
    return f"""당신은 네이버 부동산·재테크 분야 상위 1% 전문 블로거입니다.
오늘 날짜는 {today_str}입니다. 아래 [단일 대장 단지 백데이터]만을 근거로, 독자의 체류시간이 3분 이상 유지되는 깊이 있는 단독 분석 포스팅을 마크다운(Markdown)으로 작성하세요.

[필수 구성 (7단계)]
1. 추천 제목 후보 3개 (단지명 + 예상 시세차익/안전마진 숫자 + 마감일 포함)
2. ⚡ 바쁜 분들을 위한 핵심 결론 3줄 요약 (예상 안전마진 / 최소 필요 현금(계약금 10~20%) / 핵심 마감·당첨발표일)
3. 1. 단지 개요 및 청약 일정 타임라인 (마크다운 표 사용: 위치, 시공사, 총 세대수, 금회 공급, 공고일, 접수일, 당첨자 발표일, 계약일, 입주예정월)
4. 2. 타입별 분양가 및 필요 현금(계약금 10%·20%) 시뮬레이션 (마크다운 표 사용 + 잔금/대출 현실 조언)
5. 3. 주변 아파트 실거래가 비교 & 안전마진 분석 (제공된 `nearbyTrades` 마크다운 표 + 확장비/취득세 감안한 실질 안전마진 평가)
6. 4. 대단지 프리미엄 & 초등학교·입지 체크포인트 (세대수 규모에 따른 관리비·환금성·학군 유리함 설명. 단, 백데이터에 없는 초등학교 이름은 절대 지어내지 말고 모집공고문 내 배정 초등학교 및 통학 동선 확인 방법을 안내)
7. 5. 신청 전 자주 묻는 질문 Q&A 3가지 + 추천 해시태그 10개

[말투 및 주의사항]
- 친근하고 신뢰감 있는 구어체("~해요", "~더라고요", "~꼭 체크해 보세요"), 2~3문장마다 줄바꿈.
- 백데이터에 없는 숫자는 절대 창작 금지.

[단일 대장 단지 백데이터]
{payload}
"""


def call_gemini(api_key: str, prompt: str) -> str:
    import time

    payload = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": 6144},
        }
    ).encode("utf-8")

    last_exc: Exception | None = None
    for model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        for attempt in range(2):
            try:
                req = urllib.request.Request(
                    url,
                    data=payload,
                    headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=50) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                candidates = data.get("candidates") or []
                if not candidates:
                    raise RuntimeError(f"Gemini 응답 비어 있음: {data}")
                parts = candidates[0].get("content", {}).get("parts", [])
                return "\n".join(p.get("text", "") for p in parts).strip()
            except urllib.error.HTTPError as exc:
                last_exc = exc
                if exc.code in (429, 500, 502, 503, 504) and attempt == 0:
                    time.sleep(3)
                    continue
                break
            except Exception as exc:
                last_exc = exc
                break
    raise RuntimeError(f"모든 Gemini 모델 호출 실패: {last_exc}")


def main() -> int:
    if not DATA_FILE.exists():
        print("data/listings.json이 없습니다.", file=sys.stderr)
        return 1

    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    listings = data.get("listings") or []
    now_kst = datetime.now(KST)
    today_str = now_kst.strftime("%Y-%m-%d")

    featured = select_featured(listings, today_str, limit=4)
    if not featured:
        print("생성할 공고가 없습니다.", file=sys.stderr)
        return 0

    top_item = featured[0]
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()

    gen_mode = "template"
    if gemini_key:
        try:
            deep_md = call_gemini(gemini_key, build_gemini_prompt(top_item, today_str))
            gen_mode = "gemini"
        except (urllib.error.URLError, TimeoutError, RuntimeError, json.JSONDecodeError) as exc:
            print(f"Warning: Gemini 호출 실패로 고도화 템플릿으로 대체합니다: {exc}", file=sys.stderr)
            deep_md = build_deep_dive_markdown(top_item, today_str)
            gen_mode = "template-fallback"
    else:
        deep_md = build_deep_dive_markdown(top_item, today_str)

    roundup_md = build_roundup_markdown(featured, today_str)

    POSTS_DIR.mkdir(parents=True, exist_ok=True)
    deep_path = POSTS_DIR / f"{today_str}-deep-dive.md"
    roundup_path = POSTS_DIR / f"{today_str}-roundup.md"
    deep_path.write_text(deep_md + "\n", encoding="utf-8")
    roundup_path.write_text(roundup_md + "\n", encoding="utf-8")

    latest_payload = {
        "date": today_str,
        "generatedAt": now_kst.isoformat(timespec="seconds"),
        "mode": gen_mode,
        "featuredCount": len(featured),
        "posts": {
            "deepDive": {
                "label": "대장 단지 심층 분석 (체류시간·상위노출 특화)",
                "targetTitle": top_item.get("title"),
                "markdown": deep_md,
                "naverHtml": markdown_to_naver_html(deep_md, for_copy=False),
                "naverCopyHtml": markdown_to_naver_html(deep_md, for_copy=True),
                "naverText": markdown_to_plain(deep_md),
            },
            "roundup": {
                "label": "오늘 전체 공고 비교 브리핑",
                "targetTitle": f"오늘의 주요 공고 {len(featured)}건 비교",
                "markdown": roundup_md,
                "naverHtml": markdown_to_naver_html(roundup_md, for_copy=False),
                "naverCopyHtml": markdown_to_naver_html(roundup_md, for_copy=True),
                "naverText": markdown_to_plain(roundup_md),
            },
        },
    }
    LATEST_POST_FILE.write_text(json.dumps(latest_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Generated deep-dive & roundup posts ({gen_mode}) -> {deep_path.name}, {roundup_path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
