# wookylee.github.io

글로벌 테크·반도체 리서치 노트와 모델 포트폴리오를 올리는 개인 사이트입니다.

글은 구글 드라이브에서 쓰고, GitHub Actions가 매시간 드라이브 내용과 시세를 가져와 사이트를 다시 만듭니다.

```
구글 드라이브 wookylee-site ──(서비스 계정, 읽기 전용)──▶ GitHub Actions ──▶ GitHub Pages
  노트 · 페이지 · 포지션 · 설정             sync_drive.py → portfolio.py → astro build
```

| 경로 | 역할 |
| --- | --- |
| `scripts/sync_drive.py` | 드라이브의 노트(Docs), 페이지(Docs), 포지션·설정(Sheets)을 가져와 사이트 콘텐츠로 바꿉니다 |
| `scripts/portfolio.py` | 시세를 받아 모델 포트폴리오의 연초 대비 수익률, 비교 지수, 일별 웨이퍼 맵을 계산합니다 |
| `src/` | Astro 사이트 (페이지, 컴포넌트, 스타일) |
| `src/content/`, `src/data/` | 드라이브 연결 전에 쓰는 기본 콘텐츠. 배포할 때 드라이브 내용으로 바뀌며, 바뀐 내용은 레포에 커밋되지 않습니다 |
| `.github/workflows/deploy.yml` | main에 push할 때, 매시 17분, Actions에서 수동 실행할 때 빌드하고 배포합니다 |

글 쓰는 방법은 드라이브 wookylee-site 폴더의 `사용법` 문서에 있습니다.

## 처음 한 번 설정

1. **Pages 배포 방식**: Settings → Pages → Build and deployment → Source를 `GitHub Actions`로 바꿉니다.
2. **서비스 계정**: Google Cloud 프로젝트에서 Google Drive API를 켜고, 서비스 계정을 만들어 키(JSON)를 받습니다. 드라이브의 `wookylee-site` 폴더를 서비스 계정 이메일에 `뷰어`로 공유합니다.
3. **Secret 등록**: Settings → Secrets and variables → Actions → New repository secret. 이름은 `GOOGLE_CREDENTIALS`, 값은 키 JSON 파일 내용 전체입니다.

2, 3번 전에는 레포의 기본 콘텐츠로 배포됩니다. 키 파일은 레포에 올리지 않습니다.

## 로컬에서 보기

```bash
npm install
pip install -r scripts/requirements.txt
python scripts/portfolio.py --demo   # 가상 데이터로 미리보기 (실제 배포 때는 다시 계산됨)
npm run dev
```

## 알아 둘 것

- 레포와 사이트는 공개입니다. 검색엔진 수집은 막아 두었지만 주소를 아는 사람은 볼 수 있습니다. 팀 실제 포지션의 금액·손익, 회의 원문, 내부 자료는 올리지 않습니다.
- 시세를 받지 못한 날에는 마지막으로 배포된 계산 결과를 그대로 쓰고, 사이트 아래쪽에 그 사실을 표시합니다.
- GitHub는 60일 동안 커밋이 없는 공개 레포의 예약 실행을 멈춥니다. 멈추면 Actions 탭에서 워크플로를 다시 켭니다.
