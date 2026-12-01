#!/usr/bin/env python3
"""
청약홈(한국부동산원) 무순위/잔여세대 및 LH 분양임대공고 데이터 수집 스크립트.

환경변수:
  REB_API_KEY: 공공데이터포털 '한국부동산원_청약홈 분양정보 조회 서비스' Decoding 인증키
  LH_API_KEY:  공공데이터포털 '한국토지주택공사_분양임대공고문 조회 서비스' Decoding 인증키

키가 설정되지 않았거나 --mock 옵션이 주어지면 샘플 데이터를 생성합니다.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

KST = timezone(timedelta(hours=9))
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT_DIR / "data" / "listings.json"

REB_REMNDR_URL = "https://api.odcloud.kr/api/ApplyhomeInfoDetailSvc/v1/getRemndrLttotPblancDetail"
LH_NOTICE_URL = "https://apis.data.go.kr/B552555/lhLeaseNoticeInfo1/lhLeaseNoticeInfo1"


def fetch_json(url: str, params: dict[str, Any], timeout: int = 20) -> dict[str, Any] | list[Any]:
    query = urllib.parse.urlencode(params, doseq=True)
    full_url = f"{url}?{query}"
    req = urllib.request.Request(full_url, headers={"User-Agent": "CheongyakRadar/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
        return json.loads(raw)


def normalize_date(val: str | None) -> str | None:
    if not val:
        return None
    cleaned = "".join(ch for ch in str(val) if ch.isdigit())
    if len(cleaned) >= 8:
        return f"{cleaned[:4]}-{cleaned[4:6]}-{cleaned[6:8]}"
    return None


def extract_region(address: str | None) -> str:
    if not address:
        return "기타"
    text = address.strip()
    mapping = [
        ("서울", "서울"),
        ("경기", "경기"),
        ("인천", "인천"),
        ("부산", "부산"),
        ("대구", "대구"),
        ("대전", "대전"),
        ("광주", "광주"),
        ("울산", "울산"),
        ("세종", "세종"),
        ("강원", "강원"),
        ("충북", "충북"),
        ("충남", "충남"),
        ("전북", "전북"),
        ("전남", "전남"),
        ("경북", "경북"),
        ("경남", "경남"),
        ("제주", "제주"),
    ]
    for prefix, label in mapping:
        if prefix in text[:10]:
            return label
    return "기타"


def fetch_reb_remndr(api_key: str, per_page: int = 50) -> list[dict[str, Any]]:
    """한국부동산원 청약홈 무순위/잔여세대 분양정보 조회."""
    payload = fetch_json(
        REB_REMNDR_URL,
        {
            "page": 1,
            "perPage": per_page,
            "serviceKey": api_key,
        },
    )
    rows = payload.get("data", []) if isinstance(payload, dict) else []
    results: list[dict[str, Any]] = []
    for row in rows:
        title = row.get("HOUSE_NM") or "무순위 청약 공고"
        location = row.get("HSSPLY_ADRES") or ""
        region = extract_region(location)
        house_secd_nm = row.get("HOUSE_SECD_NM") or "무순위/잔여세대"
        start_dt = normalize_date(row.get("SUBSCRPT_RCEPT_BGNDE"))
        end_dt = normalize_date(row.get("SUBSCRPT_RCEPT_ENDDE"))
        announce_dt = normalize_date(row.get("RCRIT_PBLANC_DE"))
        units = row.get("TOT_SUPLY_HSHLDCO")
        pblanc_no = row.get("PBLANC_NO") or ""
        url = row.get("PBLANC_URL") or "https://www.applyhome.co.kr/ai/aia/selectAPTLttotPblancListView.do"

        results.append(
            {
                "id": f"reb-{pblanc_no or title}",
                "source": "청약홈",
                "category": "무순위",
                "subCategory": house_secd_nm,
                "title": title,
                "region": region,
                "location": location,
                "announceDate": announce_dt,
                "startDate": start_dt,
                "endDate": end_dt,
                "units": int(units) if str(units).isdigit() else None,
                "url": url,
                "summary": f"{house_secd_nm} · 총 {units or '-'}세대 공급",
            }
        )
    return results


def fetch_lh_notices(api_key: str, num_of_rows: int = 50) -> list[dict[str, Any]]:
    """LH 분양임대공고문 조회 (공고중/접수중 위주)."""
    payload = fetch_json(
        LH_NOTICE_URL,
        {
            "serviceKey": api_key,
            "PG_SZ": num_of_rows,
            "PAGE": 1,
        },
    )
    # LH JSON 응답은 보통 list[1].dsList 형태 또는 response.body.items 형태
    rows: list[dict[str, Any]] = []
    if isinstance(payload, list):
        for block in payload:
            if isinstance(block, dict) and "dsList" in block:
                rows = block["dsList"]
                break
    elif isinstance(payload, dict):
        rows = payload.get("dsList") or []

    results: list[dict[str, Any]] = []
    for row in rows:
        pan_ss = row.get("PAN_SS") or ""
        if pan_ss in ("마감", "종료"):
            continue
        title = row.get("PAN_NM") or "LH 분양/임대 공고"
        cnp_nm = row.get("CNP_CD_NM") or ""
        region = extract_region(cnp_nm or title)
        upp_nm = row.get("UPP_AIS_TP_NM") or "임대/분양"
        ais_nm = row.get("AIS_TP_CD_NM") or upp_nm
        announce_dt = normalize_date(row.get("PAN_NT_ST_DT"))
        end_dt = normalize_date(row.get("CLSG_DT"))
        pan_id = row.get("PAN_ID") or title
        dtl_url = row.get("DTL_URL") or "https://apply.lh.or.kr"

        category = "LH 임대" if "임대" in upp_nm or "임대" in ais_nm or "행복" in ais_nm else "기타"
        results.append(
            {
                "id": f"lh-{pan_id}",
                "source": "LH",
                "category": category,
                "subCategory": ais_nm,
                "title": title,
                "region": region,
                "location": cnp_nm or region,
                "announceDate": announce_dt,
                "startDate": announce_dt,
                "endDate": end_dt,
                "units": None,
                "url": dtl_url,
                "summary": f"{ais_nm} · 공고상태: {pan_ss or '확인필요'}",
            }
        )
    return results


def build_mock_listings(today: date) -> list[dict[str, Any]]:
    """API 키가 없을 때 UI 테스트 및 데모용으로 생성하는 현실적인 샘플 데이터."""
    fmt = lambda d: d.strftime("%Y-%m-%d")
    return [
        {
            "id": "mock-reb-1",
            "source": "청약홈",
            "category": "무순위",
            "subCategory": "APT 무순위/잔여세대",
            "title": "[샘플] 동탄 레이크파크 자연앤 e편한세상 무순위 (사후접수)",
            "region": "경기",
            "location": "경기도 화성시 장지동 일원",
            "announceDate": fmt(today - timedelta(days=4)),
            "startDate": fmt(today),
            "endDate": fmt(today),
            "units": 3,
            "url": "https://www.applyhome.co.kr",
            "summary": "전용 84㎡ 잔여 3세대 · 전국 무주택자 대상 (샘플 데이터)",
        },
        {
            "id": "mock-reb-2",
            "source": "청약홈",
            "category": "무순위",
            "subCategory": "APT 무순위/잔여세대",
            "title": "[샘플] 올림픽파크 포레온 계약취소주택 재공급",
            "region": "서울",
            "location": "서울특별시 강동구 둔촌동 170-1 일원",
            "announceDate": fmt(today - timedelta(days=3)),
            "startDate": fmt(today - timedelta(days=1)),
            "endDate": fmt(today + timedelta(days=2)),
            "units": 4,
            "url": "https://www.applyhome.co.kr",
            "summary": "서울 거주 무주택 세대주 대상 계약취소분 (샘플 데이터)",
        },
        {
            "id": "mock-lh-1",
            "source": "LH",
            "category": "LH 임대",
            "subCategory": "행복주택",
            "title": "[샘플] 서울·수도권 LH 행복주택 예비입주자 통합 모집",
            "region": "서울",
            "location": "서울특별시 및 수도권 일대",
            "announceDate": fmt(today - timedelta(days=5)),
            "startDate": fmt(today - timedelta(days=2)),
            "endDate": fmt(today + timedelta(days=3)),
            "units": 240,
            "url": "https://apply.lh.or.kr",
            "summary": "청년·신혼부부 계층 대상 예비입주자 모집 (샘플 데이터)",
        },
        {
            "id": "mock-lh-2",
            "source": "LH",
            "category": "LH 임대",
            "subCategory": "청년 매입임대",
            "title": "[샘플] 경기도 남부권 청년 매입임대주택 수시모집",
            "region": "경기",
            "location": "경기도 수원시·용인시·성남시",
            "announceDate": fmt(today - timedelta(days=7)),
            "startDate": fmt(today - timedelta(days=3)),
            "endDate": fmt(today + timedelta(days=6)),
            "units": 85,
            "url": "https://apply.lh.or.kr",
            "summary": "시세 40~50% 수준 임대조건 · 즉시 입주 가능 단지 포함 (샘플 데이터)",
        },
        {
            "id": "mock-reb-3",
            "source": "청약홈",
            "category": "기타",
            "subCategory": "임의공급",
            "title": "[샘플] 인천 검단신도시 우미린 임의공급 2차",
            "region": "인천",
            "location": "인천광역시 서구 원당동 일원",
            "announceDate": fmt(today - timedelta(days=2)),
            "startDate": fmt(today + timedelta(days=1)),
            "endDate": fmt(today + timedelta(days=4)),
            "units": 12,
            "url": "https://www.applyhome.co.kr",
            "summary": "만 19세 이상 누구나 청약통장 없이 신청 가능 (샘플 데이터)",
        },
        {
            "id": "mock-lh-3",
            "source": "LH",
            "category": "LH 임대",
            "subCategory": "국민임대",
            "title": "[샘플] 부산·경남권 국민임대주택 예비입주자 모집공고",
            "region": "부산",
            "location": "부산광역시 강서구·기장군 일대",
            "announceDate": fmt(today - timedelta(days=10)),
            "startDate": fmt(today - timedelta(days=8)),
            "endDate": fmt(today - timedelta(days=1)),
            "units": 120,
            "url": "https://apply.lh.or.kr",
            "summary": "마감된 공고 예시 (샘플 데이터)",
        },
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="무순위 청약 & LH 임대 공고 데이터 수집기")
    parser.add_argument("--mock", action="store_true", help="API 호출 없이 샘플 데이터 생성")
    args = parser.parse_args()

    now_kst = datetime.now(KST)
    reb_key = os.getenv("REB_API_KEY", "").strip()
    lh_key = os.getenv("LH_API_KEY", "").strip()

    listings: list[dict[str, Any]] = []
    mode = "mock"
    errors: list[str] = []

    if not args.mock and (reb_key or lh_key):
        mode = "live"
        if reb_key:
            try:
                listings.extend(fetch_reb_remndr(reb_key))
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                errors.append(f"청약홈 API 호출 실패: {exc}")
        if lh_key:
            try:
                listings.extend(fetch_lh_notices(lh_key))
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                errors.append(f"LH API 호출 실패: {exc}")

        if not listings and errors:
            print("Warning: API 호출에 모두 실패하여 샘플 데이터로 대체합니다.", file=sys.stderr)
            listings = build_mock_listings(now_kst.date())
            mode = "mock-fallback"
    else:
        listings = build_mock_listings(now_kst.date())

    # 최신 공고일/마감일 기준 기본 정렬
    listings.sort(key=lambda x: (x.get("endDate") or "9999-99-99", x.get("announceDate") or ""), reverse=False)

    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    output = {
        "updatedAt": now_kst.isoformat(timespec="seconds"),
        "mode": mode,
        "count": len(listings),
        "errors": errors,
        "listings": listings,
    }
    DATA_FILE.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {len(listings)} listings ({mode}) -> {DATA_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
