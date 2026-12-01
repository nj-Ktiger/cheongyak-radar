#!/usr/bin/env python3
"""
청약홈(무순위 상세 + 주택형별 분양가), LH 분양임대, 국토부 아파트 실거래가 수집 스크립트 (v1.2).

보강 내용:
  - getRemndrLttotPblancMdl 연동으로 평형(주택형)별 공급세대수·공급금액(SUPLY_AMOUNT, 만원 단위) 수집
  - 당첨자 발표일(PRZWNER_PRESNATN_DE), 계약체결 기간, 입주예정월(MVN_PREARNGE_YM), 시공사 수집
  - 수도권·광역시 시군구 법정동 코드 매핑 대폭 확장 (실거래가 매칭률 향상)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

KST = timezone(timedelta(hours=9))
ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_FILE = ROOT_DIR / "data" / "listings.json"

REB_REMNDR_URL = "https://api.odcloud.kr/api/ApplyhomeInfoDetailSvc/v1/getRemndrLttotPblancDetail"
REB_REMNDR_MDL_URL = "https://api.odcloud.kr/api/ApplyhomeInfoDetailSvc/v1/getRemndrLttotPblancMdl"
LH_NOTICE_URL = "https://apis.data.go.kr/B552555/lhLeaseNoticeInfo1/lhLeaseNoticeInfo1"
MOLIT_TRADE_URL = "https://apis.data.go.kr/1613000/RTMSDataSvcAptTradeDev/getRTMSDataSvcAptTradeDev"

# 시군구 법정동 코드(앞 5자리) 확장 매핑
REGION_LAWD_MAP = {
    "종로구": "11110", "중구": "11140", "용산구": "11170", "성동구": "11200",
    "광진구": "11215", "동대문구": "11230", "중랑구": "11260", "성북구": "11290",
    "강북구": "11305", "도봉구": "11320", "노원구": "11350", "은평구": "11380",
    "서대문구": "11410", "마포구": "11440", "양천구": "11470", "강서구": "11500",
    "구로구": "11530", "금천구": "11545", "영등포구": "11560", "동작구": "11590",
    "관악구": "11620", "서초구": "11650", "강남구": "11680", "송파구": "11710",
    "강동구": "11740",
    "수원": "41117", "성남": "41135", "의정부": "41150", "안양": "41173",
    "부천": "41190", "광명": "41210", "평택": "41220", "안산": "41273",
    "고양": "41285", "과천": "41290", "구리": "41310", "남양주": "41360",
    "오산": "41370", "시흥": "41390", "군포": "41410", "의왕": "41430",
    "하남": "41450", "용인": "41465", "파주": "41480", "김포": "41570",
    "화성": "41590", "광주": "41610", "양주": "41630",
    "인천 중구": "28110", "인천 미추홀구": "28177", "연수구": "28185",
    "남동구": "28200", "부평구": "28237", "계양구": "28245", "인천 서구": "28260",
    "해운대구": "26350", "수영구": "26500", "동래구": "26260", "부산진구": "26230",
    "유성구": "30200", "수성구": "27260", "세종": "36110",
}


def fetch_raw(url: str, params: dict[str, Any], timeout: int = 20) -> str:
    query = urllib.parse.urlencode(params, doseq=True)
    full_url = f"{url}?{query}"
    req = urllib.request.Request(full_url, headers={"User-Agent": "CheongyakRadar/1.2"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8")


def fetch_json(url: str, params: dict[str, Any], timeout: int = 20) -> Any:
    return json.loads(fetch_raw(url, params, timeout=timeout))


def normalize_date(val: str | None) -> str | None:
    if not val:
        return None
    cleaned = "".join(ch for ch in str(val) if ch.isdigit())
    if len(cleaned) >= 8:
        return f"{cleaned[:4]}-{cleaned[4:6]}-{cleaned[6:8]}"
    if len(cleaned) == 6:
        return f"{cleaned[:4]}-{cleaned[4:6]}"
    return None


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


def extract_region(address: str | None) -> str:
    if not address:
        return "기타"
    text = address.strip()
    for prefix in ("서울", "경기", "인천", "부산", "대구", "대전", "광주", "울산", "세종", "강원", "충북", "충남", "전북", "전남", "경북", "경남", "제주"):
        if prefix in text[:12]:
            return prefix
    return "기타"


def guess_lawd_cd(location: str) -> str | None:
    for keyword, code in REGION_LAWD_MAP.items():
        if keyword in location:
            return code
    return None


def fetch_molit_recent_trades(api_key: str, lawd_cd: str, deal_ym: str, limit: int = 5) -> list[dict[str, Any]]:
    xml_text = fetch_raw(
        MOLIT_TRADE_URL,
        {"serviceKey": api_key, "LAWD_CD": lawd_cd, "DEAL_YMD": deal_ym, "numOfRows": 40, "pageNo": 1},
    )
    root = ET.fromstring(xml_text)
    trades: list[dict[str, Any]] = []
    for item in root.findall(".//item"):
        apt_nm = (item.findtext("aptNm") or item.findtext("아파트") or "").strip()
        deal_amt = (item.findtext("dealAmount") or item.findtext("거래금액") or "").strip().replace(",", "")
        area = (item.findtext("excluUseAr") or item.findtext("전용면적") or "").strip()
        floor = (item.findtext("floor") or item.findtext("층") or "").strip()
        dong = (item.findtext("umdNm") or item.findtext("법정동") or "").strip()
        if apt_nm and deal_amt.isdigit():
            trades.append(
                {
                    "aptName": apt_nm,
                    "dong": dong,
                    "area": area,
                    "floor": floor,
                    "priceManwon": int(deal_amt),
                }
            )
        if len(trades) >= limit:
            break
    return trades


def fetch_reb_models(api_key: str, house_manage_no: str, pblanc_no: str) -> list[dict[str, Any]]:
    """주택형별 공급세대수 및 공급금액(만원) 조회."""
    if not house_manage_no or not pblanc_no:
        return []
    payload = fetch_json(
        REB_REMNDR_MDL_URL,
        {
            "page": 1,
            "perPage": 20,
            "serviceKey": api_key,
            "cond[HOUSE_MANAGE_NO::EQ]": house_manage_no,
            "cond[PBLANC_NO::EQ]": pblanc_no,
        },
    )
    rows = payload.get("data", []) if isinstance(payload, dict) else []
    models: list[dict[str, Any]] = []
    for r in rows:
        raw_amt = str(r.get("SUPLY_AMOUNT") or "").replace(",", "").strip()
        price_mw = int(raw_amt) if raw_amt.isdigit() else None
        raw_cnt = str(r.get("SUPLY_HSHLDCO") or r.get("REMNDR_HSHLDCO") or "").strip()
        cnt = int(raw_cnt) if raw_cnt.isdigit() else None
        models.append(
            {
                "type": r.get("HOUSE_TY") or "-",
                "units": cnt,
                "priceManwon": price_mw,
            }
        )
    return models


def fetch_reb_remndr(api_key: str, molit_key: str, deal_ym: str, per_page: int = 30) -> list[dict[str, Any]]:
    payload = fetch_json(REB_REMNDR_URL, {"page": 1, "perPage": per_page, "serviceKey": api_key})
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
        winner_dt = normalize_date(row.get("PRZWNER_PRESNATN_DE"))
        contract_start = normalize_date(row.get("CNTRCT_CNCLS_BGNDE"))
        contract_end = normalize_date(row.get("CNTRCT_CNCLS_ENDDE"))
        move_in_ym = normalize_date(row.get("MVN_PREARNGE_YM"))
        builder = row.get("BSNS_MBY_NM") or row.get("CNSTRCT_ENTRPS_NM") or ""
        units = row.get("TOT_SUPLY_HSHLDCO")
        house_manage_no = str(row.get("HOUSE_MANAGE_NO") or "")
        pblanc_no = str(row.get("PBLANC_NO") or "")
        url = row.get("PBLANC_URL") or "https://www.applyhome.co.kr/ai/aia/selectAPTLttotPblancListView.do"

        models: list[dict[str, Any]] = []
        try:
            models = fetch_reb_models(api_key, house_manage_no, pblanc_no)
        except Exception:
            models = []

        priced_models = [m["priceManwon"] for m in models if m.get("priceManwon")]
        rep_price_mw = min(priced_models) if priced_models else None
        supply_price_str = (
            f"{format_manwon(min(priced_models))} ~ {format_manwon(max(priced_models))}"
            if len(priced_models) > 1 and min(priced_models) != max(priced_models)
            else (format_manwon(rep_price_mw) if rep_price_mw else None)
        )

        nearby_trades: list[dict[str, Any]] = []
        if molit_key:
            lawd_cd = guess_lawd_cd(location)
            if lawd_cd:
                try:
                    nearby_trades = fetch_molit_recent_trades(molit_key, lawd_cd, deal_ym, limit=4)
                except Exception:
                    nearby_trades = []

        results.append(
            {
                "id": f"reb-{pblanc_no or title}",
                "source": "청약홈",
                "category": "무순위",
                "subCategory": house_secd_nm,
                "title": title,
                "region": region,
                "location": location,
                "builder": builder,
                "announceDate": announce_dt,
                "startDate": start_dt,
                "endDate": end_dt,
                "winnerDate": winner_dt,
                "contractStart": contract_start,
                "contractEnd": contract_end,
                "moveInYm": move_in_ym,
                "units": int(units) if str(units).isdigit() else None,
                "totalHouseholds": None,
                "representativePriceManwon": rep_price_mw,
                "supplyPrice": supply_price_str,
                "models": models,
                "nearbyTrades": nearby_trades,
                "url": url,
                "summary": f"{house_secd_nm} · 공급 {units or '-'}세대" + (f" · 분양가 {supply_price_str}" if supply_price_str else ""),
            }
        )
    return results


def fetch_lh_notices(api_key: str, num_of_rows: int = 40) -> list[dict[str, Any]]:
    payload = fetch_json(LH_NOTICE_URL, {"serviceKey": api_key, "PG_SZ": num_of_rows, "PAGE": 1})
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

        category = "LH 임대" if ("임대" in upp_nm or "임대" in ais_nm or "행복" in ais_nm) else "기타"
        results.append(
            {
                "id": f"lh-{pan_id}",
                "source": "LH",
                "category": category,
                "subCategory": ais_nm,
                "title": title,
                "region": region,
                "location": cnp_nm or region,
                "builder": "한국토지주택공사(LH)",
                "announceDate": announce_dt,
                "startDate": announce_dt,
                "endDate": end_dt,
                "winnerDate": None,
                "contractStart": None,
                "contractEnd": None,
                "moveInYm": None,
                "units": None,
                "totalHouseholds": None,
                "representativePriceManwon": None,
                "supplyPrice": None,
                "models": [],
                "nearbyTrades": [],
                "url": dtl_url,
                "summary": f"{ais_nm} · 공고상태: {pan_ss or '확인필요'}",
            }
        )
    return results


def build_mock_listings(today: date) -> list[dict[str, Any]]:
    fmt = lambda d: d.strftime("%Y-%m-%d")
    return [
        {
            "id": "mock-reb-1",
            "source": "청약홈",
            "category": "무순위",
            "subCategory": "APT 무순위/잔여세대",
            "title": "[샘플] 동탄 레이크파크 자연앤 e편한세상 무순위 (사후접수)",
            "region": "경기",
            "location": "경기도 화성시 장지동 970 일원",
            "builder": "경기주택도시공사 · DL이앤씨 컨소시엄",
            "announceDate": fmt(today - timedelta(days=4)),
            "startDate": fmt(today),
            "endDate": fmt(today),
            "winnerDate": fmt(today + timedelta(days=5)),
            "contractStart": fmt(today + timedelta(days=12)),
            "contractEnd": fmt(today + timedelta(days=14)),
            "moveInYm": "2027-06",
            "units": 3,
            "totalHouseholds": 1227,
            "representativePriceManwon": 48200,
            "supplyPrice": "4억 8,200만 원 ~ 4억 9,500만 원",
            "models": [
                {"type": "084.9500A", "units": 2, "priceManwon": 48200},
                {"type": "084.9500B", "units": 1, "priceManwon": 49500},
            ],
            "nearbyTrades": [
                {"aptName": "동탄호수공원 자이파밀리에", "dong": "장지동", "area": "84.9", "floor": "14", "priceManwon": 76000},
                {"aptName": "동탄2 호수부영 3차", "dong": "산척동", "area": "84.5", "floor": "9", "priceManwon": 71500},
                {"aptName": "더샵 동탄센텀폴리스", "dong": "송동", "area": "84.8", "floor": "21", "priceManwon": 81000},
            ],
            "url": "https://www.applyhome.co.kr",
            "summary": "1,227세대 대단지 · 전용 84㎡ 잔여 3세대 · 분양가 약 4.8억대 (샘플 데이터)",
        },
        {
            "id": "mock-reb-2",
            "source": "청약홈",
            "category": "무순위",
            "subCategory": "계약취소주택 재공급",
            "title": "[샘플] 올림픽파크 포레온 계약취소주택 무순위",
            "region": "서울",
            "location": "서울특별시 강동구 둔촌동 170-1 일원",
            "builder": "현대건설 · HDC현대산업개발 · 대우건설 · 롯데건설",
            "announceDate": fmt(today - timedelta(days=3)),
            "startDate": fmt(today - timedelta(days=1)),
            "endDate": fmt(today + timedelta(days=2)),
            "winnerDate": fmt(today + timedelta(days=7)),
            "contractStart": fmt(today + timedelta(days=15)),
            "contractEnd": fmt(today + timedelta(days=17)),
            "moveInYm": "즉시입주(준공완료)",
            "units": 4,
            "totalHouseholds": 12032,
            "representativePriceManwon": 129000,
            "supplyPrice": "9억 8,000만 원 ~ 12억 9,000만 원",
            "models": [
                {"type": "059.9900A", "units": 1, "priceManwon": 98000},
                {"type": "084.9800A", "units": 3, "priceManwon": 129000},
            ],
            "nearbyTrades": [
                {"aptName": "올림픽파크 포레온", "dong": "둔촌동", "area": "84.9", "floor": "18", "priceManwon": 225000},
                {"aptName": "고덕 그라시움", "dong": "고덕동", "area": "84.8", "floor": "12", "priceManwon": 182000},
            ],
            "url": "https://www.applyhome.co.kr",
            "summary": "12,032세대 초대형 대단지 · 서울 거주 무주택 세대주 대상 (샘플 데이터)",
        },
        {
            "id": "mock-reb-3",
            "source": "청약홈",
            "category": "기타",
            "subCategory": "임의공급",
            "title": "[샘플] 인천 검단신도시 우미린 클래스원 임의공급 2차",
            "region": "인천",
            "location": "인천광역시 서구 원당동 일원",
            "builder": "우미건설",
            "announceDate": fmt(today - timedelta(days=2)),
            "startDate": fmt(today + timedelta(days=1)),
            "endDate": fmt(today + timedelta(days=4)),
            "winnerDate": fmt(today + timedelta(days=9)),
            "contractStart": fmt(today + timedelta(days=16)),
            "contractEnd": fmt(today + timedelta(days=18)),
            "moveInYm": "2026-09",
            "units": 12,
            "totalHouseholds": 1268,
            "representativePriceManwon": 51000,
            "supplyPrice": "5억 1,000만 원대",
            "models": [
                {"type": "084.9700A", "units": 12, "priceManwon": 51000},
            ],
            "nearbyTrades": [
                {"aptName": "검단 금호어울림 센트럴", "dong": "원당동", "area": "84.9", "floor": "11", "priceManwon": 63500},
            ],
            "url": "https://www.applyhome.co.kr",
            "summary": "1,268세대 대단지 · 만 19세 이상 누구나 청약통장 불필요 (샘플 데이터)",
        },
        {
            "id": "mock-lh-1",
            "source": "LH",
            "category": "LH 임대",
            "subCategory": "행복주택",
            "title": "[샘플] 서울·수도권 LH 행복주택 예비입주자 통합 모집",
            "region": "서울",
            "location": "서울특별시 및 수도권 일대",
            "builder": "한국토지주택공사(LH)",
            "announceDate": fmt(today - timedelta(days=5)),
            "startDate": fmt(today - timedelta(days=2)),
            "endDate": fmt(today + timedelta(days=3)),
            "winnerDate": None,
            "contractStart": None,
            "contractEnd": None,
            "moveInYm": None,
            "units": 240,
            "totalHouseholds": 850,
            "representativePriceManwon": None,
            "supplyPrice": "주변 시세 대비 60~80% 수준 임대조건",
            "models": [],
            "nearbyTrades": [],
            "url": "https://apply.lh.or.kr",
            "summary": "청년·신혼부부 계층 대상 예비입주자 모집 (샘플 데이터)",
        },
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="무순위 청약 & LH 임대 & 실거래가 수집기")
    parser.add_argument("--mock", action="store_true", help="API 호출 없이 샘플 데이터 생성")
    args = parser.parse_args()

    now_kst = datetime.now(KST)
    deal_ym = (now_kst.date().replace(day=1) - timedelta(days=1)).strftime("%Y%m")

    common_key = os.getenv("DATA_GO_KR_KEY", "").strip()
    reb_key = os.getenv("REB_API_KEY", "").strip() or common_key
    lh_key = os.getenv("LH_API_KEY", "").strip() or common_key
    molit_key = os.getenv("MOLIT_API_KEY", "").strip() or common_key

    listings: list[dict[str, Any]] = []
    mode = "mock"
    errors: list[str] = []

    if not args.mock and (reb_key or lh_key):
        mode = "live"
        if reb_key:
            try:
                listings.extend(fetch_reb_remndr(reb_key, molit_key, deal_ym))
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

    listings.sort(key=lambda x: (x.get("endDate") or "9999-99-99", x.get("announceDate") or ""))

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
