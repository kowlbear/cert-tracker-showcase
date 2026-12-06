# ADR-013: 관리형 PostgreSQL 사양을 Burstable B2s에서 범용 D2ads_v5로

- 상태(Status): accepted (2026-11-30, 사람 결정)
- 관련: roadmap 4.2·R1(2026-11-28 "PostgreSQL B2s"를 대체), `docs/phase0-kit.md` 6.1, `infra/DEPLOY.md` 2.5, ADR-003(감수한 것: 관리형 DB 생성 거절), ADR-010·ADR-011(private endpoint·Entra 인증은 그대로)

## 맥락 (Context)

표준 설계는 관리형 PostgreSQL Flexible Server Burstable B2s(2 vCore, 4GB)였다. 2026-11-30 데모 배포에서 이 구독("Azure in Open")의 Korea Central은 B2s·B2ms 생성을 모두 `SkuNotAvailable`로 거절했다. 그래서 데모는 DB를 Ollama VM 안 컨테이너로 돌렸고, Phase 1b의 관리형 DB는 리전·구독 변경 또는 결정 변경이 필요한 상태였다(`docs/progress.md` G3).

같은 날 다시 확인한 사실:

- PostgreSQL Flexible Server 할당량(`.../flexibleServers/usages` API)은 충분하다: Korea Central 전체 16 vCore, Burstable 계열 8, `DADSv5`·`DDSv5`·`DDSv4`·`EDSv5` 등 각 계열 4. **거절은 할당량 때문이 아니었다.** 포털 "할당량" 화면에는 PostgreSQL Flexible이 보이지 않아 이 API로 확인했다.
- 가용성 조회 API(`.../capabilities`)는 Korea Central B2s를 "가능"으로 돌려준다. 실제 생성 거절을 이 API로는 가릴 수 없다.
- **범용 `Standard_D2ads_v5`(PG 16, 32GB, 공용 접근 없음)는 Korea Central에서 생성에 성공했다**(약 4분, 상태 Ready). 시험 리소스 그룹 `rg-pgtest`는 곧바로 삭제했다.
- 거절 원인은 확인하지 못했다. 사람 판단은 "B 계열 단종(EOL)"이다.

## 결정 (Decision)

1. 표준 설계의 관리형 PostgreSQL을 **General Purpose `Standard_D2ads_v5`(2 vCore, 8GB, AMD)** 로 바꾼다. 저장소 32GB, 백업 7일, 고가용성 끔, 공용 접근 끔(private endpoint), Entra 인증은 그대로다.
2. 리전은 Korea Central 고정을 유지한다. 구독도 바꾸지 않는다.
3. 비용은 쓰지 않는 시간에 서버를 중지해서 줄인다. Flexible Server는 중지해도 7일 뒤 자동으로 다시 시작하고, 저장소 요금은 중지 중에도 나간다.

## 기각 대안 (Rejected Alternatives)

| 대안 | 기각 사유 | 다시 검토할 조건 |
|---|---|---|
| Burstable B2s·B2ms 유지 | 이 구독·리전에서 생성 거절(`SkuNotAvailable`), 할당량과 무관 | 다른 구독으로 옮기거나 Burstable 생성이 다시 될 때 |
| 메모리 최적화 E2ds_v5·E2ads_v5(2 vCore, 16GB) | 같은 vCore에 메모리만 2배, 더 비싸다. 데이터가 작아(데모 시드 + 임베딩 수백 건 규모) 8GB로 전부 메모리에 올라간다 | 파일럿 데이터·동시 접속이 늘어 캐시 적중률이 떨어질 때 |
| 범용 D2ds_v5(Intel) | 이 규모에서 성능 차이가 거의 없다. 사람이 AMD(ads)를 골랐다 | D2ads_v5가 거절되거나 가격이 역전될 때 |
| 이전 세대 Ddsv4·Dsv3 | 구세대가 먼저 단종될 가능성이 크다. 이번 B 계열 문제를 되풀이할 수 있다 | 없음 |
| 다른 리전(Japan East·Southeast Asia) | Korea Central 고정 규칙(데이터 위치, `.claude/rules/infra.md`). Korea South의 가능 여부는 확인한 기록이 없다 | Korea Central에서 관리형 DB를 못 쓰게 될 때 |
| VM 안 컨테이너(데모 방식) | 관리형 백업·Entra DB 인증·private endpoint가 없다. B3(PR #31)·B2 `jobs/migrate.sh`의 Entra 토큰 연결을 비밀번호 방식으로 되돌려야 한다 | 비용을 최우선으로 할 때(데모·단기 시연) |
| 구독 변경 | 다른 구독이 없다. 이 구독에서 범용 등급이 만들어지므로 필요 없다 | 이 구독을 더 못 쓸 때 |

## 결과 (Consequences)

- 좋아지는 것: 리전·구독과 ADR-010·011 초안의 보안 설계를 바꾸지 않고 Phase 1b 관리형 DB의 걸림돌이 없어진다. 메모리가 4GB에서 8GB로 늘고 크레딧 소진에 따른 성능 저하(Burstable 특성)가 없다.
- 감수하는 것: 월 컴퓨트 비용이 B2s보다 크게 오른다(정가 기준 컴퓨트 시간당 $0.246, B2s는 $0.104 — 2026-11-30 조회, `infra/README.md` 비용 절). `monthlyBudget`은 이 값을 반영해 사람이 정한다. 중지·재시작은 사람 또는 자동화가 해야 하며 아직 자동화하지 않았다.
- 후속 작업: `infra/modules/data.bicep`의 SKU 변경을 `azd provision --preview`(what-if)로 확인한다(2026-11-30 자리표시 값으로 확인 — 생성 56건에 포함, 실제 값으로 배포 전에 다시 본다). 업무 시간 외 DB 자동 중지를 VM 일정 Logic App에 붙일지는 비용을 보고 정한다.
