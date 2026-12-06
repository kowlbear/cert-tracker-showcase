# ADR-010: private endpoint 범위는 데이터 3종(PostgreSQL·Blob·Key Vault), ACR은 공용 + Entra 인증

- 상태(Status): proposed (초안, B1 — 사람 결정 대기)
- 결정자: (사람) · 관련 요구: DEV-03, `docs/phase0-kit.md` 6.1, `.claude/rules/infra.md`

## 맥락 (Context)

회사별 인증 준비 데이터와 증적 파일이 PostgreSQL·Blob·Key Vault에 있다. 앱은 Container Apps(VNet 통합)에서 관리 ID로 접근한다. 비용은 가성비 기준이며 private endpoint는 개당 월 고정비가 든다(가격 계산기 확인 필요).

## 결정 (Decision)

PostgreSQL Flexible Server, Blob Storage, Key Vault에 private endpoint를 두고 세 리소스의 공용 네트워크 접근을 끈다(`publicNetworkAccess: Disabled`). 사설 DNS 영역 3개를 VNet에 연결한다. ACR(Basic)은 private endpoint를 지원하지 않으므로 공용 엔드포인트를 쓰되 관리자 계정을 끄고 관리 ID의 AcrPull만 허용한다.

## 근거 (Rationale)

- 데이터가 있는 3종만 막으면 비밀·고객 데이터의 인터넷 경로가 없다. ACR에는 이미지(비밀 아님)만 있고 Entra 인증이 걸려 있다.
- 배포 시 Key Vault 비밀 작성과 컨테이너·DB 생성은 ARM 관리 평면이라 공용 접근이 꺼져 있어도 된다. 데이터 평면(마이그레이션 Job, DB 역할 생성)은 VNet 안 Container Apps Job에서 실행한다(B2).

## 기각 대안 (Rejected Alternatives)

| 대안 | 기각 사유 | 다시 검토할 조건 |
|---|---|---|
| 서비스 엔드포인트 + 방화벽 | 리소스 공용 IP가 살아 있고 DB 접근 제어가 서브넷 단위로만 된다 | PE 비용이 예산을 넘길 때 |
| 공용 접근 + IP 허용 목록 | 개발자 IP 변경 관리, 파일럿 사용자 데이터에 약한 경계 | 없음 |
| ACR Premium + PE | 월 고정비가 Basic 대비 큼(가격 계산기 확인 필요), 이미지에 비밀 없음 | 이미지에 민감 자산이 생길 때 |
| PostgreSQL VNet 주입(위임 서브넷) | 지시서가 PE 방식을 요구, 주입은 생성 후 전환 불가 | 없음 |

## 결과 (Consequences)

- 좋아지는 것: 데이터 3종이 인터넷에서 닿지 않는다.
- 감수하는 것: 사람이 로컬에서 DB·Blob에 직접 접속할 수 없다(점프 호스트·Job 필요). PE 3개 고정비.
- 후속 작업: B2의 마이그레이션 Job이 VNet 안에서 DB 역할(`app_user` 멤버십)을 만든다.
