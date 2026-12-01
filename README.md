# 청약·임대 레이더 (Cheongyak Radar)

청약홈 무순위/잔여세대(줍줍)와 LH 분양·임대주택 공고를 매일 자동으로 수집해 마감 임박순으로 보여주는 정적 웹 대시보드입니다.
서버 비용과 LLM API 비용 없이 **GitHub Actions + GitHub Pages**만으로 무료 운영할 수 있습니다.

## 폴더 구조

```text
cheongyak-radar/
├── index.html                    # 대시보드 메인 페이지
├── styles.css                    # 반응형 스타일
├── app.js                        # 필터, D-day 계산, 모달 UI
├── data/
│   └── listings.json             # 수집된 공고 데이터 (자동 갱신)
├── scripts/
│   └── fetch_data.py             # 공공데이터포털 API 수집 스크립트
└── .github/workflows/
    └── update.yml                # 매일 자동 수집 GitHub Actions
```

## 1. 로컬에서 실행해보기

```bash
# 샘플 데이터 생성
python scripts/fetch_data.py --mock

# 로컬 웹 서버 실행 후 브라우저에서 http://localhost:8080 접속
python -m http.server 8080
```

## 2. 실제 공공데이터포털 API 키 연결하기

1. [공공데이터포털(data.go.kr)](https://www.data.go.kr)에 로그인합니다.
2. 아래 두 API를 검색해서 **[활용신청]**을 누릅니다 (보통 즉시 승인):
   - `한국부동산원_청약홈 분양정보 조회 서비스`
   - `한국토지주택공사_분양임대공고문 조회 서비스`
3. 마이페이지 > 인증키 발급현황에서 **Decoding 인증키**를 복사합니다.
4. 이 프로젝트를 GitHub 새 저장소(Repository)에 올린 뒤:
   - 저장소 `Settings` > `Secrets and variables` > `Actions` > `New repository secret`
   - `REB_API_KEY` : 청약홈 Decoding 인증키 입력
   - `LH_API_KEY` : LH Decoding 인증키 입력
5. 저장소 `Settings` > `Pages`에서 Branch를 `main` / `/(root)`로 설정합니다.
6. `Actions` 탭에서 `Update Cheongyak & LH Listings` 워크플로우를 수동 실행(`Run workflow`)하면 즉시 실제 공고로 전환됩니다. 이후에는 매일 오전 9시·오후 6시(KST)에 자동 업데이트됩니다.
